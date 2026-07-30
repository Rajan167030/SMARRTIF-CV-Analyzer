"""
score_aggregator.py
---------------------
Aggregates sub-scores and transparency breakdowns across multi-platform candidate evaluations.
Enforces rubric versioning and data retention rules for sensitive third-party payloads.

CHANGES IN THIS VERSION:
  - linkedin_verdict is now a native parameter, mirroring resume/github, instead of
    being patched into the result dict after aggregation. Weights were rebalanced
    across all five platforms so they sum to 1.0 when everything is connected.
"""

from typing import Dict, Any, List, Optional
import time


class ScoreAggregator:
    @staticmethod
    def aggregate_candidate_score(
        resume_verdict: Optional[Dict[str, Any]] = None,
        github_verdict: Optional[Dict[str, Any]] = None,
        linkedin_verdict: Optional[Dict[str, Any]] = None,
        tableau_verdict: Optional[Dict[str, Any]] = None,
        powerbi_verdict: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Combines per-platform sub-scores into a composite candidate score with explicit breakdowns.
        Weights (used when the platform is present; automatically renormalized over
        whichever platforms are actually connected):
          Resume: 0.30, GitHub: 0.25, LinkedIn: 0.20, Tableau: 0.125, Power BI: 0.125
        """
        platform_scores = []
        breakdowns = {}

        if resume_verdict and "overall_score" in resume_verdict:
            score = resume_verdict["overall_score"]
            platform_scores.append(("Resume", score, 0.30))
            breakdowns["resume"] = {
                "score": score,
                "verdict": resume_verdict.get("verdict", "Evaluated"),
                "verdict_reason": resume_verdict.get("verdict_reason", ""),
                "rubric_version": resume_verdict.get("_meta", {}).get("rubric_version", "1.0.0"),
                "key_flaws": [f.get("issue") for f in resume_verdict.get("flaws", []) if isinstance(f, dict)],
                "top_strengths": [s.get("point") for s in resume_verdict.get("strengths", []) if isinstance(s, dict)],
            }

        if github_verdict and "overall_score" in github_verdict:
            score = github_verdict["overall_score"]
            platform_scores.append(("GitHub", score, 0.25))
            breakdowns["github"] = {
                "score": score,
                "verdict": github_verdict.get("verdict", "Evaluated"),
                "verdict_reason": github_verdict.get("verdict_reason", ""),
                "rubric_version": github_verdict.get("_meta", {}).get("rubric_version", "1.0.0"),
                "key_flaws": [f.get("issue") for f in github_verdict.get("flaws", []) if isinstance(f, dict)],
                "top_strengths": [s.get("point") for s in github_verdict.get("strengths", []) if isinstance(s, dict)],
            }

        if linkedin_verdict and "overall_score" in linkedin_verdict:
            score = linkedin_verdict["overall_score"]
            platform_scores.append(("LinkedIn", score, 0.20))
            breakdowns["linkedin"] = {
                "score": score,
                "verdict": linkedin_verdict.get("verdict", "Evaluated"),
                "verdict_reason": linkedin_verdict.get("verdict_reason", ""),
                "rubric_version": linkedin_verdict.get("_meta", {}).get("rubric_version", "1.0.0"),
                "key_flaws": [f.get("issue") for f in linkedin_verdict.get("flaws", []) if isinstance(f, dict)],
                "top_strengths": [s.get("point") for s in linkedin_verdict.get("strengths", []) if isinstance(s, dict)],
            }

        if tableau_verdict and "overall_score" in tableau_verdict:
            score = tableau_verdict["overall_score"]
            platform_scores.append(("Tableau", score, 0.125))
            breakdowns["tableau"] = tableau_verdict

        if powerbi_verdict and "overall_score" in powerbi_verdict:
            score = powerbi_verdict["overall_score"]
            platform_scores.append(("PowerBI", score, 0.125))
            breakdowns["powerbi"] = powerbi_verdict

        if not platform_scores:
            return {
                "composite_score": 0,
                "status": "No platforms evaluated",
                "breakdowns": {},
                "timestamp": int(time.time()),
            }

        # Normalize weights based on connected platforms
        total_weight = sum(w for _, _, w in platform_scores)
        weighted_sum = sum(score * w for _, score, w in platform_scores)
        composite_score = round(weighted_sum / total_weight)

        return {
            "composite_score": composite_score,
            "connected_platforms_count": len(platform_scores),
            "platform_breakdowns": breakdowns,
            "retention_policy": {
                "raw_text_retained": False,
                "retention_days": 30,
                "policy": "Raw scraped payloads are purged post-analysis; derived audit scores are preserved.",
            },
            "evaluated_at": int(time.time()),
        }