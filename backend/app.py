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
from dotenv import load_dotenv
from groq import Groq

from resume_parser import extract_text_from_pdf
from github_parser import fetch_github_profile, evaluate_structured_github_score
from linkedin_parser import extract_linkedin_pdf, evaluate_structured_linkedin_score
from tableau_parser import fetch_tableau_profile, evaluate_structured_tableau_score
from powerbi_parser import parse_powerbi_from_request, evaluate_structured_powerbi_score
from rag_engine import RAGEngine
from score_aggregator import ScoreAggregator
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
CORS(app)

GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "").strip()
GROQ_MODEL = os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile").strip()
FLASK_DEBUG = os.environ.get("FLASK_DEBUG", "false").strip().lower() == "true"

MAX_FILE_SIZE_MB = 8
MAX_FILE_SIZE_BYTES = MAX_FILE_SIZE_MB * 1024 * 1024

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


def _call_groq_json(system_prompt: str, user_prompt: str, max_tokens: int = 2500, temperature: float = 0.2) -> dict:
    """Shared Groq call helper -- every platform endpoint routes through this."""
    client = Groq(api_key=GROQ_API_KEY)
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


@app.route("/api/health", methods=["GET"])
def health():
    return jsonify({
        "status": "ok",
        "groq_key_configured": bool(GROQ_API_KEY),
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
        "raw_text": parsed.raw_text,          # full scraped text shown in UI for verification
        "signals_used": parsed.to_signal_block(),  # measured signals used to drive scoring
    }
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

    # Preferred path: aggregator natively supports linkedin_verdict.
    try:
        composite = ScoreAggregator.aggregate_candidate_score(
            resume_verdict=data.get("resume_verdict"),
            github_verdict=data.get("github_verdict"),
            tableau_verdict=data.get("tableau_verdict"),
            powerbi_verdict=data.get("powerbi_verdict"),
            linkedin_verdict=data.get("linkedin_verdict"),
        )
    except TypeError:
        # Fallback for current score_aggregator.py which doesn't accept linkedin_verdict yet.
        composite = ScoreAggregator.aggregate_candidate_score(
            resume_verdict=data.get("resume_verdict"),
            github_verdict=data.get("github_verdict"),
            tableau_verdict=data.get("tableau_verdict"),
            powerbi_verdict=data.get("powerbi_verdict"),
        )
        if data.get("linkedin_verdict"):
            composite["platform_breakdowns"]["linkedin"] = {
                "score": data["linkedin_verdict"].get("overall_score", 0),
                "verdict": data["linkedin_verdict"].get("verdict", "Evaluated"),
                "verdict_reason": data["linkedin_verdict"].get("verdict_reason", ""),
                "rubric_version": data["linkedin_verdict"].get("_meta", {}).get("rubric_version", "1.0.0"),
                "key_flaws": [f.get("issue") for f in data["linkedin_verdict"].get("flaws", []) if isinstance(f, dict)],
                "top_strengths": [s.get("point") for s in data["linkedin_verdict"].get("strengths", []) if isinstance(s, dict)],
            }
            scores = [v["score"] for v in composite["platform_breakdowns"].values() if isinstance(v, dict) and "score" in v]
            if scores:
                composite["composite_score"] = round(sum(scores) / len(scores))
                composite["connected_platforms_count"] = len(scores)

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


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=FLASK_DEBUG)
 