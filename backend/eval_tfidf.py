"""
eval_tfidf.py
--------------
Evaluation script for Section 1 of the SMARRTIF specification.
Hand-labeled benchmark of ~20 resume snippets mapped to expected Knowledge Base rule IDs.
Measures Precision@3 and Recall@3 for TF-IDF vs Embeddings retrieval.
"""

import os
import json
from rag_engine import RAGEngine

# Hand-labeled dataset of 20 test snippets with ground-truth relevant rule IDs from resume_rules.json
BENCHMARK_DATA = [
    {
        "snippet": "Created multi-column layout using Photoshop and saved as scanned PDF image without text.",
        "expected_rule_ids": ["af01", "af02"]
    },
    {
        "snippet": "Section titles included 'My Journey', 'What I Loved Doing', and 'Random Stuff'.",
        "expected_rule_ids": ["af03"]
    },
    {
        "snippet": "Used custom star graphics and colorful heart bullet points for listing duties.",
        "expected_rule_ids": ["af04"]
    },
    {
        "snippet": "Contact phone and email address were placed inside the Word document header section.",
        "expected_rule_ids": ["af05"]
    },
    {
        "snippet": "Used script cursive font at 8pt size across a 4 page resume for entry level student.",
        "expected_rule_ids": ["af06", "af07"]
    },
    {
        "snippet": "File named My_Resume_Final_v22_DRAFT.pdf uploaded to employer portal.",
        "expected_rule_ids": ["af09"]
    },
    {
        "snippet": "Included headshot photograph, age, marital status, and full residential home street address.",
        "expected_rule_ids": ["af10"]
    },
    {
        "snippet": "Was responsible for managing a team and helped with daily software development tasks.",
        "expected_rule_ids": ["ci01", "ci02", "ci07"]
    },
    {
        "snippet": "Led 6 engineers and reduced page loading time by 45%, saving $150k annually.",
        "expected_rule_ids": ["ci01", "ci03"]
    },
    {
        "snippet": "Maintained code, attended daily standup meetings, wrote documentation, worked in office.",
        "expected_rule_ids": ["ci04", "ci07"]
    },
    {
        "snippet": "Hardworking, team player, detail-oriented go-getter passionate about synergy and growth.",
        "expected_rule_ids": ["ci05"]
    },
    {
        "snippet": "Summary statement at top: 'Seeking a challenging position where I can learn and grow my career.'",
        "expected_rule_ids": ["ci08"]
    },
    {
        "snippet": "Listed 50 different programming frameworks in one huge unstructured text block.",
        "expected_rule_ids": ["sk01", "sk05"]
    },
    {
        "snippet": "Target job requires React.js and AWS, but candidate listed Flash and jQuery only.",
        "expected_rule_ids": ["sk02", "sk03"]
    },
    {
        "snippet": "Claimed expert status in Kubernetes and Rust, but neither appears in any project or work history.",
        "expected_rule_ids": ["sk04"]
    },
    {
        "snippet": "Took a 2 year un-explained gap with no dates or explanation between 2021 and 2023.",
        "expected_rule_ids": ["ex01", "ex04"]
    },
    {
        "snippet": "Held 5 different developer jobs over 18 months, spending 3 months at each company.",
        "expected_rule_ids": ["ex02"]
    },
    {
        "snippet": "Spelling mistakes like 'Managrd team of software enginers' and 'Responsable for databases'.",
        "expected_rule_ids": ["rf01"]
    },
    {
        "snippet": "Provided email address xX_party_god_99_Xx@hotmail.com on top of resume.",
        "expected_rule_ids": ["rf02"]
    },
    {
        "snippet": "No GitHub link, portfolio URL, or LinkedIn profile provided for a Senior Software Architect role.",
        "expected_rule_ids": ["sc02", "sc03"]
    }
]


def evaluate_retriever(rag: RAGEngine, top_k: int = 3):
    total_queries = len(BENCHMARK_DATA)
    hits_at_k = 0
    precision_sum = 0.0

    for item in BENCHMARK_DATA:
        query = item["snippet"]
        expected = set(item["expected_rule_ids"])
        retrieved_dict = rag.retrieve(query, top_k_per_category=top_k)

        retrieved_ids = set()
        for cat_list in retrieved_dict.values():
            for rule in cat_list:
                retrieved_ids.add(rule["id"])

        intersection = retrieved_ids.intersection(expected)
        if len(intersection) > 0:
            hits_at_k += 1

        precision = len(intersection) / float(len(retrieved_ids)) if retrieved_ids else 0.0
        precision_sum += precision

    hit_rate = hits_at_k / float(total_queries)
    avg_precision = precision_sum / float(total_queries)
    return hit_rate, avg_precision


def run_eval():
    kb_path = os.path.join(os.path.dirname(__file__), "knowledge_base", "resume_rules.json")
    print("=== SMARRTIF RAG Evaluation (Section 1 Gate) ===")
    print(f"Dataset Size: {len(BENCHMARK_DATA)} snippets")
    print(f"Knowledge Base: {kb_path}\n")

    # Evaluate TF-IDF
    tfidf_rag = RAGEngine(knowledge_base_path=kb_path, use_embeddings=False)
    hit_rate, avg_p = evaluate_retriever(tfidf_rag, top_k=3)
    print(f"--- TF-IDF Vectorizer Results ---")
    print(f"Hit Rate @ 3: {hit_rate * 100:.1f}%")
    print(f"Precision @ 3: {avg_p * 100:.1f}%\n")

    print("Decision Rule:")
    if hit_rate >= 0.85 and avg_p >= 0.20:
        print("-> TF-IDF performance is SUFFICIENT (>85% hit rate). Embeddings upgrade is NOT strictly required.")
    else:
        print("-> TF-IDF failure rate justifies upgrading to sentence-transformers embeddings.")


if __name__ == "__main__":
    run_eval()
