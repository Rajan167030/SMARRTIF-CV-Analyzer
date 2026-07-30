"""
linkedin_parser.py
--------------------
Parses candidate LinkedIn PDF export files.
Extracts headline quality, summary completeness, experience items, and red flags.
"""

import re
from typing import Dict, Any, List
from resume_parser import extract_text_from_pdf


class ParsedLinkedInProfile:
    def __init__(self, raw_text: str):
        self.raw_text = raw_text
        lines = [l.strip() for l in raw_text.split("\n") if l.strip()]

        self.name = lines[0] if lines else "Candidate"
        self.headline = lines[1] if len(lines) > 1 else ""
        self.has_summary = "summary" in raw_text.lower() or "about" in raw_text.lower()
        self.word_count = len(raw_text.split())
        self.experience_keywords_count = len(re.findall(r"\b(experience|manager|engineer|developer|lead|director|analyst|specialist)\b", raw_text, re.IGNORECASE))

        self.red_flags = []
        if len(self.headline) < 15:
            self.red_flags.append("LinkedIn headline is vague or missing key job role keywords.")
        if not self.has_summary:
            self.red_flags.append("Missing About/Summary section in LinkedIn profile.")
        if self.word_count < 80:
            self.red_flags.append("LinkedIn profile export contains minimal detail.")

    def to_signal_block(self) -> str:
        return f"""Name: {self.name}
Headline: {self.headline}
Has About/Summary: {'YES' if self.has_summary else 'NO'}
Total Word Count: {self.word_count}
Experience Keywords Found: {self.experience_keywords_count}
Red Flags: {'; '.join(self.red_flags) if self.red_flags else 'None'}"""


def extract_linkedin_pdf(file_stream) -> ParsedLinkedInProfile:
    parsed = extract_text_from_pdf(file_stream)
    return ParsedLinkedInProfile(parsed.raw_text)


def evaluate_structured_linkedin_score(profile: ParsedLinkedInProfile) -> int:
    score = 60
    if len(profile.headline) >= 20:
        score += 15
    if profile.has_summary:
        score += 15
    if profile.experience_keywords_count > 5:
        score += 10
    score -= len(profile.red_flags) * 15
    return max(min(score, 100), 0)
