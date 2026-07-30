"""
test_mvp.py
-------------
Verification test suite for SMARRTIF CV Analyzer MVP Checkpoint.
Validates:
 1. Generic RAG engine loading (resume_rules & github_rules) + versioning.
 2. GitHub profile signal parsing & metrics calculation.
 3. Score aggregation & transparency layer.
 4. Skill gap recommendation engine.
"""

import sys
import os

# Ensure backend directory is in python path
sys.path.insert(0, os.path.dirname(__file__))

from rag_engine import RAGEngine
from github_parser import ParsedGitHubProfile, evaluate_structured_github_score
from score_aggregator import ScoreAggregator
from recommendation_engine import calculate_skill_gaps, extract_skills_from_text


def test_rag_engine():
    print("[1/4] Testing Generic RAG Engine...")
    resume_kb = os.path.join(os.path.dirname(__file__), "knowledge_base", "resume_rules.json")
    github_kb = os.path.join(os.path.dirname(__file__), "knowledge_base", "github_rules.json")

    rag_r = RAGEngine(resume_kb)
    assert rag_r.rubric_version == "1.0.0", f"Unexpected version: {rag_r.rubric_version}"
    assert len(rag_r.chunks) >= 40, f"Resume rules count: {len(rag_r.chunks)}"

    rag_g = RAGEngine(github_kb)
    assert rag_g.rubric_version == "1.0.0"
    assert len(rag_g.chunks) >= 10, f"GitHub rules count: {len(rag_g.chunks)}"

    retrieved = rag_g.retrieve("Repository has no README file and no tests", top_k_per_category=2)
    assert "repo_quality" in retrieved
    print("  ✓ RAGEngine loaded resume and github knowledge bases cleanly.")


def test_github_parser():
    print("[2/4] Testing GitHub Parser & Signal Extractor...")
    fake_user_meta = {"bio": "Full-stack python developer"}
    fake_repos = [
        {"name": "project-alpha", "fork": False, "language": "Python", "stargazers_count": 5, "pushed_at": "2026-06-01T00:00:00Z", "description": "API backend"},
        {"name": "project-beta", "fork": False, "language": "JavaScript", "stargazers_count": 12, "pushed_at": "2026-07-01T00:00:00Z", "description": "React web app"},
        {"name": "awesome-fork", "fork": True, "language": "Python", "stargazers_count": 0, "pushed_at": "2025-01-01T00:00:00Z", "description": "Forked tool"},
    ]
    fake_readmes = {"project-alpha": "# Project Alpha\nPython REST API documentation"}

    parsed = ParsedGitHubProfile("testuser", fake_user_meta, fake_repos, fake_readmes)
    assert parsed.total_repos == 3
    assert parsed.original_count == 2
    assert parsed.forked_count == 1
    assert parsed.total_stars == 17
    assert "Python" in parsed.primary_languages

    score = evaluate_structured_github_score(parsed)
    assert 50 <= score <= 100, f"Score out of range: {score}"
    print(f"  ✓ Parsed fake profile cleanly. Structured Score: {score}/100.")


def test_score_aggregator():
    print("[3/4] Testing Score Aggregator & Transparency Layer...")
    res_v = {"overall_score": 85, "verdict": "Likely Accepted", "_meta": {"rubric_version": "1.0.0"}}
    gh_v = {"overall_score": 75, "verdict": "Strong Portfolio", "_meta": {"rubric_version": "1.0.0"}}

    comp = ScoreAggregator.aggregate_candidate_score(res_v, gh_v)
    assert comp["composite_score"] == 81, f"Expected 81, got {comp['composite_score']}"
    assert "resume" in comp["platform_breakdowns"]
    assert "github" in comp["platform_breakdowns"]
    assert comp["retention_policy"]["raw_text_retained"] is False
    print(f"  ✓ Composite Score: {comp['composite_score']}/100. Audit breakdown intact.")


def test_recommendation_engine():
    print("[4/4] Testing Recommendation & Keyword Engine...")
    text = "Experienced in Python, SQL, REST APIs, and Docker."
    gaps = calculate_skill_gaps("Software Engineer", text)
    assert "Testing" in gaps["missing_skills"]
    assert "Python" in gaps["matched_required_skills"]
    print("  ✓ Skill gaps computed correctly.")


def run_all_tests():
    print("=== SMARRTIF CV Analyzer MVP Verification Test Suite ===\n")
    test_rag_engine()
    test_github_parser()
    test_score_aggregator()
    test_recommendation_engine()
    print("\n🎉 ALL MVP CHECKPOINT UNIT TESTS PASSED SUCCESSFULLY!")


if __name__ == "__main__":
    run_all_tests()
