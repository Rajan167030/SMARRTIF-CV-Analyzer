"""
rag_engine.py
--------------
Generic RAG Engine for multi-platform rules evaluation (Resume, GitHub, Tableau, Power BI).

Reads rules from any knowledge base JSON file matching either:
  1) List schema: [ {"id": "...", "category": "...", "text": "...", ...}, ... ]
  2) Object schema: { "rubric_version": "1.0.0", "rules": [ ... ] }

Uses TF-IDF vectorizer + cosine similarity by default. Embeddings engine can be toggled
via `use_embeddings=True` after eval verification.
"""

import json
import os
import numpy as np
from typing import List, Dict, Any, Optional
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

_DEFAULT_RESUME_KB = os.path.join(os.path.dirname(__file__), "knowledge_base", "resume_rules.json")
_LEGACY_RESUME_KB = os.path.join(os.path.dirname(__file__), "knowledge_base.json")

# Every RAGEngine instance uses the same embedding model (all-MiniLM-L6-v2).
# This app creates 5 of them (one per platform) — without a shared cache each
# one loads its own copy, multiplying both startup time and resident memory
# by 5x for no benefit. logging.getLogger noise suppression also happens once here.
_EMBEDDING_MODEL_CACHE: Dict[str, Any] = {}


def _get_shared_embedding_model(model_name: str = "all-MiniLM-L6-v2"):
    if model_name not in _EMBEDDING_MODEL_CACHE:
        import importlib
        import logging
        logging.getLogger("huggingface_hub").setLevel(logging.ERROR)

        st_module = importlib.import_module("sentence_transformers")
        SentenceTransformer = st_module.SentenceTransformer

        hf_token = os.environ.get("HF_TOKEN") or os.environ.get("HUGGINGFACEHUB_API_TOKEN")
        if hf_token:
            os.environ["HF_TOKEN"] = hf_token
            os.environ["HUGGINGFACE_HUB_TOKEN"] = hf_token

        _EMBEDDING_MODEL_CACHE[model_name] = SentenceTransformer(model_name)
    return _EMBEDDING_MODEL_CACHE[model_name]


class RAGEngine:
    def __init__(
        self,
        knowledge_base_path: str = _DEFAULT_RESUME_KB,
        category_list: Optional[List[str]] = None,
        use_embeddings: bool = False,
    ):
        path_to_use = knowledge_base_path
        if not os.path.exists(path_to_use) and os.path.exists(_LEGACY_RESUME_KB):
            path_to_use = _LEGACY_RESUME_KB

        with open(path_to_use, "r", encoding="utf-8") as f:
            data = json.load(f)

        if isinstance(data, dict):
            self.rubric_version = data.get("rubric_version", "1.0.0")
            self.chunks = data.get("rules", [])
        else:
            self.rubric_version = "1.0.0"
            self.chunks = data

        self.texts = [c.get("text", c.get("rule", "")) for c in self.chunks]
        self.use_embeddings = use_embeddings

        if category_list:
            self.categories = category_list
        else:
            # Extract unique categories dynamically preserving order of first appearance
            seen = set()
            self.categories = []
            for c in self.chunks:
                cat = c.get("category", "GENERAL")
                if cat not in seen:
                    seen.add(cat)
                    self.categories.append(cat)

        self.category_indices = {cat: [] for cat in self.categories}
        for i, c in enumerate(self.chunks):
            cat = c.get("category", "GENERAL")
            if cat in self.category_indices:
                self.category_indices[cat].append(i)

        if self.use_embeddings:
            # Check for cached .npy embeddings next to KB file
            npy_path = path_to_use.rsplit(".", 1)[0] + "_embeddings.npy"
            try:
                self.embedding_model = _get_shared_embedding_model("all-MiniLM-L6-v2")

                if os.path.exists(npy_path):
                    self.matrix = np.load(npy_path)
                else:
                    self.matrix = self.embedding_model.encode(self.texts, show_progress_bar=False)
                    np.save(npy_path, self.matrix)
            except Exception as err:
                print(f"[RAGEngine Warning] Could not initialize SentenceTransformer embeddings ({err}). Falling back to TF-IDF.")
                self.use_embeddings = False
                self.embedding_model = None

        if not self.use_embeddings:
            self.embedding_model = None
            self.vectorizer = TfidfVectorizer(stop_words="english", ngram_range=(1, 2))
            if self.texts:
                self.matrix = self.vectorizer.fit_transform(self.texts)
            else:
                self.matrix = None

    def retrieve(self, query_text: str, top_k_per_category: int = 3) -> Dict[str, List[Dict[str, Any]]]:
        """
        Returns a dict: {category: [ {id, category, text, severity, score}, ... ]}
        computed separately within each category.
        """
        if not query_text or self.matrix is None:
            return {cat: [] for cat in self.categories}

        if self.use_embeddings and self.embedding_model:
            query_vec = self.embedding_model.encode([query_text], show_progress_bar=False)
        else:
            query_vec = self.vectorizer.transform([query_text])

        results = {}

        for cat in self.categories:
            idxs = self.category_indices.get(cat, [])
            if not idxs:
                results[cat] = []
                continue

            sub_matrix = self.matrix[idxs]
            sims = cosine_similarity(query_vec, sub_matrix)[0]

            ranked = sorted(zip(idxs, sims), key=lambda x: x[1], reverse=True)
            top = ranked[:top_k_per_category]

            results[cat] = [
                {
                    "id": self.chunks[i].get("id", f"rule_{i}"),
                    "category": self.chunks[i].get("category", cat),
                    "text": self.chunks[i].get("text", self.chunks[i].get("rule", "")),
                    "severity": self.chunks[i].get("severity", "Minor"),
                    "score": round(float(score), 4),
                }
                for i, score in top
            ]

        return results

    def as_prompt_context(self, query_text: str, top_k_per_category: int = 3) -> str:
        """Flatten retrieved chunks into a single grounding block for LLM prompts."""
        retrieved = self.retrieve(query_text, top_k_per_category=top_k_per_category)
        lines = []
        for cat, chunks in retrieved.items():
            if not chunks:
                continue
            lines.append(f"\n[{cat.upper().replace('_', ' ')}]")
            for c in chunks:
                lines.append(f"- ({c['id']}, severity={c['severity']}, relevance={c['score']}) {c['text']}")
        return "\n".join(lines)


# Backwards compatibility class alias for ResumeRAG
class ResumeRAG(RAGEngine):
    def __init__(self, kb_path: str = _DEFAULT_RESUME_KB, use_embeddings: bool = False):
        super().__init__(knowledge_base_path=kb_path, use_embeddings=use_embeddings)


if __name__ == "__main__":
    rag = RAGEngine()
    print(f"Loaded {len(rag.chunks)} rules (Rubric Version: {rag.rubric_version}) across categories: {rag.categories}")
    sample = "Managed engineering team, responsible for python backend and deployment."
    print(rag.as_prompt_context(sample))
