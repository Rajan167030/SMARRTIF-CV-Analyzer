# SMARRTIF CV Analyzer — Project Overview

A one-stop reference for explaining this project in an interview or to a recruiter: what it does, how it's built, why each piece exists, and what makes it different from a typical resume screener.

---

## 1. Elevator Pitch (30 seconds)

**SMARRTIF CV Analyzer is an AI-powered candidate screening platform that evaluates a person's resume, GitHub, LinkedIn, Tableau, and Power BI profiles the way a real recruiter would — then backs every score with a cited rule, not a black-box opinion.** It also live-scrapes matching job openings for candidates and gives recruiters semantic search over saved candidate profiles. No login/signup friction — you type your name once and you're in.

**One-line version:** "It's a multi-platform resume screener that uses retrieval-augmented generation to keep an LLM's scoring grounded in real hiring rubrics instead of hallucinating, plus live job matching and recruiter semantic candidate search."

---

## 2. Project Approach

The whole backend follows one repeating pipeline, applied per platform:

```
Parse → Retrieve (RAG) → Generate (LLM, strict JSON) → Aggregate → Respond
```

- **Parse**: a dedicated parser per platform turns raw input (PDF bytes, a GitHub username, a Tableau handle) into structured signals — word counts, quantified-metric hits, repo stats, DAX complexity, etc.
- **Retrieve**: those signals are used to pull the most relevant rules out of a curated knowledge base (TF-IDF or embedding similarity) — this is the RAG step, and it's the core design decision of the whole app (see §5).
- **Generate**: the retrieved rules + structured signals are fed into an LLM prompt that is forced to return strict JSON (score, verdict, cited flaws/strengths) — never free text.
- **Aggregate**: once one or more platforms are scored, `score_aggregator.py` combines them into a single composite score with weights that automatically renormalize based on which platforms were actually connected.

Because every platform follows the same four-step shape, adding a 6th platform (say, Behance or a LeetCode profile) means writing one parser + one knowledge-base JSON file — the RAG → LLM → aggregate machinery is already generic.

Two other approach-level decisions shaped the whole backend:
- **Everything external is optional, on purpose.** Groq, MongoDB, Pinecone, and Tavily are each independently checked at request time. Missing a key degrades that one feature with a clear `503`, instead of the whole app refusing to start. This made local development and demos painless — you can run the app with just a Groq key and nothing else.
- **Identity is data, not a security boundary.** There's no password/session system (see §6) — a `user_id` is just a plain field passed through requests, the same way you'd pass any other input.

---

## 3. Tech Stack — What / Why / Where / How

| Technology | What it is | Why it was chosen | Where it's used | How it's used |
|---|---|---|---|---|
| **Flask** | Lightweight Python web framework | Minimal boilerplate for an API-only backend, huge plugin ecosystem (CORS, rate limiting), fast to iterate on | `backend/app.py` — all 26 routes | Each route is a thin controller: validate request → call a parser/RAG/LLM/db function → return JSON |
| **Groq (LLM API)** | Hosted inference for open models (`llama-3.3-70b-versatile`, plus a vision model for image-based resume templates) | Fast, low-latency, generous free tier — good fit for a prompt-heavy app making several LLM calls per analysis | Every `/api/analyze*`, `/api/compare/*`, `/api/resume/build*`, `/api/recommendations` route | Prompt = system rubric + RAG-retrieved rules + parsed candidate signals; response is constrained to a strict JSON schema and parsed directly |
| **TF-IDF + Sentence-Transformer embeddings (RAG)** | Retrieval layer that finds the most relevant screening rules for a given candidate's text | Grounds the LLM in real, auditable rules instead of open-ended judgment — prevents hallucinated criteria and makes every flaw citable | `backend/rag_engine.py`, shared across all 5 platform analyzers | Candidate text is vectorized (TF-IDF and/or `all-MiniLM-L6-v2` embeddings) and compared via cosine similarity against `knowledge_base/*.json`; top-K matching rules are injected into the LLM prompt |
| **Pinecone (vector DB)** | Managed vector database | Needed one system that both *stores* and *semantically searches* candidate profiles, instead of keeping a vector index and a document store in sync | `backend/db_service.py` (`save_candidate_profile`, `get_candidate_profile`, `search_similar_candidates`); routes `/api/user/profile`, `/api/search/candidates` | A profile summary is embedded into a vector; the *full* profile JSON is stored directly in that same vector's metadata in one upsert. Recruiter search embeds a job description and does a nearest-neighbor query, reading the profile straight off each match's metadata — no second database lookup |
| **MongoDB Atlas** | Managed document database | Good fit for the two things that are genuinely relational/log-like and don't need semantic search: recruiter job postings (structured CRUD) and analysis history (append-only log) | `backend/db_service.py` job-posting + history functions; routes `/api/recruiter/jobs*`, `/api/jobs`, `/api/user/history` | Plain collection reads/writes filtered by `user_id` / `job_id` |
| **Tavily API** | LLM-oriented live web search API | Job listings go stale fast — this keeps "matched opportunities" always current instead of maintaining a scraped jobs table that rots | `backend/recommendation_engine.py` (`search_open_opportunities`, `get_trending_roles`); route `/api/search/jobs` | Builds a natural-language query from the candidate's detected skills/career stage/target role, calls Tavily's search endpoint, maps results into `{title, url, snippet}` |
| **pdfplumber** | PDF text/layout extraction library | More reliable text-line preservation than raw PDF parsing for resume-shaped documents (columns, bullets, mixed fonts) | `backend/resume_parser.py`, `backend/linkedin_parser.py` (LinkedIn PDF export) | Streams the uploaded file, extracts text, then regex-scans for quantified-metric patterns, contact info, and section headers |
| **Vanilla JS frontend** (no framework, no build step) | Plain HTML5 / CSS3 / ES6 | Three pages with modest client state — a framework would add build tooling for no real benefit at this scale | `frontend/*.html`, `frontend/js/*.js` | Each page owns a global `STATE` object, calls the Flask API directly via `fetch()`, and renders via manually-escaped DOM string templates (`esc()` guards every LLM/user-derived string against XSS) |
| **Docker + Docker Compose** | Containerization | Reproducible deployment: the backend needs a Python runtime, the frontend just needs to be served as static files — Compose wires both together with one command | `backend/Dockerfile`, `frontend/Dockerfile` + `nginx.conf`, `docker-compose.yml` | Backend container serves Flask on `:5000`; frontend container serves static files via nginx on `:80` (mapped to `:8080`) and proxies `/api/*` calls to the backend service |
| **Client-side identity** (no auth library) | A name/email typed once, stored in `localStorage`, sent as a plain `user_id` field | No passwords or payment data exist in this app — a full JWT/session system would add real complexity (resets, token expiry, secret rotation) to protect a boundary that isn't needed yet | `frontend/index.html` identity form; every identity-aware backend route | `enterApp()` writes 4 `localStorage` keys; `dashboard.js`/`recruiter.js` read them and attach `user_id` to the relevant API calls instead of a decoded auth token |

---

## 4. Full API Endpoint Reference

| # | Endpoint | Method | Purpose |
|---|---|---|---|
| 1 | `/` | GET | API root / service identity check |
| 2 | `/api/health` | GET | Health check — reports which optional services (Groq, Mongo, Pinecone) are configured |
| 3 | `/api/analyze` | POST | Resume PDF → AI score, ATS check, flaws/strengths, live job matches |
| 4 | `/api/analyze/github` | POST | GitHub profile → AI score based on live GitHub API data |
| 5 | `/api/analyze/linkedin` | POST | LinkedIn PDF export → AI score |
| 6 | `/api/analyze/tableau` | POST | Tableau Public profile → AI score via Tableau's public API |
| 7 | `/api/analyze/powerbi` | POST | Power BI workspace (self-declared) → AI score |
| 8 | `/api/analyze/composite` | POST | Combine any set of platform verdicts into one weighted composite score |
| 9 | `/api/analyze/final-report` | POST | Synthesize all verdicts + composite score into one unified narrative |
| 10 | `/api/recommendations` | POST | Skill-gap analysis vs. a target job role, with personalized fixes |
| 11 | `/api/keywords/analyze` | POST | Real-time job-description vs. resume keyword match ratio |
| 12 | `/api/user/profile` | POST | Save/update a candidate's extracted profile in Pinecone |
| 13 | `/api/user/profile` | GET | Fetch a candidate's saved profile from Pinecone (`?user_id=`) |
| 14 | `/api/user/history` | GET | Past analysis runs for a candidate, from MongoDB |
| 15 | `/api/search/candidates` | POST | Recruiter semantic search over saved candidate profiles (Pinecone) |
| 16 | `/api/search/jobs` | POST | Live candidate job search powered by Tavily |
| 17 | `/api/recruiter/jobs` | POST | Recruiter creates a job posting |
| 18 | `/api/recruiter/jobs` | GET | Recruiter lists their own postings (`?user_id=`) |
| 19 | `/api/recruiter/jobs/<job_id>` | PUT | Recruiter updates/closes/reopens a posting |
| 20 | `/api/recruiter/jobs/<job_id>` | DELETE | Recruiter deletes a posting |
| 21 | `/api/jobs` | GET | Candidate-facing list of all open recruiter-posted jobs |
| 22 | `/api/compare/github` | POST | Head-to-head AI comparison of two GitHub profiles |
| 23 | `/api/compare/resume` | POST | Head-to-head AI comparison of two resume PDFs |
| 24 | `/api/resume/build` | POST | AI resume builder — generate an HTML resume from a stored template style |
| 25 | `/api/resume/build/custom` | POST | AI resume builder — clone the visual style of a reference resume (PDF/image) |
| 26 | `/api/rag/feedback` | POST | Self-improving RAG flywheel — store verified feedback/benchmark cases for future retrieval |

All routes are prefixed under one Flask app; none require an auth header — identity-aware routes take a plain `user_id` field in the request body or query string instead.

---

## 5. Project Structure

```
backend/
  app.py                   # Flask routes — request orchestration only, no business logic
  resume_parser.py         # PDF → text + structural signals (pdfplumber)
  github_parser.py         # Live GitHub REST API integration
  linkedin_parser.py       # LinkedIn PDF export parsing
  tableau_parser.py        # Tableau Public REST API integration
  powerbi_parser.py        # Power BI workspace signal parsing (self-declared)
  rag_engine.py            # TF-IDF / embeddings retrieval over knowledge_base/
  score_aggregator.py      # Weighted composite scoring across platforms
  recommendation_engine.py # Skill-gap analysis + live job search (Tavily)
  db_service.py            # All MongoDB + Pinecone data-access logic, isolated from app.py
  knowledge_base/          # Curated per-platform screening rules (JSON) — the RAG corpus
  Dockerfile, requirements.txt, .env.example

frontend/
  index.html               # Landing page: hero, features, "how it works", name/role entry
  dashboard.html + js/dashboard.js   # Candidate experience (upload, scores, jobs, resume builder)
  recruiter.html + js/recruiter.js   # Recruiter experience (post jobs, candidate search)
  style.css                          # Shared dark-mode design system (CSS variables, no framework)
  Dockerfile, nginx.conf

docker-compose.yml          # backend (Flask, :5000) + frontend (nginx, :8080), wired together
```

**Why this split matters:** `app.py` never talks to MongoDB or Pinecone directly — it always goes through `db_service.py`. That means the storage backend for any feature could be swapped (e.g. Pinecone → a different vector DB) by editing one file, without touching a single route. Similarly, every parser returns a plain structured object regardless of platform, so `rag_engine.py` and the LLM-calling code in `app.py` don't need to know or care which platform they're scoring.

---

## 6. How This Is Different From Other Apps

- **Most resume checkers only look at the resume.** This one scores five different surfaces — resume, GitHub, LinkedIn, Tableau, Power BI — and combines them into one composite picture. Most tools stop at the PDF.
- **Most "AI resume feedback" tools let an LLM free-associate.** Here the LLM is constrained by retrieval (RAG): it can only cite rules that were actually retrieved from a curated knowledge base, so every flaw and strength is traceable to a real, auditable rule — not a vague opinion.
- **Most job-matching features query a static, slowly-rotting jobs table.** This scrapes live at the moment of the request via Tavily, so listings are never stale.
- **Most platforms with saved profiles + recruiter search put a full login system in front of it.** This one deliberately skips traditional auth — there's no sensitive account data to protect, so the tradeoff was made in favor of zero-friction onboarding (type a name, you're in) instead of paying the complexity cost of passwords/sessions/JWTs.
- **Most recruiter "search" is a keyword filter.** This is semantic vector search over the full extracted profile — it can surface a candidate who's clearly done ETL work even if the word "ETL" never appears verbatim in their resume.
- **Most ATS tools give one opaque "match %" with no explanation.** This gives a transparent, dynamically-reweighted composite score — skipping optional platforms (say, no Tableau) doesn't tank the score, because weights automatically redistribute across whatever the candidate actually connected.

---

## 7. How to Demo It Live

1. `cd backend && python app.py` (needs `GROQ_API_KEY` at minimum; Mongo/Pinecone/Tavily keys unlock the rest)
2. `cd frontend && python -m http.server 8080`
3. Open `http://localhost:8080` → enter a name → land on the candidate dashboard
4. Upload a resume PDF (sample accepted/rejected resumes are in `samples/`) → point out the rule-cited flaws, the composite score dial, and the live job matches
5. Switch to the recruiter view → post a job → run a semantic candidate search

---

*This file is for interview/portfolio prep. `README.md` has setup instructions; `GUIDE.md` has the original submission-oriented scoring rubric writeup (some details there predate the current architecture).*
