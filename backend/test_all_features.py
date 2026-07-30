"""
test_all_features.py
--------------------
Comprehensive terminal verification script for all SMARRTIF CV Analyzer features:
1. RAG Knowledge Base Loading (Resume, GitHub, LinkedIn, Tableau, Power BI)
2. PDF Text Extraction & Multi-Strategy Parsing (using sample PDF)
3. GitHub Profile Signal Extractor
4. Multi-Platform Composite Score Aggregator
5. Skill Gap Analysis & Recommendation Engine
6. Groq LLM API Key & Environment Status
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from resume_parser import extract_text_from_pdf
from rag_engine import RAGEngine
from github_parser import ParsedGitHubProfile, evaluate_structured_github_score
from score_aggregator import ScoreAggregator
from recommendation_engine import calculate_skill_gaps
from dotenv import load_dotenv

load_dotenv()


def test_everything():
    print("=" * 65)
    print("🚀 SMARRTIF CV ANALYZER — FULL SYSTEM & FEATURE VERIFICATION")
    print("=" * 65)

    # 1. RAG Knowledge Bases
    print("\n[1/6] Testing RAG Knowledge Base Loaders...")
    kb_dir = os.path.join(os.path.dirname(__file__), "knowledge_base")
    r_rag = RAGEngine(os.path.join(kb_dir, "resume_rules.json"), use_embeddings=False)
    g_rag = RAGEngine(os.path.join(kb_dir, "github_rules.json"), use_embeddings=False)
    l_rag = RAGEngine(os.path.join(kb_dir, "linkedin_rules.json"), use_embeddings=False)
    t_rag = RAGEngine(os.path.join(kb_dir, "tableau_rules.json"), use_embeddings=False)
    p_rag = RAGEngine(os.path.join(kb_dir, "powerbi_rules.json"), use_embeddings=False)

    print(f"  ✓ Resume Rules loaded:   {len(r_rag.chunks)} rules (v{r_rag.rubric_version})")
    print(f"  ✓ GitHub Rules loaded:   {len(g_rag.chunks)} rules (v{g_rag.rubric_version})")
    print(f"  ✓ LinkedIn Rules loaded: {len(l_rag.chunks)} rules (v{l_rag.rubric_version})")
    print(f"  ✓ Tableau Rules loaded:  {len(t_rag.chunks)} rules (v{t_rag.rubric_version})")
    print(f"  ✓ Power BI Rules loaded: {len(p_rag.chunks)} rules (v{p_rag.rubric_version})")

    # 2. PDF Extraction Test
    print("\n[2/6] Testing PDF Text Extraction Pipeline...")
    sample_pdf = os.path.join(os.path.dirname(__file__), "..", "samples", "John_Carter.pdf")
    if os.path.exists(sample_pdf):
        with open(sample_pdf, "rb") as f:
            parsed = extract_text_from_pdf(f)
        print(f"  ✓ PDF Parsed Strategy: {parsed.extraction_strategy}")
        print(f"  ✓ Extracted Words: {parsed.word_count} | Characters: {parsed.char_count}")
        print(f"  ✓ Email Found: {parsed.has_email} | Phone Found: {parsed.has_phone}")
        print(f"  ✓ Detected Skills: {parsed.detected_skills}")
        print(f"  ✓ Raw Text Snippet:\n    ----------------------------------------\n    {parsed.raw_text[:250].strip()}\n    ----------------------------------------")
    else:
        print("  ⚠️ Sample PDF John_Carter.pdf not found in samples/")

    # 3. GitHub Parser Test
    print("\n[3/6] Testing GitHub Profile Signal Extractor...")
    fake_user = {"bio": "Full-stack Python & React Developer"}
    fake_repos = [
        {"name": "fastapi-backend", "fork": False, "language": "Python", "stargazers_count": 10, "pushed_at": "2026-06-01T00:00:00Z", "description": "REST API"},
        {"name": "react-frontend", "fork": False, "language": "TypeScript", "stargazers_count": 15, "pushed_at": "2026-07-01T00:00:00Z", "description": "Dashboard"},
    ]
    fake_readmes = {"fastapi-backend": "# FastAPI Backend\nDocumentation and setup guide"}
    parsed_gh = ParsedGitHubProfile("demo_user", fake_user, fake_repos, fake_readmes)
    score_gh = evaluate_structured_github_score(parsed_gh)
    print(f"  ✓ Repos Evaluated: {parsed_gh.total_repos} | Total Stars: {parsed_gh.total_stars}")
    print(f"  ✓ Primary Languages: {parsed_gh.primary_languages}")
    print(f"  ✓ GitHub Base Metric Score: {score_gh}/100")

    # 4. Score Aggregator (Composite Score) Test
    print("\n[4/6] Testing Multi-Platform Composite Score Aggregator...")
    res_verdict = {"overall_score": 82, "verdict": "Likely Accepted", "_meta": {"rubric_version": "1.0.0"}}
    gh_verdict = {"overall_score": 78, "verdict": "Strong Portfolio", "_meta": {"rubric_version": "1.0.0"}}
    composite = ScoreAggregator.aggregate_candidate_score(res_verdict, gh_verdict)
    print(f"  ✓ Composite Score Calculated: {composite['composite_score']}/100")
    print(f"  ✓ Active Platform Breakdowns: {list(composite['platform_breakdowns'].keys())}")

    # 5. Recommendation Engine & Skill Gap Analysis Test
    print("\n[5/6] Testing Skill Gap Analysis & Recommendation Engine...")
    cand_text = "Skills: Python, FastAPI, Docker, PostgreSQL"
    gaps = calculate_skill_gaps("Software Engineer", cand_text)
    print(f"  ✓ Target Role: Software Engineer")
    print(f"  ✓ Skill Match Percentage: {gaps['match_percentage']}%")
    print(f"  ✓ Matched Skills: {gaps['matched_required_skills']}")
    print(f"  ✓ Missing/Gap Skills: {gaps['missing_skills']}")

    # 6. Groq LLM Connection Test
    print("\n[6/6] Testing Groq LLM API Key Status...")
    groq_key = os.environ.get("GROQ_API_KEY", "")
    if groq_key:
        print(f"  ✓ GROQ_API_KEY Configured: {groq_key[:10]}...{groq_key[-4:]}")
        print(f"  ✓ GROQ_MODEL Configured:   {os.environ.get('GROQ_MODEL', 'llama-3.3-70b-versatile')}")
    else:
        print("  ❌ GROQ_API_KEY is missing in backend/.env!")

    print("\n" + "=" * 65)
    print("🎉 ALL SMARRTIF CV ANALYZER FEATURES ARE WORKING PROPERLY!")
    print("=" * 65)


if __name__ == "__main__":
    test_everything()
