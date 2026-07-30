"""
analyze_real_terminal.py
------------------------
Interactive Terminal CLI for Real PDF & Real GitHub Profile Evaluation.
Calls actual pdfplumber text extraction, GitHub REST API, RAG Engine, and Groq LLM.

Usage:
    python backend/analyze_real_terminal.py [pdf_path] [github_username]

Examples:
    python backend/analyze_real_terminal.py samples/sample_resume_ACCEPTED_Sarah_Nguyen.pdf torvalds
    python backend/analyze_real_terminal.py samples/sample_resume_REJECTED_John_Carter.pdf octocat
"""

import os
import sys
import json

sys.path.insert(0, os.path.dirname(__file__))

from dotenv import load_dotenv
load_dotenv()

from resume_parser import extract_text_from_pdf
from github_parser import fetch_github_profile, evaluate_structured_github_score
from rag_engine import RAGEngine
from score_aggregator import ScoreAggregator
from recommendation_engine import (
    calculate_skill_gaps,
    determine_eligible_roles,
    get_trending_roles,
    detect_candidate_stage,
    search_open_opportunities,
)
from groq import Groq

# Initialize RAG Engines
KB_DIR = os.path.join(os.path.dirname(__file__), "knowledge_base")
resume_rag = RAGEngine(knowledge_base_path=os.path.join(KB_DIR, "resume_rules.json"), use_embeddings=False)
github_rag = RAGEngine(knowledge_base_path=os.path.join(KB_DIR, "github_rules.json"), use_embeddings=False)

GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "").strip()
GROQ_MODEL = os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile").strip()


def call_groq_json(system_prompt: str, user_prompt: str) -> dict:
    if not GROQ_API_KEY:
        raise ValueError("GROQ_API_KEY is missing in backend/.env!")
    client = Groq(api_key=GROQ_API_KEY)
    completion = client.chat.completions.create(
        model=GROQ_MODEL,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.2,
        max_tokens=3000,
        response_format={"type": "json_object"},
    )
    return json.loads(completion.choices[0].message.content)


def analyze_real_pdf(pdf_path: str) -> dict:
    print(f"\n📄 [1/2] ANALYZING RESUME PDF: {pdf_path}...")
    if not os.path.exists(pdf_path):
        print(f"❌ File not found: {pdf_path}")
        return None

    with open(pdf_path, "rb") as f:
        parsed = extract_text_from_pdf(f)

    print(f"   Extraction Strategy Used: {parsed.extraction_strategy}")
    print(f"   Extracted Words: {parsed.word_count} | Characters: {parsed.char_count}")

    rag_context = resume_rag.as_prompt_context(parsed.raw_text)
    signal_block = parsed.to_signal_block()
    user_prompt = f"RESUME TEXT:\n{parsed.raw_text}\n\nMEASURED SIGNALS:\n{signal_block}\n\nRETRIEVED GUIDELINES:\n{rag_context}"

    from app import RESUME_SYSTEM_PROMPT
    print("   🤖 Querying Groq LLM (llama-3.3-70b-versatile)...")
    result = call_groq_json(RESUME_SYSTEM_PROMPT, user_prompt)
    result["_meta"] = {
        "word_count": parsed.word_count,
        "page_count": parsed.page_count,
        "extraction_strategy": parsed.extraction_strategy,
        "raw_text": parsed.raw_text,
    }

    stage_info = detect_candidate_stage(parsed.raw_text)
    eligible = determine_eligible_roles(parsed.raw_text, top_n=3)
    result["candidate_stage"] = stage_info
    result["eligible_roles"] = eligible
    result["market_trending_roles"] = get_trending_roles()
    result["open_opportunities"] = search_open_opportunities(parsed.raw_text, stage_info, eligible)

    return result


def analyze_real_github(username: str) -> dict:
    print(f"\n🐙 [2/2] ANALYZING REAL GITHUB PROFILE: @{username}...")
    try:
        parsed_gh = fetch_github_profile(username=username)
    except Exception as e:
        print(f"❌ Could not fetch GitHub user @{username}: {str(e)}")
        return None

    structured_score = evaluate_structured_github_score(parsed_gh)
    rag_text = parsed_gh.extract_text_for_rag()
    rag_context = github_rag.as_prompt_context(rag_text)
    signal_block = parsed_gh.to_signal_block()

    user_prompt = f"GITHUB SIGNALS:\n{signal_block}\nMetric Base Score: {structured_score}/100\n\nTEXT:\n{rag_text}\n\nRETRIEVED RULES:\n{rag_context}"

    from app import GITHUB_SYSTEM_PROMPT
    print("   🤖 Querying Groq LLM for GitHub Audit...")
    result = call_groq_json(GITHUB_SYSTEM_PROMPT, user_prompt)
    result["_meta"] = {
        "username": username,
        "total_repos": parsed_gh.total_repos,
        "original_repos": parsed_gh.original_count,
        "total_stars": parsed_gh.total_stars,
        "readme_completeness": parsed_gh.readme_completeness,
    }
    return result


def print_report(res_eval: dict, gh_eval: dict):
    print("\n" + "=" * 70)
    print("                      📊 REAL AUDIT RESULTS REPORT")
    print("=" * 70)

    if res_eval:
        ep = res_eval.get("extracted_profile", {})
        print("\n--- 📄 RESUME AUDIT RESULTS ---")
        print(f"Candidate Name:    {ep.get('candidate_name', 'N/A')}")
        print(f"Overall Score:     {res_eval.get('overall_score')}/100")
        print(f"Verdict:           {res_eval.get('verdict')}")
        print(f"Verdict Reason:    {res_eval.get('verdict_reason')}")
        print(f"ATS Score:         {res_eval.get('ats_compatibility', {}).get('score')}/100")

        print("\n  [Extracted Raw Resume Text]")
        print(res_eval.get("_meta", {}).get("raw_text", "N/A"))

        print("\n  [Extracted Profile Details]")
        print(f"  • Education:       {ep.get('education')}")
        print(f"  • Skills:          {ep.get('skills_by_category')}")
        print(f"  • Work Experience: {ep.get('work_experience')}")
        print(f"  • Projects:        {ep.get('projects')}")

        print("\n  [Key Strengths]")
        for s in res_eval.get("strengths", []):
            print(f"   ✓ {s.get('point')} — {s.get('why_it_matters')}")

        print("\n  [Flagged Flaws]")
        for f in res_eval.get("flaws", []):
            print(f"   ⚠️ [{f.get('severity')}] {f.get('issue')} — Fix: {f.get('fix')}")

        print("\n  [Top Priority Fixes]")
        for fix in res_eval.get("top_3_priority_fixes", []):
            print(f"   🎯 {fix}")

        stage = res_eval.get("candidate_stage", {})
        print(f"\n  [Candidate Stage Detected]")
        print(f"   Stage: {stage.get('stage', 'unknown').upper()} (confidence: {stage.get('confidence')})")
        print(f"   Reason: {stage.get('signal')}")

        print("\n  [Eligible Job Roles — Ranked by Fit]")
        for r in res_eval.get("eligible_roles", []):
            print(f"   🎯 {r['role']} — {r['match_percentage']}% match")
            print(f"      Matched: {', '.join(r['matched_skills']) if r['matched_skills'] else 'none'}")
            print(f"      Missing: {', '.join(r['missing_skills']) if r['missing_skills'] else 'none'}")

        trending = res_eval.get("market_trending_roles", {})
        print("\n  [Market Trending Roles — Live Data]")
        if trending.get("summary"):
            print(f"   {trending['summary']}")
        else:
            for t in trending.get("fallback_list", []):
                print(f"   📈 {t['role']} — {t['why_trending']}")

        opps = res_eval.get("open_opportunities", {})
        print(f"\n  [Open {opps.get('posting_type', 'Opportunities').title()}s — Live Search]")
        if opps.get("note"):
            print(f"   ⚠️ {opps['note']}")
        if opps.get("summary"):
            print(f"   {opps['summary']}")
        for listing in opps.get("listings", []):
            print(f"   🔗 {listing['title']}")
            print(f"      {listing['url']}")

    if gh_eval:
        meta = gh_eval.get("_meta", {})
        print("\n--- 🐙 GITHUB AUDIT RESULTS ---")
        print(f"GitHub Handle:     @{meta.get('username')}")
        print(f"Overall Score:     {gh_eval.get('overall_score')}/100")
        print(f"Verdict:           {gh_eval.get('verdict')}")
        print(f"Verdict Reason:    {gh_eval.get('verdict_reason')}")
        print(f"Repos Audited:     {meta.get('total_repos')} public ({meta.get('original_repos')} original)")
        print(f"Total Stars:       {meta.get('total_stars')}")
        print(f"README Ratio:      {int(meta.get('readme_completeness', 0)*100)}%")

        print("\n  [GitHub Strengths]")
        for s in gh_eval.get("strengths", []):
            print(f"   ✓ {s.get('point')} — {s.get('why_it_matters')}")

        print("\n  [GitHub Red Flags / Flaws]")
        for f in gh_eval.get("flaws", []):
            print(f"   ⚠️ [{f.get('severity')}] {f.get('issue')} — Fix: {f.get('fix')}")

    if res_eval or gh_eval:
        comp = ScoreAggregator.aggregate_candidate_score(res_eval, gh_eval)
        print("\n" + "=" * 70)
        print(f"🏆 COMPOSITE OVERALL CANDIDATE AUDIT SCORE: {comp.get('composite_score')}/100")
        print("=" * 70 + "\n")


def main():
    pdf_path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "..", "samples", "sample_resume_ACCEPTED_Sarah_Nguyen.pdf")
    username = sys.argv[2] if len(sys.argv) > 2 else "octocat"

    print("=" * 70)
    print(" 🔥 REAL LIVE EVALUATION ENGINE — TERMINAL RUNNER")
    print("=" * 70)

    res_eval = analyze_real_pdf(pdf_path)
    gh_eval = analyze_real_github(username)
    print_report(res_eval, gh_eval)


if __name__ == "__main__":
    main()
