# SMARRTIF CV Analyzer — Technical & Submission Guide

Welcome to the comprehensive technical documentation and evaluation guide for the **SMARRTIF CV Analyzer v2.0**. This document details the architectural design, AI/NLP methodology, scoring algorithms, API integrations, ethical AI safeguards, and submission package details aligned with SMARRTIF AI's candidate evaluation specifications.

---

## Table of Contents
1. [Executive Summary](#1-executive-summary)
2. [System Architecture & Workflow](#2-system-architecture--workflow)
3. [Profile Scoring Logic (Transparent & Industry-Aligned)](#3-profile-scoring-logic-transparent--industry-aligned)
4. [AI/ML & NLP Implementation Approach](#4-aiml--nlp-implementation-approach)
5. [Recommendation Engine & Skill Gap Analysis](#5-recommendation-engine--skill-gap-analysis)
6. [API Integration Plan](#6-api-integration-plan)
7. [Ethical & Unbiased AI Practices](#7-ethical--unbiased-ai-practices)
8. [Submission Package Checklist & Form Details](#8-submission-package-checklist--form-details)

---

## 1. Executive Summary

The **SMARRTIF CV Analyzer** is an end-to-end, multi-platform candidate evaluation suite engineered to assess technical portfolios across five distinct exhibits:
1. **PDF Resume** (ATS compatibility, bullet formatting, quantified metrics)
2. **GitHub Profile** (Code audit, repository count, commit frequency, README quality)
3. **LinkedIn Export** (Headline clarity, summary depth, career progression)
4. **Tableau Public** (Visualization portfolio, published workbook metadata)
5. **Power BI Service** (Workspace metrics, DAX complexity level, KPI tracking)

Built on a **Retrieval-Augmented Generation (RAG)** architecture using Python, Flask, TF-IDF domain knowledge retrieval, and Groq-hosted LLMs, the platform converts raw multi-platform signals into a transparent composite audit score (0–100), detailed flaw breakdowns with rule citations, and evidence-based skill recommendations.

---

## 2. System Architecture & Workflow

### End-to-End Workflow Diagram

```
[Candidate Intake Flow: 5-Step Wizard]
Step 1: PDF Resume (Required) ──► Step 2: GitHub (Required) ──► Step 3: LinkedIn (Optional) ──► Step 4: Tableau (Optional) ──► Step 5: Power BI (Optional)
                                                                                                                           │
                                                                                                                   [Evaluate Clicked]
                                                                                                                           │
                                                                                                                           ▼
                                                                                                        [Multi-Stage Animated Pipeline]
                                                                                                         ├─ Stage 1: Parse PDF
                                                                                                         ├─ Stage 2: Fetch GitHub API
                                                                                                         ├─ Stage 3: Audit LinkedIn
                                                                                                         ├─ Stage 4: Query Tableau API
                                                                                                         ├─ Stage 5: Evaluate Power BI
                                                                                                         ├─ Stage 6: Retrieve RAG Rules
                                                                                                         ├─ Stage 7: Aggregate Composite
                                                                                                         └─ Stage 8: Recommendation Engine
                                                                                                                           │
                                                                                                                           ▼
                                                                                                        [Interactive Results Dashboard]
```

### Modular System Architecture

1. **Frontend Layer (`frontend/`)**:
   - Built with HTML5, Vanilla CSS, and JavaScript ES6.
   - **Intake Flow Wizard**: 5-step wizard with visual progress circles (filled = completed/active, solid outline = upcoming required, dashed outline = upcoming optional).
   - **State Persistence**: User inputs and attached exhibits persist across back/forward step navigation.
   - **Multi-Stage Animated Processing**: Real-time staggered pipeline reflecting true backend API calls.
   - **Composite & Drill-Down Views**: Interactive score dial, platform contribution progress bars, strengths, flaws, and recommendations tabs.

2. **Backend API Layer (`backend/app.py`)**:
   - Lightweight Python Flask application routing requests across modular parser services.
   - Dedicated evaluation endpoints: `/api/analyze`, `/api/analyze/github`, `/api/analyze/linkedin`, `/api/analyze/tableau`, `/api/analyze/powerbi`, `/api/analyze/composite`, `/api/recommendations`.

3. **Parser & Signal Engine**:
   - `resume_parser.py`: PDF text extraction (`pypdf`), structural metrics (word count, bullet count, quantified metric regex count, contact info detection).
   - `github_parser.py`: Live GitHub REST API user/repo fetching, commit analysis, README completeness scoring.
   - `linkedin_parser.py`: PDF export header & experience extraction.
   - `tableau_parser.py`: Tableau Public REST API workbook and viz query parsing.
   - `powerbi_parser.py`: DAX complexity level weighting, KPI validation, data model assessment.

4. **RAG Engine (`backend/rag_engine.py`)**:
   - Hand-curated knowledge base JSON files (`knowledge_base.json`, `github_rules.json`, `linkedin_rules.json`, `tableau_rules.json`, `powerbi_rules.json`).
   - TF-IDF vector retrieval (`scikit-learn`) selecting top domain rules per platform.

5. **Score Aggregator (`backend/score_aggregator.py`)**:
   - Dynamically weights connected platform scores into a transparent composite audit score.

---

## 3. Profile Scoring Logic (Transparent & Industry-Aligned)

The composite audit score is calculated using dynamic weighting based on connected platform exhibits:

$$\text{Composite Score} = \frac{\sum_{i \in \text{Connected}} W_i \cdot S_i}{\sum_{i \in \text{Connected}} W_i}$$

### Platform Weights & Rubric Breakdown

| Platform Exhibit | Default Weight ($W_i$) | Core Metric Rubric |
| --- | --- | --- |
| **PDF Resume** | 0.35 (35%) | ATS formatting compliance, quantified impact metrics, bullet length, contact info presence, section hierarchy. |
| **GitHub Portfolio** | 0.30 (30%) | Public repo count, original vs. forked ratio, commit activity frequency, README documentation quality. |
| **LinkedIn Profile** | 0.15 (15%) | Headline keywords, summary section depth, career trajectory clarity, endorsement signals. |
| **Tableau Public** | 0.10 (10%) | Published workbook count, dashboard complexity, interactivity features, visualization best practices. |
| **Power BI Workspace**| 0.10 (10%) | Self-declared workspace scale, DAX complexity tier (Basic to Expert), KPI diversity, data source integration. |

### Dynamic Weight Normalization
If optional platforms (LinkedIn, Tableau, Power BI) are skipped, their weights are automatically redistributed proportionally among the connected platforms, ensuring the score remains normalized out of 100 without penalizing the candidate for omitting optional channels.

---

## 4. AI/ML & NLP Implementation Approach

### 1. Document & Text Signal Extraction
- **PDF Text Parsing**: Extracted via `pypdf.PdfReader` with clean line preservation.
- **Heuristic Pattern Scoring**: Regex rules scan for:
  - Quantified metric patterns: `\b\d+([.,]\d+)?\s*(%|percent|k|M|B|dollars|\$|x|x-fold)\b`
  - Contact information: Email, phone number, LinkedIn URL, GitHub handle.
  - Section headers: Work Experience, Education, Technical Skills, Projects.

### 2. Domain Rule Corpus & Retrieval-Augmented Generation (RAG)
- **Knowledge Base Corpus**: Contains 100+ recruiter and industry guidelines.
- **TF-IDF Retrieval (`TfidfVectorizer`)**:
  - Converts candidate text and rule descriptions into sparse vector representations.
  - Measures cosine similarity between candidate content and domain guidelines.
  - Retrieves the top $K$ most relevant screening rules per category to pass as context into the LLM prompt.

### 3. LLM Prompt Orchestration & JSON Enforcement
- **Model**: Groq-hosted `llama-3.3-70b-versatile` (or specified LLM).
- **Structured JSON Schema**: The LLM prompt strictly enforces valid JSON output containing overall score, ATS score, top 3 priority fixes, strengths (with rule citations), and flaws (with severity levels: `CRITICAL`, `MAJOR`, `MINOR`).

---

## 5. Recommendation Engine & Skill Gap Analysis

The recommendation engine (`backend/recommendation_engine.py`) bridges identified profile weaknesses with actionable career pathways:

1. **Target Role Keyword Matching**:
   - Compares candidate resume/portfolio text against target job description requirements using TF-IDF term frequencies.
2. **Skill Gap Identification**:
   - Isolates missing technical skills, frameworks, or domain methodologies required for the role.
3. **Actionable Recommendations**:
   - Generates personalized fix steps for each identified gap.
   - Maps identified skill gaps to suggested **SMARRTIF Training Tracks** (e.g., *SMARRTIF Advanced DAX & Power BI Mastery*, *SMARRTIF Full-Stack Engineering Bootcamp*).

---

## 6. API Integration Plan

```
+------------------+         +----------------------------+
|  Platform Source |         |     Integration Strategy   |
+------------------+         +----------------------------+
|  GitHub          | ──►     |  Live REST API Endpoint    |
|                  |         |  `https://api.github.com`  |
+------------------+         +----------------------------+
|  Tableau Public  | ──►     |  Live Public REST API      |
|                  |         |  `public.tableau.com/apis`  |
+------------------+         +----------------------------+
|  LinkedIn        | ──►     |  PDF Export Parser /       |
|                  |         |  OAuth 2.0 API Sandbox     |
+------------------+         +----------------------------+
|  Power BI        | ──►     |  OAuth 2.0 Azure AD Token  |
|                  |         |  + Structured Form Payload |
+------------------+         +----------------------------+
```

- **GitHub Integration**: Direct query to `api.github.com/users/{username}` and `/users/{username}/repos` fetching repo counts, star counts, fork status, and README content.
- **Tableau Integration**: Queries `public.tableau.com/public/apis/workbooks?username={username}` to retrieve published vizzes and workbook metadata.
- **LinkedIn & Power BI Integration**: Supports PDF export parsing, structured declaration, and prepared OAuth 2.0 token connection buttons for production enterprise deployment.

---

## 7. Ethical & Unbiased AI Practices

The SMARRTIF CV Analyzer is engineered with strict fairness and anti-bias principles:

1. **Demographic Blindness**:
   - Personal demographic attributes (name, gender, age, ethnicity, photo, physical address) are explicitly stripped or ignored during scoring.
   - Evaluation is grounded solely in objective technical exhibits (e.g., code quality, quantified metrics, DAX level, ATS formatting).
2. **Rule-Based Grounding (RAG)**:
   - Prevents LLM hallucination and subjective preference by restricting evaluation criteria to retrieved, auditable domain guidelines.
3. **Traceability & Transparency**:
   - Every flagged issue or strength is tied to an explicit rule citation (`📜 Rule Citation`) for complete auditability by recruiters and candidates.
4. **Equal Opportunity Weighting**:
   - Candidate scores adapt dynamically based on available evidence, preventing unfair penalties for missing optional social profiles.

---

## 8. Submission Package Checklist & Form Details

### Deliverables Checklist
- [x] **Source Code**: Complete repository (`backend/`, `frontend/`, `samples/`).
- [x] **Documentation**: `README.md` and `GUIDE.md`.
- [x] **Sample PDF Exhibits**: `sample_resume_ACCEPTED_Sarah_Nguyen.pdf` & `sample_resume_REJECTED_John_Carter.pdf`.
- [x] **Video Explanation / Demo Recording**: Screen recording demonstrating the 5-step wizard, progress indicator, animated processing pipeline, and results dashboard.

### Google Drive & Submission Instructions
1. Compress or upload the entire project workspace into a single Google Drive folder.
2. Set folder sharing permissions to **"Anyone with the link can view"**.
3. Copy the Google Drive link and paste it into the official SMARRTIF AI submission Google Form:
   - **Google Form URL**: [https://forms.gle/84GLarLhHxZiVddS8](https://forms.gle/84GLarLhHxZiVddS8)

---
*Developed for SMARRTIF AI Candidate Evaluation Suite — v2.0*
