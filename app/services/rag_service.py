"""Policy chunking, page metadata, vector retrieval, and grounded answers."""

import logging
from pathlib import Path

from app.services.gemini_service import ask_gemini
from app.services.pdf_service import extract_text_from_pdf
from app.services.vector_store import PolicyVectorStore

logger = logging.getLogger(__name__)
_store = None


def chunk_pages(pages, document_name, chunk_size=900, overlap=140):
    if chunk_size <= 0 or overlap < 0 or overlap >= chunk_size:
        raise ValueError("Chunk size must be positive and larger than overlap.")
    records = []
    for page in pages:
        text = " ".join(page["text"].split())
        start = 0
        while start < len(text):
            end = min(start + chunk_size, len(text))
            piece = text[start:end].strip()
            if piece:
                records.append({"text": piece, "document": document_name, "page": page["page"]})
            if end == len(text):
                break
            start = end - overlap
    return records


def index_policy_bytes(pdf_bytes, document_name):
    pages = extract_text_from_pdf(pdf_bytes)
    return index_policy_pages(pages, document_name)


def index_policy_pages(pages, document_name):
    global _store
    store = _get_store()
    records = chunk_pages(pages, document_name)
    store.add(records)
    logger.info("Indexed policy %s into %d chunks", document_name, len(records))
    return len(records)


def _get_store():
    global _store
    if _store is None:
        _store = PolicyVectorStore()
        policy_dir = Path(__file__).resolve().parents[2] / "data" / "policies"
        candidates = list(policy_dir.glob("*.pdf")) if policy_dir.exists() else []
        sample = Path(__file__).resolve().parents[2] / "data" / "sample_policy.pdf"
        if sample.exists():
            candidates.append(sample)
        for path in candidates:
            records = chunk_pages(extract_text_from_pdf(path.read_bytes()), path.name)
            _store.add(records)
    return _store


def search_policy(question, limit=4):
    results = _get_store().search(question, limit=limit)
    logger.info("Policy retrieval returned %d chunks", len(results))
    return results


def answer_policy_question(question):
    sources = search_policy(question)
    if not sources:
        return {"answer": "I could not find supporting information in the indexed policy documents.", "sources": []}
    context = "\n\n".join(f"[{s['document']}, page {s['page']}] {s['text']}" for s in sources)
    prompt = ("Answer the question using only the policy excerpts below. If they do not answer it, "
              "say so. Cite each factual statement with [document, page N]. Do not infer coverage.\n\n"
              f"EXCERPTS:\n{context}\n\nQUESTION: {question}")
    return {"answer": ask_gemini(prompt), "sources": sources}
