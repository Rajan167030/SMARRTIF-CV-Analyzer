"""
recommendation_engine.py
-------------------------
Recommendation engine & real-time keyword suggestion module for SMARRTIF CV Analyzer.
Calculates skill gaps, target role alignment, candidate stage detection, live market trending roles,
and open internship/job opportunities using Tavily live search.
"""

import os
import re
from datetime import datetime
from typing import Dict, Any, List, Optional


COMMON_ROLE_SKILLS = {
    "software engineer": ["Python", "JavaScript", "Git", "REST APIs", "SQL", "Docker", "Data Structures", "Testing"],
    "frontend developer": ["JavaScript", "TypeScript", "React", "HTML5", "CSS3", "Git", "REST APIs", "Webpack/Vite"],
    "backend developer": ["Python", "Node.js", "SQL", "PostgreSQL", "MongoDB", "Docker", "REST APIs", "Microservices", "Git"],
    "data scientist": ["Python", "SQL", "Machine Learning", "Pandas", "NumPy", "Scikit-Learn", "Data Visualization", "Statistics"],
    "data analyst": ["SQL", "Excel", "Tableau", "Power BI", "Python", "Data Visualization", "Dashboarding", "Reporting"],
    "devops engineer": ["Linux", "Docker", "Kubernetes", "AWS", "CI/CD", "Terraform", "Python", "Bash", "Git"],
    "full stack developer": ["JavaScript", "TypeScript", "React", "Node.js", "Express", "SQL", "HTML5", "CSS3", "Git", "REST APIs", "Docker"],
    "mobile developer": ["React Native", "Flutter", "Swift", "Kotlin", "JavaScript", "iOS", "Android", "Git", "REST APIs"],
    "ml engineer": ["Python", "Machine Learning", "Deep Learning", "TensorFlow", "PyTorch", "Scikit-Learn", "SQL", "Docker", "Git"],
    "cloud engineer": ["AWS", "Azure", "GCP", "Linux", "Docker", "Kubernetes", "Terraform", "Python", "Bash", "Git"],
    "qa engineer": ["Testing", "Selenium", "Cypress", "Pytest", "Jest", "JavaScript", "Python", "Git", "QA", "CI/CD"],
    "product manager": ["Agile", "Scrum", "Jira", "System Design", "Data Analysis", "SQL", "Roadmapping", "Product Strategy"],
}


def extract_skills_from_text(text: str) -> List[str]:
    """Basic keyword extraction for tech skills."""
    skills_found = set()
    skill_patterns = [
        "python", "javascript", "typescript", "react", "vue", "angular", "node.js", "express",
        "django", "flask", "fastapi", "sql", "postgresql", "mysql", "mongodb", "redis",
        "docker", "kubernetes", "aws", "azure", "gcp", "git", "ci/cd", "rest apis", "graphql",
        "html", "css", "tailwincss", "bootstrap", "tableau", "power bi", "excel", "pandas",
        "numpy", "scikit-learn", "tensorflow", "pytorch", "machine learning", "deep learning",
        "react native", "flutter", "swift", "kotlin", "testing", "selenium", "cypress", "pytest", "jest"
    ]
    lower_text = text.lower()
    for skill in skill_patterns:
        if re.search(r"\b" + re.escape(skill) + r"\b", lower_text):
            # Normalize display capitalization
            skills_found.add(skill.title())
    return sorted(list(skills_found))


def calculate_skill_gaps(target_role: str, detected_text: str) -> Dict[str, Any]:
    """
    Calculates missing skills: required_skills(target_role) - detected_skills(user_profile).
    """
    clean_role = target_role.strip().lower()
    required = COMMON_ROLE_SKILLS.get(clean_role, COMMON_ROLE_SKILLS["software engineer"])
    detected = extract_skills_from_text(detected_text)

    detected_set = {s.lower() for s in detected}
    missing = [req for req in required if req.lower() not in detected_set]
    matched = [req for req in required if req.lower() in detected_set]

    match_percentage = round((len(matched) / float(len(required))) * 100) if required else 100

    return {
        "target_role": target_role,
        "match_percentage": match_percentage,
        "detected_skills": detected,
        "matched_required_skills": matched,
        "missing_skills": missing,
    }


def generate_recommendation_prompt(gap_analysis: Dict[str, Any], candidate_summary: str) -> str:
    """Generates structured prompt for Groq LLM to return personalized SMARRTIF recommendations."""
    return f"""Target Role: {gap_analysis['target_role']}
Match Score: {gap_analysis['match_percentage']}%
Detected Skills: {', '.join(gap_analysis['detected_skills'])}
Missing High-Priority Skills: {', '.join(gap_analysis['missing_skills'])}

Candidate Portfolio Context:
{candidate_summary}

Produce a JSON recommendations object matching this exact schema:
{{
  "recommendations": [
    {{
      "gap": "<missing skill or profile weak point>",
      "action_item": "<concrete project or addition to build>",
      "smarrtif_service_suggestion": "<relevant SMARRTIF module or learning track to bridge this gap>"
    }}
  ]
}}"""


def detect_candidate_stage(resume_text: str) -> dict:
    """
    Determines if candidate is a current student (pursuing degree) or a graduate,
    based on textual signals in the resume (education section, dates, keywords).
    Returns: {"stage": "student"|"graduate", "confidence": "high"|"medium"|"low", "signal": "<reason>"}
    """
    text_lower = resume_text.lower()
    current_year = datetime.now().year

    student_signals = [
        "pursuing", "expected graduation", "expected in", "currently enrolled",
        "current student", "final year", "3rd year", "2nd year", "1st year",
        "undergraduate student", "in progress", "anticipated graduation"
    ]
    for signal in student_signals:
        if signal in text_lower:
            return {"stage": "student", "confidence": "high", "signal": f"Found phrase: '{signal}'"}

    # Look for graduation year mentions and compare to current year
    year_matches = re.findall(r"\b(20[1-3][0-9])\b", resume_text)
    years = [int(y) for y in year_matches]
    if years:
        max_year = max(years)
        if max_year > current_year:
            return {"stage": "student", "confidence": "medium", "signal": f"Future graduation year detected: {max_year}"}
        elif max_year <= current_year:
            return {"stage": "graduate", "confidence": "medium", "signal": f"Latest year mentioned: {max_year} (past/current)"}

    # Fallback: check for work experience section presence
    if "work experience" in text_lower or "professional experience" in text_lower or "employment" in text_lower:
        return {"stage": "graduate", "confidence": "low", "signal": "Work experience section present, no explicit student signals"}

    return {"stage": "student", "confidence": "low", "signal": "No clear graduate signals found — defaulting to student/early-career"}


def determine_eligible_roles(detected_text: str, top_n: int = 3):
    """Ranks ALL known roles by match percentage against candidate's detected skills."""
    detected = extract_skills_from_text(detected_text)
    detected_set = {s.lower() for s in detected}
    ranked = []
    for role, required_skills in COMMON_ROLE_SKILLS.items():
        matched = [s for s in required_skills if s.lower() in detected_set]
        missing = [s for s in required_skills if s.lower() not in detected_set]
        match_pct = round((len(matched) / float(len(required_skills))) * 100) if required_skills else 0
        ranked.append({
            "role": role.title(),
            "match_percentage": match_pct,
            "matched_skills": matched,
            "missing_skills": missing,
        })
    ranked.sort(key=lambda r: r["match_percentage"], reverse=True)
    return ranked[:top_n]


def get_trending_roles(candidate_field: str = "software engineering") -> dict:
    """Fetches currently trending tech job roles using Tavily live web search. Falls back to static list on failure."""
    api_key = os.environ.get("TAVILY_API_KEY", "").strip()
    fallback = {
        "summary": None,
        "fallback_list": [
            {"role": "AI Engineer", "why_trending": "Surge in demand for LLM-integrated products"},
            {"role": "Data Engineer", "why_trending": "Growing need for scalable data pipelines"},
            {"role": "DevOps Engineer", "why_trending": "Continued cloud infrastructure adoption"},
            {"role": "Platform Engineer", "why_trending": "Internal developer platform investments"},
            {"role": "Cloud Security Engineer", "why_trending": "Rising cloud-native security concerns"},
        ],
        "sources": [],
    }
    if not api_key:
        return fallback
    try:
        from tavily import TavilyClient
        client = TavilyClient(api_key=api_key)
        response = client.search(
            query=f"most in-demand trending tech job roles 2026 {candidate_field}",
            search_depth="advanced",
            max_results=5,
            include_answer=True,
        )
        return {
            "summary": response.get("answer", ""),
            "fallback_list": [],
            "sources": [{"title": r.get("title"), "url": r.get("url")} for r in response.get("results", [])],
        }
    except Exception as e:
        print(f"[Tavily Warning] Could not fetch trending roles ({e}). Using fallback list.")
        return fallback


def search_open_opportunities(resume_text: str, stage_info: dict, eligible_roles: list, location: str = "India") -> dict:
    """
    Searches for live, currently-open job or internship postings matching the candidate's
    detected stage (student -> internships, graduate -> entry-level/experienced jobs) and
    their top eligible role(s). Uses Tavily live web search.
    """
    api_key = os.environ.get("TAVILY_API_KEY", "").strip()
    top_role = eligible_roles[0]["role"] if eligible_roles else "software developer"
    stage = stage_info.get("stage", "student")

    if stage == "student":
        query = f"open software internships for students {top_role} {location} apply now 2026"
        posting_type = "internship"
    else:
        query = f"open jobs hiring now {top_role} {location} apply 2026"
        posting_type = "job"

    if not api_key:
        return {
            "posting_type": posting_type,
            "summary": None,
            "listings": [],
            "note": "TAVILY_API_KEY not set — live search unavailable. Add it to backend/.env.",
        }

    try:
        from tavily import TavilyClient
        client = TavilyClient(api_key=api_key)
        response = client.search(
            query=query,
            search_depth="advanced",
            max_results=6,
            include_answer=True,
        )
        return {
            "posting_type": posting_type,
            "summary": response.get("answer", ""),
            "listings": [
                {"title": r.get("title"), "url": r.get("url"), "snippet": r.get("content", "")[:200]}
                for r in response.get("results", [])
            ],
            "note": None,
        }
    except Exception as e:
        return {
            "posting_type": posting_type,
            "summary": None,
            "listings": [],
            "note": f"Search failed: {e}",
        }
