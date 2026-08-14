# ✅ Pinecone + MongoDB Integration — Walkthrough

## What Was Built

### New File: `backend/db_service.py`
A clean service layer that separates all DB logic from Flask routes.

| Function | What it does |
|---|---|
| `ensure_pinecone_index(pc)` | Startup check — creates index if missing, warns if wrong dimension |
| `save_analysis_result(db, user_id, platform, result)` | Persist analysis to MongoDB `analysis_history` collection |
| `get_user_history(db, user_id, platform?, limit?)` | Fetch past analyses, newest first |
| `get_user_profile(db, user_id)` | Get stored profile from MongoDB `users` collection |
| `save_user_profile(db, user_id, extracted_profile)` | Upsert full profile doc in MongoDB |
| `upsert_candidate_vector(index, model, user_id, text, metadata?)` | Embed text → upsert 384-dim vector to Pinecone |
| `search_similar_candidates(index, model, db, query_text, top_k)` | Embed JD → Pinecone ANN search → fetch MongoDB profiles |

---

### Modified: `backend/app.py`

#### 🔧 Infrastructure changes
- `get_pinecone_index()` now calls `db_service.ensure_pinecone_index()` on first call — auto-creates/validates 384-dim index
- `TAVILY_API_KEY` is now read from env (it was in `.env` but not used properly)

#### 💾 Auto-save on every resume analysis
Every call to `POST /api/analyze` now auto-saves the result to MongoDB (`analysis_history` collection) with:
- `user_id` — pass `user_id` as a form field alongside the PDF
- `platform: "resume"`
- `timestamp`
- Full result JSON

#### 🆕 New Endpoints

| Method | URL | Purpose |
|---|---|---|
| `POST` | `/api/user/profile` | Save profile to MongoDB + Pinecone vector (improved) |
| `GET` | `/api/user/profile/<user_id>` | Fetch stored profile from MongoDB |
| `GET` | `/api/user/history/<user_id>` | Get all past analysis runs (supports `?platform=resume&limit=10`) |
| `POST` | `/api/search/candidates` | **HR feature:** embed JD → find top-N candidates via Pinecone |
| `POST` | `/api/search/jobs` | **Candidate feature:** Tavily job search from any/all platform data |

---

## How to Test

### 1. Start the server
```bash
cd backend
python app.py
```
You should see:
```
[DB] Pinecone index 'resume-screener' OK (dim=384).
```

### 2. Auto-save test — Upload a resume with user_id
```bash
curl -X POST http://localhost:5000/api/analyze \
  -F "resume=@your_resume.pdf" \
  -F "user_id=john_doe_123"
```
Response will include `"_saved": true`

### 3. Save profile + Pinecone vector
```bash
curl -X POST http://localhost:5000/api/user/profile \
  -H "Content-Type: application/json" \
  -d '{"user_id": "john_doe_123", "extracted_profile": {...}}'
```

### 4. View history
```bash
curl http://localhost:5000/api/user/history/john_doe_123
curl http://localhost:5000/api/user/history/john_doe_123?platform=resume&limit=5
```

### 5. HR Candidate Search (Pinecone)
```bash
curl -X POST http://localhost:5000/api/search/candidates \
  -H "Content-Type: application/json" \
  -d '{"job_description": "Senior Python backend engineer with FastAPI and MongoDB", "top_k": 5}'
```

### 6. Job Search for Candidate (Tavily)
```bash
curl -X POST http://localhost:5000/api/search/jobs \
  -H "Content-Type: application/json" \
  -d '{
    "target_role": "Data Scientist",
    "location": "remote",
    "platforms_data": {
      "resume": { ...resume analysis result... },
      "github": { ...github result... }
    }
  }'
```
> `platforms_data` is flexible — pass only the platforms you analyzed. Not all 5 are required.

---

## MongoDB Collections

| Collection | Purpose |
|---|---|
| `users` | Stored candidate profiles (one doc per user_id, upserted) |
| `analysis_history` | All analysis runs — one doc per call, with timestamp |

## Architecture Diagram

```
Resume PDF → /api/analyze → Groq LLM → Result JSON
                                          ↓ auto-save
                                       MongoDB (analysis_history)
                                       
/api/user/profile → db_service.upsert_candidate_vector()
                         ↓
                   SentenceTransformer (384-dim)
                         ↓
                   Pinecone (resume-screener index)
                   
/api/search/candidates → embed JD → Pinecone ANN → MongoDB profile lookup → return
/api/search/jobs       → build query → Tavily search → return job listings
```
