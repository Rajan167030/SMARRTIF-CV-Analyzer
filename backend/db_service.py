"""
db_service.py
--------------
Service layer for all MongoDB Atlas and Pinecone vector DB operations.

Responsibilities:
  - save_analysis_result()       -> store each platform analysis in MongoDB
  - get_user_history()           -> retrieve past analyses for a user
  - save_candidate_profile()     -> embed + store a candidate's full profile in Pinecone
  - get_candidate_profile()      -> fetch a candidate's profile back out of Pinecone
  - search_similar_candidates()  -> semantic JD search entirely within Pinecone
  - ensure_pinecone_index()      -> startup check: verify/create index with correct dims

Candidate profile data lives in Pinecone only (embedding + full profile JSON in
the vector's metadata) so recruiter semantic search keeps working without a
MongoDB dependency. MongoDB is still used for analysis history and recruiter
job postings, which are unrelated to candidate identity/profile storage.
"""

import os
import json
import uuid
import datetime
from typing import Optional, List, Dict, Any

PINECONE_INDEX_NAME = os.environ.get("PINECONE_INDEX_NAME", "resume-screener")
EMBEDDING_DIM = 384          # all-MiniLM-L6-v2 output dimension
EMBEDDING_METRIC = "cosine"


# ── Pinecone Startup Check ──────────────────────────────────────────────────

def ensure_pinecone_index(pc) -> None:
    """
    Called once at startup.
    Creates the index if it doesn't exist; warns if the existing index has wrong dims.
    """
    existing = [idx.name for idx in pc.list_indexes()]
    if PINECONE_INDEX_NAME not in existing:
        print(f"[DB] Pinecone index '{PINECONE_INDEX_NAME}' not found — creating (dim={EMBEDDING_DIM}, metric={EMBEDDING_METRIC})...")
        pc.create_index(
            name=PINECONE_INDEX_NAME,
            dimension=EMBEDDING_DIM,
            metric=EMBEDDING_METRIC,
            spec={"serverless": {"cloud": "aws", "region": "us-east-1"}},
        )
        print(f"[DB] Pinecone index '{PINECONE_INDEX_NAME}' created successfully.")
    else:
        # Verify dimension of existing index
        try:
            desc = pc.describe_index(PINECONE_INDEX_NAME)
            actual_dim = desc.dimension
            if actual_dim != EMBEDDING_DIM:
                print(
                    f"[DB] WARNING: Pinecone index '{PINECONE_INDEX_NAME}' has dimension={actual_dim}, "
                    f"but embedding model produces {EMBEDDING_DIM}. Upserts WILL fail. "
                    f"Please delete and recreate the index with dimension={EMBEDDING_DIM}."
                )
            else:
                print(f"[DB] Pinecone index '{PINECONE_INDEX_NAME}' OK (dim={actual_dim}).")
        except Exception as e:
            print(f"[DB] Could not verify Pinecone index dimensions: {e}")


# ── Job Posting Operations (Recruiter Panel) ────────────────────────────────

def create_job_posting(db, recruiter_user_id: str, recruiter_name: str, job: Dict[str, Any]) -> str:
    """Creates a new job posting owned by the given recruiter. Returns job_id."""
    collection = db["job_postings"]
    job_id = str(uuid.uuid4())
    now = datetime.datetime.utcnow()
    collection.insert_one({
        "job_id": job_id,
        "recruiter_user_id": recruiter_user_id,
        "recruiter_name": recruiter_name,
        "title": job.get("title", "").strip(),
        "company": job.get("company", "").strip(),
        "location": job.get("location", "").strip(),
        "employment_type": job.get("employment_type", "Full-time").strip(),
        "description": job.get("description", "").strip(),
        "skills_required": job.get("skills_required", []),
        "salary_range": job.get("salary_range", "").strip(),
        "apply_url": job.get("apply_url", "").strip(),
        "status": "open",
        "created_at": now,
        "updated_at": now,
    })
    return job_id


def list_recruiter_jobs(db, recruiter_user_id: str) -> List[Dict]:
    """All postings (open + closed) owned by one recruiter, most recent first."""
    collection = db["job_postings"]
    cursor = collection.find({"recruiter_user_id": recruiter_user_id}, {"_id": 0}).sort("created_at", -1)
    return _serialize_job_docs(list(cursor))


def list_open_jobs(db, limit: int = 100) -> List[Dict]:
    """All open postings across all recruiters, most recent first (candidate-facing)."""
    collection = db["job_postings"]
    cursor = collection.find({"status": "open"}, {"_id": 0}).sort("created_at", -1).limit(limit)
    return _serialize_job_docs(list(cursor))


def get_job_posting(db, job_id: str) -> Optional[Dict]:
    doc = db["job_postings"].find_one({"job_id": job_id}, {"_id": 0})
    return _serialize_job_doc(doc) if doc else None


def update_job_posting(db, job_id: str, recruiter_user_id: str, updates: Dict[str, Any]) -> bool:
    """Updates a posting IFF it's owned by recruiter_user_id. Returns True if a document was modified."""
    allowed_fields = {
        "title", "company", "location", "employment_type", "description",
        "skills_required", "salary_range", "apply_url", "status",
    }
    patch = {k: v for k, v in updates.items() if k in allowed_fields}
    if not patch:
        return False
    patch["updated_at"] = datetime.datetime.utcnow()
    result = db["job_postings"].update_one(
        {"job_id": job_id, "recruiter_user_id": recruiter_user_id},
        {"$set": patch},
    )
    return result.matched_count > 0


def delete_job_posting(db, job_id: str, recruiter_user_id: str) -> bool:
    """Deletes a posting IFF it's owned by recruiter_user_id. Returns True if deleted."""
    result = db["job_postings"].delete_one({"job_id": job_id, "recruiter_user_id": recruiter_user_id})
    return result.deleted_count > 0


def _serialize_job_doc(doc: Dict) -> Dict:
    if isinstance(doc.get("created_at"), datetime.datetime):
        doc["created_at"] = doc["created_at"].isoformat() + "Z"
    if isinstance(doc.get("updated_at"), datetime.datetime):
        doc["updated_at"] = doc["updated_at"].isoformat() + "Z"
    return doc


def _serialize_job_docs(docs: List[Dict]) -> List[Dict]:
    return [_serialize_job_doc(d) for d in docs]


# ── MongoDB Operations ──────────────────────────────────────────────────────

def save_analysis_result(db, user_id: str, platform: str, result: Dict[str, Any]) -> str:
    """
    Persist a single platform analysis result into MongoDB.
    Returns the inserted document _id as a string.
    """
    collection = db["analysis_history"]
    doc = {
        "user_id": user_id,
        "platform": platform,
        "result": result,
        "timestamp": datetime.datetime.utcnow(),
    }
    inserted = collection.insert_one(doc)
    return str(inserted.inserted_id)


def get_user_history(db, user_id: str, platform: Optional[str] = None, limit: int = 20) -> List[Dict]:
    """
    Retrieve past analysis records for a user (optionally filtered by platform).
    Most recent first.
    """
    collection = db["analysis_history"]
    query: Dict[str, Any] = {"user_id": user_id}
    if platform:
        query["platform"] = platform

    cursor = (
        collection.find(query, {"_id": 0})
        .sort("timestamp", -1)
        .limit(limit)
    )
    records = list(cursor)
    # Serialize datetime to ISO string
    for rec in records:
        if isinstance(rec.get("timestamp"), datetime.datetime):
            rec["timestamp"] = rec["timestamp"].isoformat() + "Z"
    return records


# ── Pinecone Operations (candidate profile storage + semantic search) ──────

def upsert_vector(index, embedding_model, vector_id: str, text: str, metadata: Optional[Dict] = None) -> None:
    """Generic embed-and-upsert, e.g. for RAG benchmark cases (max 40KB metadata)."""
    vector = embedding_model.encode(text).tolist()
    index.upsert(vectors=[{"id": vector_id, "values": vector, "metadata": metadata or {}}])


def save_candidate_profile(index, embedding_model, user_id: str, text: str, extracted_profile: Dict) -> None:
    """
    Embed `text` and upsert the vector into Pinecone, storing the full
    extracted profile as JSON in the vector's metadata (max 40KB) so it can
    be read back without a separate database.
    """
    upsert_vector(index, embedding_model, user_id, text, metadata={
        "user_id": user_id,
        "name": extracted_profile.get("candidate_name", ""),
        "profile_json": json.dumps(extracted_profile),
    })


def get_candidate_profile(index, user_id: str) -> Optional[Dict]:
    """Fetch a candidate's profile back out of Pinecone's stored metadata."""
    result = index.fetch(ids=[user_id])
    vectors = result.get("vectors") if isinstance(result, dict) else result.vectors
    record = (vectors or {}).get(user_id)
    if not record:
        return None
    metadata = record.get("metadata") if isinstance(record, dict) else record.metadata
    profile_json = (metadata or {}).get("profile_json")
    return json.loads(profile_json) if profile_json else None


def search_similar_candidates(
    index,
    embedding_model,
    query_text: str,
    top_k: int = 5,
) -> List[Dict]:
    """
    Semantic search: embed query_text, search Pinecone, and read each match's
    profile straight out of its metadata. Returns list of {user_id, similarity_score, profile}.
    """
    query_vector = embedding_model.encode(query_text).tolist()
    response = index.query(vector=query_vector, top_k=top_k, include_metadata=True)
    matches = response.get("matches", [])

    results = []
    for match in matches:
        metadata = match.get("metadata") or {}
        profile_json = metadata.get("profile_json")
        results.append({
            "user_id": match["id"],
            "similarity_score": round(match["score"], 4),
            "profile": json.loads(profile_json) if profile_json else None,
        })

    return results
