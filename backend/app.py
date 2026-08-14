"""
app.py
-------
Flask microservice backend for SMARRTIF CV Analyzer (v2 Multi-Platform).

Endpoints:
  - GET  /api/health            - Health check & model status
  - POST /api/analyze           - Resume PDF analysis (RAG + Groq LLM)
  - POST /api/analyze/github    - GitHub profile evaluation
  - POST /api/analyze/linkedin  - LinkedIn PDF export evaluation
  - POST /api/analyze/tableau   - Tableau Public evaluation
  - POST /api/analyze/powerbi   - Power BI workspace evaluation
  - POST /api/analyze/composite - Aggregate multi-platform composite score
  - POST /api/recommendations   - Skill gap & SMARRTIF recommendations
  - POST /api/keywords/analyze  - Real-time job description keyword feedback

CHANGES IN THIS VERSION:
  - use_embeddings=True is now passed to every RAGEngine (previously all five
    engines were silently running on TF-IDF, not the embeddings pipeline).
  - Tableau and Power BI endpoints no longer return hardcoded strengths/flaws.
    They now run the same RAG-context + Groq LLM pattern as resume/github/linkedin,
    so output is grounded in the retrieved knowledge base + real profile signals
    instead of static text. NOTE: ParsedTableauProfile / ParsedPowerBIProfile still
    need to be wired to real Tableau Public API / Power BI REST API calls in their
    respective parser modules -- that part is not fixed here, only the app.py side.
  - Composite aggregation now passes linkedin_verdict directly into
    ScoreAggregator.aggregate_candidate_score() instead of patching it in after
    the fact, IF the aggregator supports it. A fallback patch path is kept for
    backward compatibility with the current score_aggregator.py so this won't
    break until that file is updated too.
  - MAX_FILE_SIZE_MB is now actually enforced on file uploads.
  - debug mode is now driven by an environment variable, default False.
"""

import os
import json
import base64
import datetime
import traceback
import httpx

# --- Monkeypatch httpx.Client to handle 'proxies' kwarg passed by SDKs (groq, etc.) in httpx >= 0.28.0 ---
_orig_httpx_client_init = httpx.Client.__init__
def _patched_httpx_client_init(self, *args, **kwargs):
    if "proxies" in kwargs:
        proxies = kwargs.pop("proxies")
        if proxies and "proxy" not in kwargs:
            if isinstance(proxies, str):
                kwargs["proxy"] = proxies
            elif isinstance(proxies, dict):
                kwargs["proxy"] = proxies.get("all") or proxies.get("https") or proxies.get("http")
    return _orig_httpx_client_init(self, *args, **kwargs)
httpx.Client.__init__ = _patched_httpx_client_init

_orig_httpx_async_init = httpx.AsyncClient.__init__
def _patched_httpx_async_init(self, *args, **kwargs):
    if "proxies" in kwargs:
        proxies = kwargs.pop("proxies")
        if proxies and "proxy" not in kwargs:
            if isinstance(proxies, str):
                kwargs["proxy"] = proxies
            elif isinstance(proxies, dict):
                kwargs["proxy"] = proxies.get("all") or proxies.get("https") or proxies.get("http")
    return _orig_httpx_async_init(self, *args, **kwargs)
httpx.AsyncClient.__init__ = _patched_httpx_async_init
# ---------------------------------------------------------------------------------------------------------------

from flask import Flask, request, jsonify
from flask_cors import CORS
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from dotenv import load_dotenv
from groq import Groq

from resume_parser import extract_text_from_pdf
from github_parser import fetch_github_profile, evaluate_structured_github_score
from linkedin_parser import extract_linkedin_pdf, evaluate_structured_linkedin_score
from tableau_parser import fetch_tableau_profile, evaluate_structured_tableau_score
from powerbi_parser import parse_powerbi_from_request, evaluate_structured_powerbi_score
import rag_engine
from rag_engine import RAGEngine
from score_aggregator import ScoreAggregator
import db_service
from recommendation_engine import (
    calculate_skill_gaps,
    generate_recommendation_prompt,
    extract_skills_from_text,
    determine_eligible_roles,
    get_trending_roles,
    detect_candidate_stage,
    search_open_opportunities,
)

load_dotenv()

app = Flask(__name__)

GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "").strip()
GROQ_MODEL = os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile").strip()
# Used only for the "upload an image as a template" resume-builder path.
# Groq's vision-model lineup changes over time -- override via env if this default ages out.
GROQ_VISION_MODEL = os.environ.get("GROQ_VISION_MODEL", "qwen/qwen3.6-27b").strip()
FLASK_DEBUG = os.environ.get("FLASK_DEBUG", "false").strip().lower() == "true"

# CORS: restrict to explicit origins in production via CORS_ORIGINS (comma-separated).
# Defaults to '*' only in debug/dev mode so local development keeps working out of the box.
_cors_origins_env = os.environ.get("CORS_ORIGINS", "").strip()
if _cors_origins_env:
    CORS_ORIGINS = [o.strip() for o in _cors_origins_env.split(",") if o.strip()]
elif FLASK_DEBUG:
    CORS_ORIGINS = "*"
else:
    CORS_ORIGINS = []
    print("[WARN] CORS_ORIGINS is not set and FLASK_DEBUG is false — all cross-origin requests will be blocked. "
          "Set CORS_ORIGINS to your frontend's origin(s), e.g. https://app.example.com")
CORS(app, resources={r"/api/*": {"origins": CORS_ORIGINS}})

limiter = Limiter(get_remote_address, app=app, storage_uri="memory://", default_limits=[])

MAX_FILE_SIZE_MB = 8
MAX_FILE_SIZE_BYTES = MAX_FILE_SIZE_MB * 1024 * 1024

# Optional external databases lazy initialization
MONGO_URI = os.environ.get("MONGO_URI", "").strip()
PINECONE_API_KEY = os.environ.get("PINECONE_API_KEY", "").strip()
PINECONE_INDEX_NAME = os.environ.get("PINECONE_INDEX_NAME", "resume-screener").strip()
TAVILY_API_KEY = os.environ.get("TAVILY_API_KEY", "").strip()

mongo_db = None
_pinecone_client = None
pinecone_index = None
embedding_model = None

def get_mongo_db():
    global mongo_db
    if mongo_db is None and MONGO_URI:
        import certifi
        from pymongo import MongoClient
        client = MongoClient(MONGO_URI, tlsCAFile=certifi.where())
        mongo_db = client["smarrtif_db"]
    return mongo_db

def get_pinecone_index():
    global _pinecone_client, pinecone_index
    if pinecone_index is None and PINECONE_API_KEY:
        from pinecone import Pinecone
        _pinecone_client = Pinecone(api_key=PINECONE_API_KEY)
        # Ensure the index exists with the correct dimensions (384 for MiniLM)
        db_service.ensure_pinecone_index(_pinecone_client)
        pinecone_index = _pinecone_client.Index(PINECONE_INDEX_NAME)
    return pinecone_index

def get_embedding_model():
    global embedding_model
    if embedding_model is None:
        # Shares the same cached model instance the RAG engines use below,
        # instead of loading a 6th separate copy into memory.
        embedding_model = rag_engine._get_shared_embedding_model("all-MiniLM-L6-v2")
    return embedding_model

# Initialize RAG Engines per platform -- embeddings now explicitly enabled.
KB_DIR = os.path.join(os.path.dirname(__file__), "knowledge_base")
resume_rag = RAGEngine(knowledge_base_path=os.path.join(KB_DIR, "resume_rules.json"), use_embeddings=True)
github_rag = RAGEngine(knowledge_base_path=os.path.join(KB_DIR, "github_rules.json"), use_embeddings=True)
linkedin_rag = RAGEngine(knowledge_base_path=os.path.join(KB_DIR, "linkedin_rules.json"), use_embeddings=True)
tableau_rag = RAGEngine(knowledge_base_path=os.path.join(KB_DIR, "tableau_rules.json"), use_embeddings=True)
powerbi_rag = RAGEngine(knowledge_base_path=os.path.join(KB_DIR, "powerbi_rules.json"), use_embeddings=True)


def _check_file_size(file_storage) -> bool:
    """Returns True if within MAX_FILE_SIZE_MB, False otherwise. Resets stream position."""
    file_storage.stream.seek(0, os.SEEK_END)
    size = file_storage.stream.tell()
    file_storage.stream.seek(0)
    return size <= MAX_FILE_SIZE_BYTES


_groq_client = None


def get_groq_client():
    """Lazily builds a single shared Groq client instead of one per request."""
    global _groq_client
    if _groq_client is None and GROQ_API_KEY:
        _groq_client = Groq(api_key=GROQ_API_KEY)
    return _groq_client


def _call_groq_json(system_prompt: str, user_prompt: str, max_tokens: int = 2500, temperature: float = 0.0) -> dict:
    """
    Shared Groq call helper -- every platform endpoint routes through this.
    temperature defaults to 0.0 so the same input scores as close to
    reproducibly as the model allows; callers doing creative synthesis
    (recommendations, cross-platform narrative) explicitly pass a higher value.
    """
    client = get_groq_client()
    completion = client.chat.completions.create(
        model=GROQ_MODEL,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=temperature,
        max_tokens=max_tokens,
        response_format={"type": "json_object"},
    )
    return json.loads(completion.choices[0].message.content)


RESUME_SYSTEM_PROMPT = """You are a senior technical recruiter and ATS specialist evaluating a resume. \
Ground every judgment strictly in the resume text, measured signals, or retrieved guidelines. \
CRITICAL: Thoroughly extract all available profile details (candidate name, education history, skills by category, work experience, projects, achievements, and links) into the 'extracted_profile' JSON section. Do not return empty arrays or generic placeholders if details exist in the text.

Respond ONLY with a valid JSON object matching this schema:
{
  "overall_score": <integer 0-100>,
  "verdict": "<'Likely Accepted' | 'Borderline' | 'Likely Rejected'>",
  "verdict_reason": "<1-2 sentence summary>",
  "ats_compatibility": {
    "score": <integer 0-100>,
    "issues": ["<specific ATS risk found>"]
  },
  "extracted_profile": {
    "candidate_name": "<candidate name or 'Not provided'>",
    "education": [
      {
        "institution": "<college / university name>",
        "degree": "<degree / branch / field of study>",
        "year": "<graduation year / duration / dates>"
      }
    ],
    "skills_by_category": {
      "Languages": ["<language 1>", "<language 2>"],
      "Frameworks & Tools": ["<tool 1>", "<tool 2>"],
      "Databases & Cloud": ["<db 1>", "<cloud 1>"]
    },
    "work_experience": [
      {
        "role": "<job title / role>",
        "company": "<company / organization>",
        "duration": "<dates / duration>",
        "key_responsibilities": "<summary of work>"
      }
    ],
    "projects": [
      {
        "title": "<project title>",
        "based_on": "<technologies / tech stack / domain used>",
        "description": "<short project summary>"
      }
    ],
    "achievements": [
      "<achievement / honor / award / metric 1>",
      "<achievement / honor / award / metric 2>"
    ],
    "extracted_links": {
      "linkedin": ["<linkedin URL if present>"],
      "github": ["<github URL if present>"],
      "portfolio_and_others": ["<other URL 1>", "<other URL 2>"]
    }
  },
  "strengths": [
    {"point": "<specific strength>", "why_it_matters": "<recruiter value>", "rule_citation": "<Rule ID and text>"}
  ],
  "flaws": [
    {"issue": "<specific flaw>", "severity": "<'Critical' | 'Major' | 'Minor'>", "fix": "<actionable fix>", "rule_citation": "<Rule ID and text>"}
  ],
  "section_feedback": {
    "summary": "<feedback>",
    "experience": "<feedback>",
    "skills": "<feedback>",
    "education": "<feedback>",
    "formatting": "<feedback>"
  },
  "top_3_priority_fixes": ["<fix 1>", "<fix 2>", "<fix 3>"]
}"""

GITHUB_SYSTEM_PROMPT = """You are a Principal Software Architect evaluating a developer's GitHub portfolio. \
Ground judgments in measured repository metrics, README documentation completeness, and retrieved best-practice guidelines.

Respond ONLY with a valid JSON object matching this schema:
{
  "overall_score": <integer 0-100>,
  "verdict": "<'Strong Portfolio' | 'Moderate Portfolio' | 'Needs Improvement'>",
  "verdict_reason": "<1-2 sentence summary>",
  "strengths": [
    {"point": "<specific strength>", "why_it_matters": "<why it demonstrates technical quality>", "rule_citation": "<Rule ID and text>"}
  ],
  "flaws": [
    {"issue": "<specific flaw or red flag>", "severity": "<'Critical' | 'Major' | 'Minor'>", "fix": "<actionable fix>", "rule_citation": "<Rule ID and text>"}
  ],
  "portfolio_quality": {
    "documentation_score": <integer 0-100>,
    "code_diversity_score": <integer 0-100>,
    "commit_consistency_score": <integer 0-100>
  },
  "top_3_priority_fixes": ["<fix 1>", "<fix 2>", "<fix 3>"]
}"""

LINKEDIN_SYSTEM_PROMPT = """You are a Senior Executive Recruiter evaluating a candidate's LinkedIn PDF export. \
Ground judgments in headline strength, summary completeness, experience detail, and alignment guidelines.

Respond ONLY with a valid JSON object matching this schema:
{
  "overall_score": <integer 0-100>,
  "verdict": "<'Strong Profile' | 'Moderate Profile' | 'Needs Optimization'>",
  "verdict_reason": "<1-2 sentence summary>",
  "strengths": [
    {"point": "<specific strength>", "why_it_matters": "<why recruiters value this>", "rule_citation": "<Rule ID and text>"}
  ],
  "flaws": [
    {"issue": "<specific gap>", "severity": "<'Critical' | 'Major' | 'Minor'>", "fix": "<actionable fix>", "rule_citation": "<Rule ID and text>"}
  ],
  "top_3_priority_fixes": ["<fix 1>", "<fix 2>", "<fix 3>"]
}"""

TABLEAU_SYSTEM_PROMPT = """You are a Senior Data Visualization Consultant evaluating a candidate's Tableau Public profile. \
Ground every judgment strictly in the measured publish signals and the retrieved guidelines. Do not invent details \
that are not present in the signals or guidelines provided.

Respond ONLY with a valid JSON object matching this schema:
{
  "overall_score": <integer 0-100>,
  "verdict": "<'Active Publisher' | 'Basic Publisher' | 'Needs Development'>",
  "verdict_reason": "<1-2 sentence summary>",
  "strengths": [
    {"point": "<specific strength>", "why_it_matters": "<why it demonstrates BI/analytics skill>", "rule_citation": "<Rule ID and text>"}
  ],
  "flaws": [
    {"issue": "<specific gap>", "severity": "<'Critical' | 'Major' | 'Minor'>", "fix": "<actionable fix>", "rule_citation": "<Rule ID and text>"}
  ],
  "top_3_priority_fixes": ["<fix 1>", "<fix 2>", "<fix 3>"]
}"""

POWERBI_SYSTEM_PROMPT = """You are a Senior BI Consultant evaluating a candidate's Power BI Service workspace. \
Ground every judgment strictly in the measured workspace signals and the retrieved guidelines. Do not invent details \
that are not present in the signals or guidelines provided.

Respond ONLY with a valid JSON object matching this schema:
{
  "overall_score": <integer 0-100>,
  "verdict": "<'Enterprise BI Verified' | 'Developing BI Practice' | 'Needs Development'>",
  "verdict_reason": "<1-2 sentence summary>",
  "strengths": [
    {"point": "<specific strength>", "why_it_matters": "<why it demonstrates BI/analytics skill>", "rule_citation": "<Rule ID and text>"}
  ],
  "flaws": [
    {"issue": "<specific gap>", "severity": "<'Critical' | 'Major' | 'Minor'>", "fix": "<actionable fix>", "rule_citation": "<Rule ID and text>"}
  ],
  "top_3_priority_fixes": ["<fix 1>", "<fix 2>", "<fix 3>"]
}"""


FINAL_SYNTHESIS_PROMPT = """You are a Senior Career Strategist producing a unified \
candidate development plan. You are given verdicts from up to 5 platforms already \
evaluated independently. Synthesize them into ONE cohesive narrative -- identify \
cross-platform patterns (e.g. strong technically but weak on LinkedIn positioning), \
prioritize fixes across all platforms by impact, and avoid repeating each platform's \
feedback verbatim.

Respond ONLY with valid JSON:
{
  "overall_narrative": "<2-3 sentence synthesis across all platforms>",
  "cross_platform_patterns": ["<pattern observed across 2+ platforms>"],
  "top_5_priority_actions": ["<ranked by impact, can span multiple platforms>"],
  "strongest_platform": "<which platform scored best and why>",
  "weakest_platform": "<which platform needs the most work and why>"
}"""


@app.route("/", methods=["GET"])
def index():
    return jsonify({
        "service": "resume-screener-backend",
        "status": "ok",
        "message": "This is the API server. See /api/health or the frontend UI for the app.",
    })


@app.route("/api/health", methods=["GET"])
def health():
    return jsonify({
        "status": "ok",
        "groq_key_configured": bool(GROQ_API_KEY),
        "accounts_available": get_mongo_db() is not None,
        "model": GROQ_MODEL,
        "rag_engines_using_embeddings": {
            "resume": resume_rag.use_embeddings,
            "github": github_rag.use_embeddings,
            "linkedin": linkedin_rag.use_embeddings,
            "tableau": tableau_rag.use_embeddings,
            "powerbi": powerbi_rag.use_embeddings,
        },
        "rubric_versions": {
            "resume": resume_rag.rubric_version,
            "github": github_rag.rubric_version,
            "linkedin": linkedin_rag.rubric_version,
            "tableau": tableau_rag.rubric_version,
            "powerbi": powerbi_rag.rubric_version,
        }
    })


# ─── Recruiter Job Postings ────────────────────────────────────────────────

def _job_posting_validation_error(data: dict):
    if not (data.get("title") or "").strip():
        return "Job title is required."
    if not (data.get("company") or "").strip():
        return "Company name is required."
    if not (data.get("description") or "").strip():
        return "Job description is required."
    return None


@app.route("/api/recruiter/jobs", methods=["POST"])
def create_job_posting():
    db = get_mongo_db()
    if db is None:
        return jsonify({"error": "Job postings require MongoDB (MONGO_URI) to be configured on the server."}), 503

    data = request.get_json(silent=True) or {}
    validation_error = _job_posting_validation_error(data)
    if validation_error:
        return jsonify({"error": validation_error}), 400

    skills = data.get("skills_required", [])
    if isinstance(skills, str):
        skills = [s.strip() for s in skills.split(",") if s.strip()]

    user_id = data.get("user_id", "anonymous")
    user_email = data.get("user_email", "")

    try:
        job_id = db_service.create_job_posting(db, user_id, user_email, {
            "title": data.get("title", ""),
            "company": data.get("company", ""),
            "location": data.get("location", ""),
            "employment_type": data.get("employment_type", "Full-time"),
            "description": data.get("description", ""),
            "skills_required": skills,
            "salary_range": data.get("salary_range", ""),
            "apply_url": data.get("apply_url", ""),
        })
    except Exception:
        traceback.print_exc()
        return jsonify({"error": "Job service is temporarily unavailable. Please try again shortly."}), 503

    return jsonify({"job_id": job_id, "message": "Job posted successfully."}), 201


@app.route("/api/recruiter/jobs", methods=["GET"])
def list_my_job_postings():
    db = get_mongo_db()
    if db is None:
        return jsonify({"error": "MongoDB not configured."}), 503
    user_id = request.args.get("user_id", "anonymous")
    try:
        jobs = db_service.list_recruiter_jobs(db, user_id)
    except Exception:
        traceback.print_exc()
        return jsonify({"error": "Job service is temporarily unavailable. Please try again shortly."}), 503
    return jsonify({"count": len(jobs), "jobs": jobs}), 200


@app.route("/api/recruiter/jobs/<job_id>", methods=["PUT"])
def update_job_posting(job_id):
    db = get_mongo_db()
    if db is None:
        return jsonify({"error": "MongoDB not configured."}), 503

    data = request.get_json(silent=True) or {}
    if "skills_required" in data and isinstance(data["skills_required"], str):
        data["skills_required"] = [s.strip() for s in data["skills_required"].split(",") if s.strip()]
    if "status" in data and data["status"] not in ("open", "closed"):
        return jsonify({"error": "status must be 'open' or 'closed'."}), 400

    user_id = data.get("user_id", "anonymous")
    try:
        updated = db_service.update_job_posting(db, job_id, user_id, data)
    except Exception:
        traceback.print_exc()
        return jsonify({"error": "Job service is temporarily unavailable. Please try again shortly."}), 503
    if not updated:
        return jsonify({"error": "Job posting not found or you don't own it."}), 404
    return jsonify({"message": "Job posting updated."}), 200


@app.route("/api/recruiter/jobs/<job_id>", methods=["DELETE"])
def delete_job_posting(job_id):
    db = get_mongo_db()
    if db is None:
        return jsonify({"error": "MongoDB not configured."}), 503

    data = request.get_json(silent=True) or {}
    user_id = data.get("user_id") or request.args.get("user_id", "anonymous")
    try:
        deleted = db_service.delete_job_posting(db, job_id, user_id)
    except Exception:
        traceback.print_exc()
        return jsonify({"error": "Job service is temporarily unavailable. Please try again shortly."}), 503
    if not deleted:
        return jsonify({"error": "Job posting not found or you don't own it."}), 404
    return jsonify({"message": "Job posting deleted."}), 200


@app.route("/api/jobs", methods=["GET"])
def list_platform_jobs():
    """Candidate-facing: all open recruiter-posted jobs on the platform."""
    db = get_mongo_db()
    if db is None:
        return jsonify({"error": "MongoDB not configured."}), 503
    try:
        jobs = db_service.list_open_jobs(db)
    except Exception:
        traceback.print_exc()
        return jsonify({"error": "Job service is temporarily unavailable. Please try again shortly."}), 503
    return jsonify({"count": len(jobs), "jobs": jobs}), 200


@app.route("/api/analyze", methods=["POST"])
def analyze_resume():
    if not GROQ_API_KEY:
        return jsonify({"error": "GROQ_API_KEY is not configured on the server."}), 500

    if "resume" not in request.files:
        return jsonify({"error": "No file uploaded. Send a PDF under 'resume' field."}), 400

    file = request.files["resume"]
    if file.filename == "" or not file.filename.lower().endswith(".pdf"):
        return jsonify({"error": "Only PDF files are supported."}), 400

    if not _check_file_size(file):
        return jsonify({"error": f"File exceeds the {MAX_FILE_SIZE_MB}MB limit."}), 413

    try:
        parsed = extract_text_from_pdf(file.stream)
    except ValueError as ve:
        return jsonify({"error": str(ve)}), 422
    except Exception:
        return jsonify({"error": "Could not read this PDF."}), 422

    rag_context = resume_rag.as_prompt_context(parsed.raw_text)
    signal_block = parsed.to_signal_block()

    user_prompt = f"RESUME TEXT:\n{parsed.raw_text}\n\nMEASURED SIGNALS:\n{signal_block}\n\nRETRIEVED GUIDELINES:\n{rag_context}"

    try:
        result = _call_groq_json(RESUME_SYSTEM_PROMPT, user_prompt, max_tokens=3000)
    except Exception as e:
        traceback.print_exc()
        return jsonify({"error": f"LLM evaluation failed: {str(e)}"}), 502

    # Merge ground truth extracted links into extracted_profile
    if "extracted_profile" not in result or not isinstance(result["extracted_profile"], dict):
        result["extracted_profile"] = {}

    profile = result["extracted_profile"]
    if "extracted_links" not in profile or not isinstance(profile["extracted_links"], dict):
        profile["extracted_links"] = {}

    links_dict = profile["extracted_links"]
    links_dict["linkedin"] = list(set((links_dict.get("linkedin") or []) + parsed.linkedin_links))
    links_dict["github"] = list(set((links_dict.get("github") or []) + parsed.github_links))
    links_dict["portfolio_and_others"] = list(set((links_dict.get("portfolio_and_others") or []) + parsed.other_links))

    stage_info = detect_candidate_stage(parsed.raw_text)
    eligible = determine_eligible_roles(parsed.raw_text, top_n=3)
    result["candidate_stage"] = stage_info
    result["eligible_roles"] = eligible
    result["market_trending_roles"] = get_trending_roles()
    result["open_opportunities"] = search_open_opportunities(parsed.raw_text, stage_info, eligible)

    result["_meta"] = {
        "platform": "resume",
        "rubric_version": resume_rag.rubric_version,
        "word_count": parsed.word_count,
        "page_count": parsed.page_count,
        "extraction_strategy": parsed.extraction_strategy,
        "extracted_links_count": len(parsed.extracted_all_links),
        "raw_text": parsed.raw_text,
        "signals_used": parsed.to_signal_block(),
    }

    # Auto-save analysis result to MongoDB (non-blocking, best-effort)
    db = get_mongo_db()
    if db is not None:
        try:
            db_service.save_analysis_result(db, request.form.get("user_id", "anonymous"), "resume", result)
            result["_saved"] = True
        except Exception as _save_err:
            print(f"[DB] Auto-save failed (non-fatal): {_save_err}")
            result["_saved"] = False

    return jsonify(result), 200


@app.route("/api/analyze/github", methods=["POST"])
def analyze_github():
    if not GROQ_API_KEY:
        return jsonify({"error": "GROQ_API_KEY is not configured."}), 500

    data = request.get_json(silent=True) or {}
    username = data.get("username", "").strip()

    if not username:
        return jsonify({"error": "Missing 'username' in JSON body."}), 400

    gh_token = data.get("github_token") or os.environ.get("GITHUB_TOKEN")
    try:
        parsed_gh = fetch_github_profile(username=username, token=gh_token)
    except ValueError as ve:
        return jsonify({"error": str(ve)}), 404
    except Exception as e:
        traceback.print_exc()
        return jsonify({"error": f"Failed to fetch GitHub profile: {str(e)}"}), 502

    structured_score = evaluate_structured_github_score(parsed_gh)
    rag_text = parsed_gh.extract_text_for_rag()
    rag_context = github_rag.as_prompt_context(rag_text)
    signal_block = parsed_gh.to_signal_block()

    user_prompt = f"GITHUB SIGNALS:\n{signal_block}\nMetric Base Score: {structured_score}/100\n\nTEXT:\n{rag_text}\n\nRETRIEVED RULES:\n{rag_context}"

    try:
        result = _call_groq_json(GITHUB_SYSTEM_PROMPT, user_prompt, max_tokens=2500)
    except Exception as e:
        traceback.print_exc()
        return jsonify({"error": f"LLM GitHub evaluation failed: {str(e)}"}), 502

    result["_meta"] = {
        "platform": "github",
        "rubric_version": github_rag.rubric_version,
        "username": parsed_gh.username,
        "total_repos": parsed_gh.total_repos,
        "original_repos": parsed_gh.original_count,
        "readme_completeness": parsed_gh.readme_completeness,
        "structured_base_score": structured_score,
    }
    return jsonify(result), 200


@app.route("/api/analyze/linkedin", methods=["POST"])
def analyze_linkedin():
    if not GROQ_API_KEY:
        return jsonify({"error": "GROQ_API_KEY is not configured."}), 500

    if "linkedin" not in request.files:
        return jsonify({"error": "No file uploaded. Send LinkedIn PDF under 'linkedin' field."}), 400

    file = request.files["linkedin"]
    if not _check_file_size(file):
        return jsonify({"error": f"File exceeds the {MAX_FILE_SIZE_MB}MB limit."}), 413

    try:
        parsed_li = extract_linkedin_pdf(file.stream)
    except Exception as e:
        return jsonify({"error": f"Could not parse LinkedIn PDF: {str(e)}"}), 422

    base_score = evaluate_structured_linkedin_score(parsed_li)
    rag_context = linkedin_rag.as_prompt_context(parsed_li.raw_text)

    user_prompt = f"LINKEDIN PROFILE SIGNALS:\n{parsed_li.to_signal_block()}\nBase Score: {base_score}/100\n\nTEXT:\n{parsed_li.raw_text[:2000]}\n\nRULES:\n{rag_context}"

    try:
        result = _call_groq_json(LINKEDIN_SYSTEM_PROMPT, user_prompt, max_tokens=2500)
    except Exception as e:
        traceback.print_exc()
        return jsonify({"error": f"LLM LinkedIn evaluation failed: {str(e)}"}), 502

    result["_meta"] = {
        "platform": "linkedin",
        "rubric_version": linkedin_rag.rubric_version,
        "name": parsed_li.name,
        "headline": parsed_li.headline,
    }
    return jsonify(result), 200


@app.route("/api/analyze/tableau", methods=["POST"])
def analyze_tableau():
    """Fetches REAL Tableau Public profile data via Tableau's public REST API."""
    if not GROQ_API_KEY:
        return jsonify({"error": "GROQ_API_KEY is not configured."}), 500

    data = request.get_json(silent=True) or {}
    username = data.get("username", "").strip()
    if not username:
        return jsonify({"error": "Missing 'username' in JSON body."}), 400

    try:
        profile = fetch_tableau_profile(username=username)
    except ValueError as ve:
        return jsonify({"error": str(ve)}), 404
    except Exception as e:
        traceback.print_exc()
        return jsonify({"error": f"Failed to fetch Tableau Public profile: {str(e)}"}), 502

    structured_score = evaluate_structured_tableau_score(profile)
    signal_block = profile.to_signal_block()
    rag_text = profile.extract_text_for_rag()
    rag_context = tableau_rag.as_prompt_context(rag_text)

    user_prompt = (
        f"TABLEAU PUBLIC SIGNALS (REAL DATA):\n{signal_block}\n"
        f"Metric Base Score: {structured_score}/100\n\n"
        f"PROFILE TEXT FOR CONTEXT:\n{rag_text[:1500]}\n\n"
        f"RETRIEVED RULES:\n{rag_context}"
    )

    try:
        result = _call_groq_json(TABLEAU_SYSTEM_PROMPT, user_prompt, max_tokens=2000)
    except Exception as e:
        traceback.print_exc()
        return jsonify({"error": f"LLM Tableau evaluation failed: {str(e)}"}), 502

    result["_meta"] = {
        "platform": "tableau",
        "rubric_version": tableau_rag.rubric_version,
        "username": profile.username,
        "display_name": profile.display_name,
        "viz_count": profile.viz_count,
        "total_views": profile.total_views,
        "total_favorites": profile.total_favorites,
        "structured_base_score": structured_score,
        "data_source": "tableau_public_api",
    }
    return jsonify(result), 200


@app.route("/api/analyze/powerbi", methods=["POST"])
def analyze_powerbi():
    """
    Power BI user-declared analysis.
    Accepts: workspace, report_names (list or csv), kpis_tracked, data_sources,
             dax_level, has_rls, has_incremental_refresh, shared_publicly, description.
    """
    if not GROQ_API_KEY:
        return jsonify({"error": "GROQ_API_KEY is not configured."}), 500

    data = request.get_json(silent=True) or {}
    workspace = data.get("workspace", "").strip()
    if not workspace:
        return jsonify({"error": "Missing 'workspace' in JSON body."}), 400

    try:
        profile = parse_powerbi_from_request(data)
    except Exception as e:
        traceback.print_exc()
        return jsonify({"error": f"Failed to parse Power BI data: {str(e)}"}), 502

    structured_score = evaluate_structured_powerbi_score(profile)
    signal_block = profile.to_signal_block()
    rag_text = profile.extract_text_for_rag()
    rag_context = powerbi_rag.as_prompt_context(rag_text)

    user_prompt = (
        f"POWER BI SIGNALS (USER-DECLARED — not auto-verified via API):\n{signal_block}\n"
        f"Metric Base Score: {structured_score}/100\n\n"
        f"RETRIEVED RULES:\n{rag_context}"
    )

    try:
        result = _call_groq_json(POWERBI_SYSTEM_PROMPT, user_prompt, max_tokens=2000)
    except Exception as e:
        traceback.print_exc()
        return jsonify({"error": f"LLM Power BI evaluation failed: {str(e)}"}), 502

    result["_meta"] = {
        "platform": "powerbi",
        "rubric_version": powerbi_rag.rubric_version,
        "workspace": profile.workspace_name,
        "reports_count": profile.reports_count,
        "structured_base_score": structured_score,
        "data_source": "user_declared",
    }
    return jsonify(result), 200


@app.route("/api/analyze/composite", methods=["POST"])
def analyze_composite():
    data = request.get_json(silent=True) or {}

    composite = ScoreAggregator.aggregate_candidate_score(
        resume_verdict=data.get("resume_verdict"),
        github_verdict=data.get("github_verdict"),
        tableau_verdict=data.get("tableau_verdict"),
        powerbi_verdict=data.get("powerbi_verdict"),
        linkedin_verdict=data.get("linkedin_verdict"),
    )

    # ── Estimated Compensation Range (heuristic, not sourced from live market data) ──
    composite_score = composite.get("composite_score", 50)
    resume_verdict = data.get("resume_verdict", {})
    candidate_stage = resume_verdict.get("candidate_stage", {}).get("stage", "Entry Level")

    profile = resume_verdict.get("extracted_profile", {})
    skills_list = []
    for cat_skills in profile.get("skills_by_category", {}).values():
        if isinstance(cat_skills, list):
            skills_list.extend(cat_skills)

    HIGH_DEMAND_SKILLS = {"python", "pytorch", "tensorflow", "aws", "docker", "kubernetes", "react", "system design", "llm", "rag", "golang", "rust"}
    matched_rare_skills = sorted({s for s in skills_list if s.lower() in HIGH_DEMAND_SKILLS}, key=str.lower)
    detected_rare_count = len({s.lower() for s in matched_rare_skills})

    # Base ranges in INR LPA and USD ($k)
    if "Senior" in candidate_stage or "Lead" in candidate_stage:
        min_inr, max_inr = 24, 45
        min_usd, max_usd = 110, 190
    elif "Mid" in candidate_stage:
        min_inr, max_inr = 12, 22
        min_usd, max_usd = 70, 120
    else:
        min_inr, max_inr = 6, 12
        min_usd, max_usd = 40, 75

    # Multiplier based on composite score & rare skills
    score_mult = 0.8 + (composite_score / 100.0) * 0.4  # 0.8 to 1.2
    skill_mult = 1.0 + (min(detected_rare_count, 5) * 0.05)  # 1.0 to 1.25

    est_min_inr = round(min_inr * score_mult * skill_mult, 1)
    est_max_inr = round(max_inr * score_mult * skill_mult, 1)
    est_min_usd = round(min_usd * score_mult * skill_mult)
    est_max_usd = round(max_usd * score_mult * skill_mult)

    composite["salary_estimate"] = {
        "candidate_stage": candidate_stage,
        "inr_range_lpa": f"₹{est_min_inr} - ₹{est_max_inr} LPA",
        "usd_range_annual": f"${est_min_usd}k - ${est_max_usd}k / yr",
        "high_demand_skills_detected": matched_rare_skills,
        "market_confidence": "High" if composite_score > 70 else "Moderate",
        "methodology": (
            "Heuristic estimate derived from candidate stage and detected high-demand skills, "
            "not sourced from live market/salary data. Treat as an illustrative range, not a guarantee."
        ),
    }

    return jsonify(composite), 200


@app.route("/api/analyze/final-report", methods=["POST"])
def final_report():
    """
    Synthesizes all per-platform verdicts + the composite score into one unified,
    cross-platform narrative. Call this AFTER /api/analyze/composite, passing its
    output as 'composite' along with the raw per-platform verdict JSONs as 'verdicts'.
    """
    if not GROQ_API_KEY:
        return jsonify({"error": "GROQ_API_KEY is not configured."}), 500

    data = request.get_json(silent=True) or {}
    composite = data.get("composite")
    verdicts = data.get("verdicts", {})

    if not composite:
        return jsonify({"error": "Missing 'composite' score in request body."}), 400

    summary_lines = [f"Composite score: {composite.get('composite_score')}"]
    for platform, verdict in verdicts.items():
        if verdict:
            summary_lines.append(
                f"\n[{platform.upper()}] Score: {verdict.get('overall_score')}, "
                f"Verdict: {verdict.get('verdict')}, "
                f"Top flaws: {[f.get('issue') for f in verdict.get('flaws', [])][:2]}"
            )

    user_prompt = "\n".join(summary_lines)

    try:
        result = _call_groq_json(FINAL_SYNTHESIS_PROMPT, user_prompt, max_tokens=1500, temperature=0.3)
    except Exception as e:
        traceback.print_exc()
        return jsonify({"error": f"Final synthesis failed: {str(e)}"}), 502

    result["_meta"] = {"composite_score": composite.get("composite_score")}
    return jsonify(result), 200


@app.route("/api/recommendations", methods=["POST"])
def get_recommendations():
    data = request.get_json(silent=True) or {}
    target_role = data.get("target_role", "Software Engineer")
    candidate_text = data.get("candidate_text", "")

    gaps = calculate_skill_gaps(target_role=target_role, detected_text=candidate_text)

    if GROQ_API_KEY and candidate_text:
        prompt = generate_recommendation_prompt(gaps, candidate_text[:1000])
        try:
            llm_recs = _call_groq_json(
                "You are a SMARRTIF Career Advisor. Respond in JSON only.",
                prompt,
                max_tokens=2000,
                temperature=0.3,
            )
            gaps["personalized_recommendations"] = llm_recs.get("recommendations", [])
        except Exception:
            traceback.print_exc()

    return jsonify(gaps), 200


@app.route("/api/keywords/analyze", methods=["POST"])
def analyze_keywords():
    data = request.get_json(silent=True) or {}
    job_description = data.get("job_description", "")
    resume_text = data.get("resume_text", "")

    jd_skills = extract_skills_from_text(job_description)
    resume_skills = extract_skills_from_text(resume_text)

    res_set = {s.lower() for s in resume_skills}
    missing_keywords = [s for s in jd_skills if s.lower() not in res_set]

    return jsonify({
        "jd_skills_detected": jd_skills,
        "resume_skills_detected": resume_skills,
        "missing_keywords": missing_keywords,
        "match_ratio": round((len(jd_skills) - len(missing_keywords)) / max(len(jd_skills), 1), 2),
    }), 200

@app.route("/api/user/profile", methods=["POST"])
def save_user_profile():
    """
    Save (or update) a candidate's extracted profile as a semantic embedding
    vector in Pinecone, with the full profile stored in the vector's metadata.
    Body: { user_id, extracted_profile }
    """
    data = request.json or {}
    user_id = data.get("user_id", "anonymous")
    extracted_profile = data.get("extracted_profile")

    if not extracted_profile:
        return jsonify({"error": "Missing extracted_profile data"}), 400

    index = get_pinecone_index()
    model = get_embedding_model()

    if index is None or model is None:
        return jsonify({"error": "Profile storage requires PINECONE_API_KEY to be configured on the server."}), 503

    try:
        skills_all = []
        for cat_skills in extracted_profile.get("skills_by_category", {}).values():
            if isinstance(cat_skills, list):
                skills_all.extend(cat_skills)
        exp_titles = " ".join(
            e.get("role", "") + " " + e.get("company", "")
            for e in extracted_profile.get("work_experience", [])
            if isinstance(e, dict)
        )
        summary_text = (
            f"Candidate: {extracted_profile.get('candidate_name', '')}. "
            f"Skills: {', '.join(skills_all)}. "
            f"Experience: {exp_titles}. "
            f"Education: {' '.join(e.get('degree','') for e in extracted_profile.get('education',[]) if isinstance(e,dict))}."
        )

        db_service.save_candidate_profile(index, model, user_id, summary_text, extracted_profile)

        return jsonify({
            "message": "Profile saved successfully!",
            "pinecone_saved": True,
            "user_id": user_id,
        }), 200

    except Exception as e:
        traceback.print_exc()
        return jsonify({"error": f"Failed to save profile: {str(e)}"}), 500


@app.route("/api/user/profile", methods=["GET"])
def get_user_profile():
    """Fetch a caller's stored profile from Pinecone (?user_id=...)."""
    index = get_pinecone_index()
    if index is None:
        return jsonify({"error": "Profile storage requires PINECONE_API_KEY to be configured on the server."}), 503
    user_id = request.args.get("user_id", "anonymous")
    profile = db_service.get_candidate_profile(index, user_id)
    if not profile:
        return jsonify({"error": "No profile found for this account yet."}), 404
    return jsonify(profile), 200


@app.route("/api/user/history", methods=["GET"])
def get_user_history():
    """
    Return all past analysis records for a caller (most recent first).
    Query params: ?user_id=... (required for a meaningful result)
    Optional: ?platform=resume|github|linkedin|tableau|powerbi
    Optional: ?limit=10 (default 20)
    """
    db = get_mongo_db()
    if db is None:
        return jsonify({"error": "MongoDB not configured."}), 503
    user_id = request.args.get("user_id", "anonymous")
    platform = request.args.get("platform")
    limit = int(request.args.get("limit", 20))
    records = db_service.get_user_history(db, user_id, platform=platform, limit=limit)
    return jsonify({"user_id": user_id, "count": len(records), "history": records}), 200


@app.route("/api/search/candidates", methods=["POST"])
def search_candidates():
    """
    HR / Recruiter semantic candidate search.
    Embed a job description and find the top-N most similar candidates in Pinecone.
    Body: { job_description: str, top_k: int (optional, default 5) }
    Returns: list of {user_id, similarity_score, profile}
    """
    data = request.get_json(silent=True) or {}
    job_description = data.get("job_description", "").strip()
    if not job_description:
        return jsonify({"error": "Missing 'job_description' in request body."}), 400

    top_k = int(data.get("top_k", 5))

    index = get_pinecone_index()
    model = get_embedding_model()

    if index is None or model is None:
        return jsonify({"error": "Search requires PINECONE_API_KEY + the embedding model to be configured."}), 503

    try:
        results = db_service.search_similar_candidates(index, model, job_description, top_k=top_k)
        return jsonify({
            "query": job_description[:200],
            "top_k": top_k,
            "candidates": results,
        }), 200
    except Exception as e:
        traceback.print_exc()
        return jsonify({"error": f"Candidate search failed: {str(e)}"}), 500


@app.route("/api/search/jobs", methods=["POST"])
def search_jobs():
    """
    Candidate job search powered by Tavily API.
    Builds a smart search query from available platform data (resume/github/linkedin etc.).
    Body: {
        user_id: str (optional),
        candidate_text: str (summary of skills/experience),
        target_role: str (optional),
        location: str (optional, default 'remote'),
        platforms_data: { resume: {...}, github: {...}, ... }  (optional, any subset)
    }
    """
    if not TAVILY_API_KEY:
        return jsonify({"error": "TAVILY_API_KEY is not configured."}), 503

    data = request.get_json(silent=True) or {}
    candidate_text = data.get("candidate_text", "").strip()
    target_role = data.get("target_role", "").strip()
    location = data.get("location", "remote").strip()
    platforms_data = data.get("platforms_data", {})

    # Build rich skills summary from whatever platforms were provided
    skills_summary_parts = []

    resume_data = platforms_data.get("resume")
    if resume_data:
        profile = resume_data.get("extracted_profile", {})
        for cat, skills in profile.get("skills_by_category", {}).items():
            if skills:
                skills_summary_parts.append(", ".join(skills))
        for exp in profile.get("work_experience", [])[:2]:
            if isinstance(exp, dict):
                skills_summary_parts.append(exp.get("role", ""))

    github_data = platforms_data.get("github")
    if github_data:
        meta = github_data.get("_meta", {})
        skills_summary_parts.append(f"GitHub: {meta.get('total_repos', 0)} repos")

    linkedin_data = platforms_data.get("linkedin")
    if linkedin_data:
        meta = linkedin_data.get("_meta", {})
        skills_summary_parts.append(f"LinkedIn: {meta.get('headline', '')}")

    if candidate_text:
        skills_summary_parts.append(candidate_text)

    combined_skills = " ".join(filter(None, skills_summary_parts))[:500]

    # Build Tavily search query
    role_part = target_role if target_role else "software engineer"
    search_query = f"{role_part} jobs {location} {combined_skills[:200]}"

    try:
        from tavily import TavilyClient
        tavily = TavilyClient(api_key=TAVILY_API_KEY)
        response = tavily.search(
            query=search_query,
            search_depth="advanced",
            max_results=8,
            include_answer=True,
        )

        jobs = []
        for r in response.get("results", []):
            jobs.append({
                "title": r.get("title"),
                "url": r.get("url"),
                "snippet": r.get("content", "")[:300],
                "source": r.get("url", "").split("/")[2] if r.get("url") else "",
            })

        return jsonify({
            "query_used": search_query,
            "tavily_answer": response.get("answer", ""),
            "jobs": jobs,
            "platforms_used": [p for p in ["resume", "github", "linkedin", "tableau", "powerbi"] if platforms_data.get(p)],
        }), 200

    except Exception as e:
        traceback.print_exc()
        return jsonify({"error": f"Job search failed: {str(e)}"}), 500



# ─── Compare & Build Prompts ──────────────────────────────────────────────────

GITHUB_COMPARE_PROMPT = """You are a Senior Engineering Recruiter comparing two GitHub developer profiles.
Respond ONLY with valid JSON:
{
  "winner": "<'Profile A' | 'Profile B' | 'Tied'>",
  "winner_reason": "<2-3 sentences>",
  "comparison_summary": "<overall narrative>",
  "dimensions": {
    "project_quality":   {"a_score":<0-100>,"b_score":<0-100>,"insight":"<text>"},
    "code_diversity":    {"a_score":<0-100>,"b_score":<0-100>,"insight":"<text>"},
    "documentation":     {"a_score":<0-100>,"b_score":<0-100>,"insight":"<text>"},
    "commit_activity":   {"a_score":<0-100>,"b_score":<0-100>,"insight":"<text>"},
    "portfolio_impact":  {"a_score":<0-100>,"b_score":<0-100>,"insight":"<text>"}
  }
}"""

RESUME_COMPARE_PROMPT = """You are a Senior Talent Acquisition Specialist comparing two candidate resumes.
Respond ONLY with valid JSON:
{
  "winner": "<'Candidate A' | 'Candidate B' | 'Tied'>",
  "winner_reason": "<2-3 sentence explanation>",
  "comparison_summary": "<overall narrative>",
  "dimensions": {
    "technical_skills":   {"a_score":<0-100>,"b_score":<0-100>,"insight":"<text>"},
    "experience_quality": {"a_score":<0-100>,"b_score":<0-100>,"insight":"<text>"},
    "ats_compatibility":  {"a_score":<0-100>,"b_score":<0-100>,"insight":"<text>"},
    "project_depth":      {"a_score":<0-100>,"b_score":<0-100>,"insight":"<text>"},
    "education":          {"a_score":<0-100>,"b_score":<0-100>,"insight":"<text>"}
  }
}"""

RESUME_BUILD_SYSTEM_PROMPT = """You are an elite resume designer and ATS optimization specialist.
Generate a complete, beautiful, print-ready HTML resume using ALL of the candidate's profile data.

RULES:
1. Include EVERY piece of data — name, email/phone if present in links, education, ALL skills, ALL work experience, ALL projects, ALL achievements, ALL links as clickable <a href> tags
2. Use semantic HTML: <h1> for name, <h2> for section headings
3. Embed ALL CSS in a <style> tag — no external dependencies
4. Add @media print CSS so it prints perfectly on A4/Letter
5. The resume MUST look visually stunning but also be ATS-safe (no tables for layout)
6. Output ONLY the complete HTML document starting with <!DOCTYPE html> — nothing else"""

CUSTOM_TEMPLATE_SYSTEM_PROMPT = """You are an elite resume designer replicating a REFERENCE LAYOUT STYLE using a DIFFERENT candidate's real data.

CRITICAL RULES:
1. You are shown a reference resume -- either as an image, or as a text description of its structure.
2. Reproduce ONLY its visual/structural style: layout, color palette, typography feel, section arrangement, spacing, use of icons/badges. Study its LOOK, not its words.
3. NEVER copy any name, employer, job title, date, phone number, or other personal detail that appears in the reference into your output, even if you can read it. Every word of content in your output must come from the CANDIDATE PROFILE JSON below -- nothing else.
4. Populate the resume ENTIRELY with the candidate profile JSON provided. Include EVERY piece of data: name, education, ALL skills, ALL work experience, ALL projects, ALL achievements, ALL links as clickable <a href> tags.
5. Embed ALL CSS in a <style> tag -- no external dependencies. Add @media print CSS so it prints perfectly on A4/Letter. No layout tables (ATS-safe).
6. Output ONLY the complete HTML document starting with <!DOCTYPE html> -- nothing else."""

IMAGE_TEMPLATE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}


def _clean_html_output(text: str) -> str:
    text = (text or "").strip()
    for fence in ("```html", "```"):
        if text.startswith(fence):
            text = text[len(fence):]
    if text.endswith("```"):
        text = text[:-3]
    return text.strip()


RESUME_TEMPLATES = {
    "stellar": {
        "name": "Stellar Dark",
        "desc": "Sleek dark theme with electric indigo accents. Perfect for tech roles.",
        "style": "dark background #0F172A, text #E2E8F0, accent color #6366F1, section headers with left border accent, skills as rounded badges"
    },
    "pristine": {
        "name": "Pristine Classic",
        "desc": "Clean white ATS-optimized single-column. Best for corporate & finance roles.",
        "style": "white background, navy blue #1E3A5F headings, clean serif-inspired layout, no decorative elements, maximum ATS compatibility, bullet points for responsibilities"
    },
    "gradient": {
        "name": "Gradient Creative",
        "desc": "Two-column with violet gradient header. Great for design & product roles.",
        "style": "white background with purple-to-indigo gradient header #7C3AED to #4F46E5, two-column layout (left sidebar for skills/education, right main for experience/projects), modern card-style sections"
    }
}


@app.route("/api/compare/github", methods=["POST"])
def compare_github():
    """Compare two GitHub profiles side-by-side with AI verdict."""
    if not GROQ_API_KEY:
        return jsonify({"error": "GROQ_API_KEY is not configured."}), 500

    data = request.get_json(silent=True) or {}
    username_a = data.get("username_a", "").strip()
    username_b = data.get("username_b", "").strip()

    if not username_a or not username_b:
        return jsonify({"error": "Both 'username_a' and 'username_b' are required."}), 400

    gh_token = data.get("github_token") or os.environ.get("GITHUB_TOKEN")

    try:
        parsed_a = fetch_github_profile(username=username_a, token=gh_token)
        parsed_b = fetch_github_profile(username=username_b, token=gh_token)
    except ValueError as ve:
        return jsonify({"error": str(ve)}), 404
    except Exception as e:
        traceback.print_exc()
        return jsonify({"error": f"Failed to fetch GitHub profiles: {str(e)}"}), 502

    score_a = evaluate_structured_github_score(parsed_a)
    score_b = evaluate_structured_github_score(parsed_b)

    prompt_a = f"GITHUB SIGNALS ({username_a}):\n{parsed_a.to_signal_block()}\nScore: {score_a}/100\n\nRULES:\n{github_rag.as_prompt_context(parsed_a.extract_text_for_rag())}"
    prompt_b = f"GITHUB SIGNALS ({username_b}):\n{parsed_b.to_signal_block()}\nScore: {score_b}/100\n\nRULES:\n{github_rag.as_prompt_context(parsed_b.extract_text_for_rag())}"

    try:
        result_a = _call_groq_json(GITHUB_SYSTEM_PROMPT, prompt_a, max_tokens=1500)
        result_b = _call_groq_json(GITHUB_SYSTEM_PROMPT, prompt_b, max_tokens=1500)
    except Exception as e:
        traceback.print_exc()
        return jsonify({"error": f"LLM analysis failed: {str(e)}"}), 502

    compare_user_prompt = (
        f"Profile A: {username_a}, Score: {score_a}/100\nSignals: {parsed_a.to_signal_block()}\n\n"
        f"Profile B: {username_b}, Score: {score_b}/100\nSignals: {parsed_b.to_signal_block()}"
    )

    try:
        comparison = _call_groq_json(GITHUB_COMPARE_PROMPT, compare_user_prompt, max_tokens=1200)
    except Exception:
        comparison = {"winner": "N/A", "winner_reason": "Comparison analysis failed."}

    return jsonify({
        "profile_a": {
            "username": username_a,
            "overall_score": result_a.get("overall_score", score_a),
            "verdict": result_a.get("verdict", ""),
            "verdict_reason": result_a.get("verdict_reason", ""),
            "strengths": result_a.get("strengths", [])[:3],
            "flaws": result_a.get("flaws", [])[:3],
            "top_3_priority_fixes": result_a.get("top_3_priority_fixes", []),
            "_meta": {"total_repos": parsed_a.total_repos, "original_repos": parsed_a.original_count,
                      "readme_completeness": parsed_a.readme_completeness, "structured_base_score": score_a},
        },
        "profile_b": {
            "username": username_b,
            "overall_score": result_b.get("overall_score", score_b),
            "verdict": result_b.get("verdict", ""),
            "verdict_reason": result_b.get("verdict_reason", ""),
            "strengths": result_b.get("strengths", [])[:3],
            "flaws": result_b.get("flaws", [])[:3],
            "top_3_priority_fixes": result_b.get("top_3_priority_fixes", []),
            "_meta": {"total_repos": parsed_b.total_repos, "original_repos": parsed_b.original_count,
                      "readme_completeness": parsed_b.readme_completeness, "structured_base_score": score_b},
        },
        "comparison": comparison,
    }), 200


@app.route("/api/compare/resume", methods=["POST"])
def compare_resume_endpoint():
    """Compare two resume PDFs side-by-side with AI verdict."""
    if not GROQ_API_KEY:
        return jsonify({"error": "GROQ_API_KEY is not configured."}), 500

    file_a = request.files.get("resume_a")
    file_b = request.files.get("resume_b")

    if not file_a or not file_b:
        return jsonify({"error": "Both 'resume_a' and 'resume_b' PDF files are required."}), 400

    try:
        parsed_a = extract_text_from_pdf(file_a.stream)
        parsed_b = extract_text_from_pdf(file_b.stream)
    except Exception as e:
        return jsonify({"error": f"Could not parse PDFs: {str(e)}"}), 422

    prompt_a = f"RESUME (Candidate A):\n{parsed_a.raw_text}\n\nSIGNALS:\n{parsed_a.to_signal_block()}\n\nGUIDELINES:\n{resume_rag.as_prompt_context(parsed_a.raw_text)}"
    prompt_b = f"RESUME (Candidate B):\n{parsed_b.raw_text}\n\nSIGNALS:\n{parsed_b.to_signal_block()}\n\nGUIDELINES:\n{resume_rag.as_prompt_context(parsed_b.raw_text)}"

    try:
        result_a = _call_groq_json(RESUME_SYSTEM_PROMPT, prompt_a, max_tokens=2500)
        result_b = _call_groq_json(RESUME_SYSTEM_PROMPT, prompt_b, max_tokens=2500)
    except Exception as e:
        traceback.print_exc()
        return jsonify({"error": f"LLM analysis failed: {str(e)}"}), 502

    compare_user_prompt = (
        f"Candidate A score: {result_a.get('overall_score',0)}/100. Verdict: {result_a.get('verdict','')}. "
        f"Top flaws: {[f.get('issue') for f in result_a.get('flaws',[])[:3]]}\n\n"
        f"Candidate B score: {result_b.get('overall_score',0)}/100. Verdict: {result_b.get('verdict','')}. "
        f"Top flaws: {[f.get('issue') for f in result_b.get('flaws',[])[:3]]}"
    )

    try:
        comparison = _call_groq_json(RESUME_COMPARE_PROMPT, compare_user_prompt, max_tokens=1200)
    except Exception:
        comparison = {"winner": "N/A", "winner_reason": "Comparison analysis failed."}

    return jsonify({
        "candidate_a": {
            "label": file_a.filename or "Resume A",
            "overall_score": result_a.get("overall_score", 0),
            "verdict": result_a.get("verdict", ""),
            "ats_compatibility": result_a.get("ats_compatibility", {}),
            "strengths": result_a.get("strengths", [])[:3],
            "flaws": result_a.get("flaws", [])[:3],
            "top_3_priority_fixes": result_a.get("top_3_priority_fixes", []),
            "extracted_profile": result_a.get("extracted_profile", {}),
        },
        "candidate_b": {
            "label": file_b.filename or "Resume B",
            "overall_score": result_b.get("overall_score", 0),
            "verdict": result_b.get("verdict", ""),
            "ats_compatibility": result_b.get("ats_compatibility", {}),
            "strengths": result_b.get("strengths", [])[:3],
            "flaws": result_b.get("flaws", [])[:3],
            "top_3_priority_fixes": result_b.get("top_3_priority_fixes", []),
            "extracted_profile": result_b.get("extracted_profile", {}),
        },
        "comparison": comparison,
    }), 200


@app.route("/api/resume/build", methods=["POST"])
def build_resume():
    """
    AI Resume Builder — takes extracted_profile (from /api/analyze) and a template ID,
    returns a complete, beautiful, print-ready HTML resume generated by Groq.

    Body: { extracted_profile: {...}, template: "stellar" | "pristine" | "gradient" }
    """
    if not GROQ_API_KEY:
        return jsonify({"error": "GROQ_API_KEY is not configured."}), 500

    data = request.get_json(silent=True) or {}
    extracted_profile = data.get("extracted_profile")
    template_id = data.get("template", "pristine").lower()

    if not extracted_profile:
        return jsonify({"error": "Missing 'extracted_profile' in request body. Analyze a resume first."}), 400

    template = RESUME_TEMPLATES.get(template_id, RESUME_TEMPLATES["pristine"])
    profile_json = json.dumps(extracted_profile, indent=2)

    user_prompt = f"""Template: {template['name']}
Visual Style: {template['style']}

Candidate Profile (use ALL of this data, include every field):
{profile_json}

Generate the complete HTML resume. Include ALL skills categories, ALL work experience with responsibilities, ALL projects with tech stacks, ALL achievements, ALL links as clickable anchors.
The resume must be gorgeous, ATS-optimized, and print-ready."""

    try:
        client = get_groq_client()
        completion = client.chat.completions.create(
            model=GROQ_MODEL,
            messages=[
                {"role": "system", "content": RESUME_BUILD_SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.2,
            max_tokens=4096,
        )
        html_resume = _clean_html_output(completion.choices[0].message.content)

        return jsonify({
            "html": html_resume,
            "template": template["name"],
            "template_id": template_id,
        }), 200

    except Exception as e:
        traceback.print_exc()
        return jsonify({"error": f"Resume generation failed: {str(e)}"}), 502


@app.route("/api/resume/build/custom", methods=["POST"])
def build_resume_custom():
    """
    AI Resume Builder -- CUSTOM TEMPLATE mode. User uploads a PDF or image of a
    resume design they like; we replicate its visual style filled with their own
    extracted_profile data. PDFs are read for STRUCTURE ONLY (section order,
    density, bullet usage) -- never raw text -- and images go through a vision
    model. Reference content is explicitly forbidden from leaking into the
    output; see CUSTOM_TEMPLATE_SYSTEM_PROMPT.

    multipart/form-data: template_file=<PDF or image>, extracted_profile=<JSON string>
    """
    if not GROQ_API_KEY:
        return jsonify({"error": "GROQ_API_KEY is not configured."}), 500

    template_file = request.files.get("template_file")
    if not template_file or template_file.filename == "":
        return jsonify({"error": "No template file uploaded. Send a PDF or image under 'template_file'."}), 400

    if not _check_file_size(template_file):
        return jsonify({"error": f"File exceeds the {MAX_FILE_SIZE_MB}MB limit."}), 413

    profile_raw = request.form.get("extracted_profile", "")
    try:
        extracted_profile = json.loads(profile_raw) if profile_raw else None
    except json.JSONDecodeError:
        return jsonify({"error": "extracted_profile must be valid JSON."}), 400
    if not extracted_profile:
        return jsonify({"error": "Missing 'extracted_profile'. Analyze a resume first."}), 400

    profile_json = json.dumps(extracted_profile, indent=2)
    filename = template_file.filename.lower()
    client = get_groq_client()

    try:
        if filename.endswith(".pdf"):
            parsed = extract_text_from_pdf(template_file.stream)
            structure = parsed.to_structure_description()
            user_prompt = f"""REFERENCE RESUME STRUCTURE (style only -- no personal content included):
{structure}

CANDIDATE PROFILE (use ALL of this data, include every field):
{profile_json}

Generate a complete HTML resume that follows a similar structural rhythm to the reference (section order, density, bullet usage) with your own professional visual design choices, filled entirely with the candidate profile above."""
            completion = client.chat.completions.create(
                model=GROQ_MODEL,
                messages=[
                    {"role": "system", "content": CUSTOM_TEMPLATE_SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.2,
                max_tokens=4096,
            )
        else:
            ext = "." + filename.rsplit(".", 1)[-1] if "." in filename else ""
            if ext not in IMAGE_TEMPLATE_EXTENSIONS:
                return jsonify({"error": "Unsupported file type. Upload a PDF or an image (PNG/JPG/WEBP/GIF)."}), 400

            mime = template_file.mimetype if (template_file.mimetype or "").startswith("image/") else f"image/{ext.lstrip('.')}"
            image_bytes = template_file.stream.read()
            b64_image = base64.b64encode(image_bytes).decode("utf-8")

            user_prompt = f"""The attached image shows a reference resume's VISUAL DESIGN ONLY -- replicate its layout, color palette, and typography style. Completely ignore any text/content visible in the image.

CANDIDATE PROFILE (use ALL of this data, include every field):
{profile_json}

Generate a complete HTML resume matching the reference image's visual style, filled entirely with the candidate profile above."""

            completion = client.chat.completions.create(
                model=GROQ_VISION_MODEL,
                messages=[
                    {"role": "system", "content": CUSTOM_TEMPLATE_SYSTEM_PROMPT},
                    {"role": "user", "content": [
                        {"type": "text", "text": user_prompt},
                        {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64_image}"}},
                    ]},
                ],
                temperature=0.2,
                max_tokens=4096,
            )

        html_resume = _clean_html_output(completion.choices[0].message.content)
        return jsonify({"html": html_resume, "template": "Custom Template", "template_id": "custom"}), 200

    except ValueError as ve:
        return jsonify({"error": str(ve)}), 422
    except Exception as e:
        traceback.print_exc()
        return jsonify({"error": f"Custom resume generation failed: {str(e)}"}), 502


@app.route("/api/rag/feedback", methods=["POST"])
def rag_feedback_flywheel():
    """
    Self-Improving RAG Data Flywheel:
    Stores user/recruiter feedback or verified high-quality candidate cases into MongoDB
    and upserts vector embeddings into Pinecone. Future RAG prompts query Pinecone to
    dynamically retrieve real few-shot benchmark cases.

    Body: { user_id, feedback_type, candidate_data, corrections, rating }
    """
    data = request.get_json(silent=True) or {}
    user_id = data.get("user_id", "anonymous")
    feedback_type = data.get("feedback_type", "candidate_evaluation")
    candidate_data = data.get("candidate_data", {})
    corrections = data.get("corrections", "")
    rating = data.get("rating", 5)

    db = get_mongo_db()
    index = get_pinecone_index()
    model = get_embedding_model()

    if db is None:
        return jsonify({"error": "MongoDB is not configured."}), 503

    try:
        # 1. Store feedback record in MongoDB
        feedback_coll = db["rag_feedback_flywheel"]
        record = {
            "user_id": user_id,
            "feedback_type": feedback_type,
            "candidate_data": candidate_data,
            "corrections": corrections,
            "rating": rating,
            "timestamp": datetime.datetime.utcnow(),
        }
        feedback_coll.insert_one(record)

        # 2. Vector embed exemplary feedback case into Pinecone for dynamic few-shot retrieval
        if index is not None and model is not None and candidate_data:
            summary_text = (
                f"Benchmark Case ({feedback_type}): "
                f"Candidate Skills: {candidate_data.get('skills', '')}. "
                f"Experience: {candidate_data.get('experience', '')}. "
                f"Feedback/Verdict: {corrections or candidate_data.get('verdict', '')}"
            )
            db_service.upsert_vector(
                index, model, f"benchmark_{user_id}_{int(datetime.datetime.utcnow().timestamp())}",
                summary_text, metadata={"type": "rag_benchmark", "rating": rating}
            )

        return jsonify({
            "message": "Self-learning RAG feedback stored and vector-embedded successfully!",
            "flywheel_active": True,
        }), 200

    except Exception as e:
        traceback.print_exc()
        return jsonify({"error": f"Failed to record RAG feedback: {str(e)}"}), 500


if __name__ == "__main__":

    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=FLASK_DEBUG)
 