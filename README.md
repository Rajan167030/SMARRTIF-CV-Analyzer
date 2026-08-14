# SMARRTIF CV Analyzer — Multi-Platform Intake & Evaluation Suite v2.0

A production-grade Retrieval-Augmented Generation (RAG) multi-platform evaluation engine that screens technical candidates across five distinct exhibits: **PDF Resume**, **GitHub Profile**, **LinkedIn Profile Export**, **Tableau Public**, and **Power BI Service**.

![alt text](<Screenshot 2026-07-30 234629-1.png>)

<img width="1580" height="828" alt="Screenshot 2026-07-31 011549" src="https://github.com/user-attachments/assets/c6a37a5d-66f3-48b4-8e3b-00db625b18b6" />
<img width="1359" height="853" alt="Screenshot 2026-07-31 011603" src="https://github.com/user-attachments/assets/2298cf07-0b49-49f0-8465-67580944c9ca" />
<img width="1563" height="815" alt="Screenshot 2026-07-31 011620" src="https://github.com/user-attachments/assets/c2edfb63-d887-47a1-beef-17249aa23a50" />
<img width="1514" height="867" alt="Screenshot 2026-07-31 011727" src="https://github.com/user-attachments/assets/18cd6131-e297-4e02-b306-36c905585906" />

<img width="1472" height="803" alt="Screenshot 2026-07-31 011747" src="https://github.com/user-attachments/assets/c4fe976d-bbb0-4e91-81bb-7909b820d90d" />


- **Frontend:** Responsive 5-Step Intake Wizard with visual progress circles, state persistence across back/forward navigation, and real-time multi-stage animated processing pipeline.
- **Backend:** Python (Flask) + TF-IDF RAG vector retrieval over 100+ domain screening guidelines + Groq LLM orchestration (`llama-3.3-70b-versatile`).
- **Score Aggregation & Skill Gaps:** Dynamic weight normalization across connected exhibits, detailed flaw flagging with rule citations, and a recommendation engine mapping skill gaps to SMARRTIF training pathways.
---
```mermaid
flowchart TD
    A[User submits profile data] --> B1[Resume PDF]
    A --> B2[GitHub username]
    A --> B3[LinkedIn PDF export]
    A --> B4[Tableau Public username]
    A --> B5[Power BI workspace + OAuth]
 
    B1 --> C1[resume_parser.py]
    B2 --> C2[github_parser.py]
    B3 --> C3[linkedin_parser.py]
    B4 --> C4[tableau_parser.py]
    B5 --> C5[powerbi_oauth.py + powerbi_parser.py]
 
    C1 --> D1[Structured signals + raw text]
    C2 --> D2[Structured signals + raw text]
    C3 --> D3[Structured signals + raw text]
    C4 --> D4[Structured signals + raw text]
    C5 --> D5[Structured signals + raw text]
 
    D1 --> E1[resume_rag.retrieve]
    D2 --> E2[github_rag.retrieve]
    D3 --> E3[linkedin_rag.retrieve]
    D4 --> E4[tableau_rag.retrieve]
    D5 --> E5[powerbi_rag.retrieve]
 
    E1 --> F1[Groq LLM call - resume]
    E2 --> F2[Groq LLM call - github]
    E3 --> F3[Groq LLM call - linkedin]
    E4 --> F4[Groq LLM call - tableau]
    E5 --> F5[Groq LLM call - powerbi]
 
    F1 --> G[Score Aggregator]
    F2 --> G
    F3 --> G
    F4 --> G
    F5 --> G
 
    G --> H[Composite score + platform breakdowns]
    H --> I[Final synthesis - Groq LLM call]
    I --> J[Unified feedback delivered to user]
 
    F1 -.-> K[Recommendation Engine]
    F2 -.-> K
    F3 -.-> K
    K --> L[Skill gap analysis + SMARRTIF service suggestions]
    L --> J
```

---

## 📖 Comprehensive Documentation Guide
For deep-dive technical architecture, AI/NLP methodology, API integration blueprints, ethical AI practices, and submission checklist, please consult **[GUIDE.md](GUIDE.md)**.

---

## Key Features

1. **Sequential 5-Step Intake Wizard**:
   - **Step 1 (Resume)**: REQUIRED — PDF dropzone, ATS formatting parser, quantified impact extraction.
   - **Step 2 (GitHub)**: REQUIRED — OAuth connect button + username input fallback + live avatar preview.
   - **Step 3 (LinkedIn)**: OPTIONAL — PDF profile export upload + step-by-step export instruction helper.
   - **Step 4 (Tableau Public)**: OPTIONAL — Username/URL input + live public viz API fetch.
   - **Step 5 (Power BI)**: OPTIONAL — OAuth connect button + workspace & DAX complexity form.

2. **Visual Progress Bar Indicator**:
   - Top progress bar with filled accent circles for active/completed steps, solid borders for upcoming required steps, and dashed borders for upcoming optional steps.

3. **Animated Processing Pipeline**:
   - Multi-stage sequential loading list rendering active spinners and checkmarks synchronized with actual backend API fetch calls.

4. **Multi-Exhibit Composite Scoring**:
   - Transparent sub-score breakdown bars and composite audit score dial (0–100) with dynamic weight redistribution for omitted optional steps.

5. **AI Recommendation Engine**:
   - Compares candidate data against target job descriptions, isolates missing skill keywords, and generates evidence-based fix steps.

---

## Setup

### 1. Get a free Groq API key

Groq gives fast, free-tier access to open models like Llama 3.3. Sign up at **https://console.groq.com/keys** and generate a key — no credit card required for the free tier.

### 2. Backend

```bash
cd backend
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env
# open .env and paste your key:
# GROQ_API_KEY=gsk_xxxxxxxxxxxxxxxxxxxx

python app.py
```

The server starts at `http://localhost:5000`. Confirm it's alive:

```bash
curl http://localhost:5000/api/health
```

### 3. Frontend

The frontend is plain static HTML/CSS/JS — no build step needed. Just open it:

```bash
cd frontend
python -m http.server 8080
# then visit http://localhost:8080
```

(Opening `index.html` directly by double-clicking also works in most browsers, but serving it avoids occasional local file/CORS quirks.)

If you deploy the backend somewhere other than `localhost:5000`, update the `API_BASE` constant at the top of `frontend/script.js`.

### 4. Try it

Upload one of the two sample PDFs in `samples/` to see the full flow, or upload your own resume.

---

## Sample PDFs included

| File | What it demonstrates |
| --- | --- |
| `sample_resume_REJECTED_John_Carter.pdf` | A fictional, deliberately weak resume: no quantified achievements, passive language ("responsible for"), no LinkedIn/portfolio link, vague dates, generic buzzwords, inconsistent formatting. Expect a low score. |
| `sample_resume_ACCEPTED_Sarah_Nguyen.pdf` | A fictional, deliberately strong resume: quantified impact in nearly every bullet, clean ATS-safe formatting, consistent structure, tailored skills section, links to GitHub/LinkedIn. Expect a high score. |

Both names and details are entirely fictional, created for demo purposes only.

**Note:** the exact score and wording you see are generated live by the LLM at request time — they are not hardcoded, and will vary slightly between runs, just like a real human reviewer's notes would.

---

## Customization

- **Swap the model:** change `GROQ_MODEL` in `.env` to any chat model available on your Groq account (see https://console.groq.com/docs/models for the current free-tier list).
- **Expand the knowledge base:** add more entries to `backend/knowledge_base.json`. Keep the `category` field consistent with one of the 7 existing categories (or add a new one and register it in `CATEGORIES` inside `rag_engine.py`).
- **Tune retrieval depth:** change `TOP_K_PER_CATEGORY` in `rag_engine.py` to retrieve more or fewer guideline chunks per category.
- **Target a specific job description:** you can extend `app.py` to accept an optional job description field and pass it into the prompt so the LLM tailors keyword-matching feedback to that specific posting.

---

## Honest limitations

- This tool gives a strong, structured, evidence-based second opinion — it is not a guarantee of what a specific company's ATS or recruiter will decide. Real hiring decisions also depend on the job description, the company, and factors outside a resume's text.
- PDF text extraction can fail on resumes that are scanned images rather than real text; the tool will tell you this directly (and this is itself a real ATS-compatibility flaw worth fixing).
- Free-tier LLM APIs can rate-limit under heavy use; if a request fails, the app surfaces the real error rather than a fake result.

---

## License

Built for demonstration/educational purposes. Use and modify freely.

<video controls src="Video Project 5-1.mp4" title="Video"></video>

[def]: <Screenshot 2026-07-30 234629.png>

<video controls src="cv anlaizer.mp4" title="vifro\\\"></video>
