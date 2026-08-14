"""
resume_parser.py
------------------
Extracts raw text and rich structural signals from an uploaded PDF resume.

Multi-Strategy Extraction Pipeline:
  Strategy A — pdfplumber full text + table extraction (works for most PDFs)
  Strategy B — pdfplumber word-level coordinate grouping (better for graphic/Canva PDFs)
  Strategy C — pdfplumber raw character proximity joining (last resort for stubborn PDFs)

Signal extraction is grounded in measurable document facts, not LLM guesses.
The signals are passed alongside raw text and RAG context so the model's judgment
is anchored in real, verifiable document properties.
"""

import re
import pdfplumber

# ---------------------------------------------------------------------------
# SECTION KEYWORDS — 80+ semantic variants to catch any resume style/format
# ---------------------------------------------------------------------------
SECTION_KEYWORDS = [
    # Experience variants
    "experience", "work experience", "employment", "professional experience",
    "work history", "career history", "professional background", "relevant experience",
    "internship", "internships", "apprenticeship", "fellowship", "residency",
    "job history", "employment history", "previous experience", "past experience",
    "industry experience", "consulting experience",

    # Skills variants
    "skills", "technical skills", "core competencies", "technical proficiencies",
    "tools & technologies", "tools and technologies", "tech stack", "technology stack",
    "programming languages", "software proficiencies", "key skills", "areas of expertise",
    "technical expertise", "hard skills", "soft skills", "tools", "frameworks",
    "technologies", "languages", "competencies", "proficiencies", "expertise",
    "skill set", "technical stack", "development tools",

    # Education variants
    "education", "academic background", "qualifications", "academic history",
    "educational background", "coursework", "degrees", "academic credentials",
    "academic qualifications", "schooling", "university", "college",

    # Projects variants
    "projects", "portfolio", "personal projects", "open source", "side projects",
    "case studies", "academic projects", "research projects", "notable projects",
    "key projects", "featured projects", "project work", "technical projects",
    "capstone", "thesis", "dissertation",

    # Achievements variants
    "achievements", "awards", "accomplishments", "honors", "recognition",
    "impact", "highlights", "key contributions", "career highlights", "accolades",
    "distinctions", "scholarship", "scholarships", "prize", "prizes",

    # Summary/Profile variants
    "summary", "objective", "professional summary", "career objective",
    "profile", "about me", "professional profile", "executive summary",
    "personal statement", "overview", "introduction", "bio", "about",
    "career summary", "professional overview", "candidate profile",

    # Certifications variants
    "certifications", "certificates", "credentials", "licenses", "license",
    "professional development", "training", "badges", "accreditations",
    "certification", "professional certifications", "technical certifications",

    # Contact variants
    "contact", "contact information", "contact details", "reach me", "get in touch",

    # Volunteer / Community
    "volunteer", "volunteering", "community", "community involvement",
    "leadership", "extracurricular", "activities", "clubs", "societies",

    # Research / Publications
    "publications", "research", "patents", "papers", "conferences", "speaking",
    "workshops", "presentations", "talks",

    # Miscellaneous
    "languages", "interests", "hobbies", "references", "referees",
    "mentorship", "mentoring", "teaching", "tutoring",
]

# ---------------------------------------------------------------------------
# SKILL FINGERPRINTING — detect skills directly from text
# ---------------------------------------------------------------------------
SKILL_CATEGORIES = {
    "Languages": [
        "python", "javascript", "typescript", "java", "c++", "c#", "c", "ruby",
        "go", "golang", "rust", "swift", "kotlin", "php", "scala", "r", "matlab",
        "bash", "shell", "powershell", "perl", "lua", "dart", "elixir", "haskell",
        "objective-c", "cobol", "fortran", "assembly",
    ],
    "Frontend": [
        "react", "vue", "angular", "next.js", "nuxt", "svelte", "html", "css",
        "sass", "tailwind", "bootstrap", "jquery", "webpack", "vite", "redux",
        "graphql", "rest api", "restful",
    ],
    "Backend": [
        "node.js", "express", "django", "flask", "fastapi", "spring", "rails",
        "laravel", "asp.net", ".net", "fastapi", "tornado", "aiohttp",
    ],
    "Databases": [
        "sql", "mysql", "postgresql", "sqlite", "mongodb", "redis", "elasticsearch",
        "cassandra", "dynamodb", "firebase", "oracle", "mssql", "mariadb", "neo4j",
        "influxdb", "bigquery", "snowflake", "redshift",
    ],
    "Cloud & DevOps": [
        "aws", "azure", "gcp", "google cloud", "docker", "kubernetes", "k8s",
        "terraform", "ansible", "jenkins", "github actions", "gitlab ci", "circleci",
        "prometheus", "grafana", "helm", "nginx", "apache", "linux",
    ],
    "Data & ML": [
        "machine learning", "deep learning", "tensorflow", "pytorch", "keras",
        "scikit-learn", "pandas", "numpy", "scipy", "matplotlib", "seaborn",
        "tableau", "power bi", "spark", "hadoop", "airflow", "dbt", "mlops",
        "llm", "nlp", "computer vision", "data science", "data engineering",
        "data analysis", "data visualization", "statistics",
    ],
    "Testing & Quality": [
        "testing", "unit testing", "integration testing", "jest", "pytest",
        "selenium", "cypress", "playwright", "tdd", "bdd", "qa", "quality assurance",
    ],
    "Practices": [
        "agile", "scrum", "kanban", "ci/cd", "git", "github", "gitlab", "bitbucket",
        "jira", "confluence", "microservices", "rest", "grpc", "solid", "design patterns",
        "system design", "object oriented", "functional programming",
    ],
    "Mobile": [
        "android", "ios", "react native", "flutter", "xamarin", "ionic",
        "swift", "kotlin",
    ],
}

# ---------------------------------------------------------------------------
# REGEX PATTERNS
# ---------------------------------------------------------------------------
EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")
PHONE_RE = re.compile(r"(\+?\d{1,3}[\s.-]?)?(\(?\d{3,4}\)?[\s.-]?)?\d{3}[\s.-]?\d{4}")
LINKEDIN_RE = re.compile(r"(?:https?://)?(?:www\.)?linkedin\.com/in/[A-Za-z0-9\-_/]+", re.IGNORECASE)
GITHUB_RE = re.compile(r"(?:https?://)?(?:www\.)?github\.com/[A-Za-z0-9\-_/]+", re.IGNORECASE)
GENERAL_URL_RE = re.compile(r"(https?://[^\s)]+|(?:www\.|github\.com|linkedin\.com)[^\s)]+)", re.IGNORECASE)
METRIC_RE = re.compile(
    r"(\$\d[\d,]*\.?\d*\+?|\d+(\.\d+)?\s?%"
    r"|\b\d{2,}\+?\s?(users|clients|hours|projects|people|members|engineers|countries|employees|customers|requests|transactions|ms|records)\b"
    r"|\d+x\s+(faster|improvement|reduction|increase|growth))",
    re.IGNORECASE,
)
BULLET_RE = re.compile(r"^\s*[•\-\*▪●○◦‣∙→►]\s+", re.MULTILINE)
CID_ARTIFACT_RE = re.compile(r"\(cid:\d+\)\s*")
ACTION_VERB_RE = re.compile(
    r"\b(led|built|engineered|architected|designed|developed|created|launched|delivered|"
    r"managed|scaled|optimized|improved|reduced|increased|grew|mentored|trained|"
    r"automated|implemented|deployed|integrated|migrated|refactored|owned|drove|"
    r"established|founded|transformed|accelerated|enabled|spearheaded|pioneered)\b",
    re.IGNORECASE,
)
WEAK_VERBS = [
    "responsible for", "helped with", "worked on", "was tasked with",
    "in charge of", "assisted with", "participated in", "involved in",
]
EDUCATION_INSTITUTION_RE = re.compile(
    r"\b(iit|nit|bits|iiit|iim|university|college|institute|school of|academy|"
    r"mit|stanford|harvard|oxford|cambridge|caltech|cmu|georgia tech)\b",
    re.IGNORECASE,
)


# ---------------------------------------------------------------------------
# ParsedResume
# ---------------------------------------------------------------------------
class ParsedResume:
    def __init__(self, raw_text: str, page_count: int, extraction_strategy: str = "A", pdf_hyperlinks: list = None):
        self.raw_text = raw_text
        self.page_count = page_count
        self.extraction_strategy = extraction_strategy
        self.word_count = len(raw_text.split())
        self.char_count = len(raw_text)
        self.bullet_count = len(BULLET_RE.findall(raw_text))
        self.has_email = bool(EMAIL_RE.search(raw_text))
        self.has_phone = bool(PHONE_RE.search(raw_text))

        # Extract all URLs (from raw text + PDF annotation hyperlinks)
        raw_urls = GENERAL_URL_RE.findall(raw_text)
        text_urls = [u[0] if isinstance(u, tuple) else u for u in raw_urls]
        all_urls = list(set((pdf_hyperlinks or []) + text_urls))

        # Clean URLs
        cleaned_urls = []
        for u in all_urls:
            u_clean = u.rstrip(".,;)>]")
            if not u_clean.startswith("http://") and not u_clean.startswith("https://"):
                u_clean = "https://" + u_clean
            if len(u_clean) > 8 and u_clean not in cleaned_urls:
                cleaned_urls.append(u_clean)

        self.extracted_all_links = cleaned_urls
        self.linkedin_links = [u for u in cleaned_urls if "linkedin.com" in u.lower()]
        self.github_links = [u for u in cleaned_urls if "github.com" in u.lower()]
        self.other_links = [u for u in cleaned_urls if "linkedin.com" not in u.lower() and "github.com" not in u.lower()]

        self.has_linkedin = bool(self.linkedin_links or LINKEDIN_RE.search(raw_text))
        self.has_github = bool(self.github_links or GITHUB_RE.search(raw_text))

        self.metric_mentions = METRIC_RE.findall(raw_text)
        self.metric_count = len(self.metric_mentions)
        self.sections_found = sorted({
            kw for kw in SECTION_KEYWORDS
            if re.search(rf"(?<!\w){re.escape(kw)}(?!\w)", raw_text, re.IGNORECASE)
        })
        self.weak_phrase_hits = [w for w in WEAK_VERBS if w in raw_text.lower()]
        self.action_verb_count = len(ACTION_VERB_RE.findall(raw_text))

        # Detected skills by category
        text_lower = raw_text.lower()
        self.detected_skills: dict = {}
        for category, skills in SKILL_CATEGORIES.items():
            found = [s for s in skills if re.search(rf"(?<!\w){re.escape(s)}(?!\w)", text_lower)]
            if found:
                self.detected_skills[category] = found

        # Education institution signals
        self.elite_institution = bool(EDUCATION_INSTITUTION_RE.search(raw_text))

    def to_signal_block(self) -> str:
        """A compact, factual summary of the document fed to the LLM."""
        detected_skills_lines = []
        for cat, skills in self.detected_skills.items():
            detected_skills_lines.append(f"  {cat}: {', '.join(skills)}")
        detected_skills_str = "\n".join(detected_skills_lines) if detected_skills_lines else "  None detected"

        lines = [
            f"PDF Extraction Strategy Used: {self.extraction_strategy}",
            f"Page count: {self.page_count}",
            f"Total word count: {self.word_count}",
            f"Total character count: {self.char_count}",
            f"Bullet points detected: {self.bullet_count}",
            f"Strong action verbs count: {self.action_verb_count}",
            f"Weak/passive phrases found: {', '.join(self.weak_phrase_hits) if self.weak_phrase_hits else 'none'}",
            f"Email address detected: {'yes' if self.has_email else 'NO — CRITICAL MISSING'}",
            f"Phone number detected: {'yes' if self.has_phone else 'NO — CRITICAL MISSING'}",
            f"LinkedIn URL detected: {'yes (' + ', '.join(self.linkedin_links) + ')' if self.linkedin_links else 'no'}",
            f"GitHub URL detected: {'yes (' + ', '.join(self.github_links) + ')' if self.github_links else 'no'}",
            f"Other portfolio/project links detected ({len(self.other_links)}): {', '.join(self.other_links) if self.other_links else 'none'}",
            f"Quantified metrics found (numbers/%/$/scale): {self.metric_count}",
            f"Section headers recognized ({len(self.sections_found)} total): {', '.join(self.sections_found) if self.sections_found else 'NONE RECOGNIZED — POOR ATS STRUCTURE'}",
            f"Elite institution signal: {'YES' if self.elite_institution else 'no'}",
            f"Detected Skills by Category:\n{detected_skills_str}",
        ]
        return "\n".join(lines)

    def to_structure_description(self) -> str:
        """
        A content-FREE description of this document's structure/formatting style —
        used when a resume is uploaded purely as a LAYOUT reference for the AI
        Resume Builder. Deliberately excludes raw_text so personal details from
        the reference document (someone else's name, employer, dates, etc.)
        never leak into a different candidate's generated resume.
        """
        density = self.word_count / max(self.page_count, 1)
        return "\n".join([
            f"Reference document spans {self.page_count} page(s), ~{self.word_count} words total.",
            f"Section headings appear in this order: {', '.join(self.sections_found) if self.sections_found else 'none clearly recognized'}.",
            f"Bullet-point usage: {'yes, ' + str(self.bullet_count) + ' bullet lines' if self.bullet_count else 'no, prose-style paragraphs'}.",
            f"Layout density: {'concise, generous whitespace' if density < 300 else 'dense, information-heavy'} (~{round(density)} words/page).",
        ])


# ---------------------------------------------------------------------------
# MULTI-STRATEGY EXTRACTION PIPELINE
# ---------------------------------------------------------------------------

def _strategy_a_fulltext(pdf) -> str:
    """Strategy A: Standard pdfplumber full-text + table extraction."""
    parts = []
    for page in pdf.pages:
        # Extract main text without forced layout first
        page_text = page.extract_text() or ""
        if not page_text.strip() or len(page_text.split()) < 20:
            # Fallback to layout=True if normal extract_text yielded little
            page_text = page.extract_text(layout=True) or ""

        # Extract tables if present
        tables = page.extract_tables() or []
        table_parts = []
        for table in tables:
            for row in table:
                row_text = " | ".join(cell or "" for cell in row if cell)
                if row_text.strip():
                    table_parts.append(row_text)

        if table_parts:
            t_str = "\n".join(table_parts)
            if t_str not in page_text:
                parts.append(t_str)

        if page_text.strip():
            parts.append(page_text)
    return "\n".join(parts)


def _strategy_b_words(pdf) -> str:
    """Strategy B: Word-level coordinate grouping — catches graphic/Canva layouts better."""
    parts = []
    for page in pdf.pages:
        words = page.extract_words(
            x_tolerance=3,
            y_tolerance=6,
            keep_blank_chars=False,
            use_text_flow=True,
        )
        if not words:
            continue
        # Group by approximate y-line
        lines: dict = {}
        for w in words:
            y_key = round(w["top"] / 8) * 8  # bucket height = 8 pts
            lines.setdefault(y_key, []).append(w)
        for y_key in sorted(lines.keys()):
            line_words = sorted(lines[y_key], key=lambda w: w["x0"])
            parts.append(" ".join(w["text"] for w in line_words))
    return "\n".join(parts)


def _strategy_c_chars(pdf) -> str:
    """Strategy C: Raw character proximity joining — last resort for stubborn PDFs."""
    parts = []
    for page in pdf.pages:
        chars = page.chars
        if not chars:
            continue
        chars_sorted = sorted(chars, key=lambda c: (round(c["top"] / 5) * 5, c["x0"]))
        current_line = []
        current_y = None
        for ch in chars_sorted:
            y = round(ch["top"] / 5) * 5
            if current_y is None:
                current_y = y
            if abs(y - current_y) > 4 and current_line:
                parts.append("".join(current_line))
                current_line = []
                current_y = y
            current_line.append(ch.get("text", ""))
        if current_line:
            parts.append("".join(current_line))
    return "\n".join(parts)


def _extract_pdf_hyperlinks(pdf) -> list:
    links = []
    for page in pdf.pages:
        if hasattr(page, "hyperlinks") and page.hyperlinks:
            for link in page.hyperlinks:
                uri = link.get("uri")
                if uri and uri not in links:
                    links.append(uri)
        if hasattr(page, "annots") and page.annots:
            for annot in page.annots:
                uri = (annot.get("uri") or (annot.get("A") or {}).get("URI")) if isinstance(annot, dict) else None
                if uri and uri not in links:
                    links.append(uri)
    return links


def extract_text_from_pdf(file_stream) -> ParsedResume:
    """
    Multi-strategy PDF text extraction pipeline.
    Tries strategies A → B → C until enough clean text is recovered.
    file_stream: file-like object with PDF bytes.
    """
    with pdfplumber.open(file_stream) as pdf:
        page_count = len(pdf.pages)
        pdf_hyperlinks = _extract_pdf_hyperlinks(pdf)

        # Strategy A — standard full text
        raw_a = _strategy_a_fulltext(pdf)
        raw_a = CID_ARTIFACT_RE.sub("- ", raw_a).strip()

        # Enough? (>= 30 words means we got a valid extraction)
        if len(raw_a.split()) >= 30:
            return ParsedResume(raw_text=raw_a, page_count=page_count, extraction_strategy="A-Standard", pdf_hyperlinks=pdf_hyperlinks)

        # Strategy B — word-coordinate grouping (Canva/graphic PDFs)
        raw_b = _strategy_b_words(pdf)
        raw_b = CID_ARTIFACT_RE.sub("- ", raw_b).strip()

        if len(raw_b.split()) >= 30:
            return ParsedResume(raw_text=raw_b, page_count=page_count, extraction_strategy="B-WordCoords", pdf_hyperlinks=pdf_hyperlinks)

        # Strategy C — raw character proximity
        raw_c = _strategy_c_chars(pdf)
        raw_c = CID_ARTIFACT_RE.sub("- ", raw_c).strip()

        # Pick single best non-empty extraction rather than concatenating duplicate text
        candidates = [t for t in [raw_a, raw_b, raw_c] if t.strip()]
        best_text = max(candidates, key=lambda t: len(t.split())) if candidates else ""

        if not best_text.strip():
            raise ValueError(
                "No extractable text found in this PDF. It may be a scanned image or fully graphic-based. "
                "This is itself a critical ATS-compatibility flaw — ATS systems cannot read this resume. "
                "The candidate must recreate this resume in a text-based format (Word or simple PDF)."
            )

        return ParsedResume(
            raw_text=best_text,
            page_count=page_count,
            extraction_strategy="C-CharProximity (Graphic/Canva PDF detected)",
            pdf_hyperlinks=pdf_hyperlinks,
        )
