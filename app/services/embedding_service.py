"""Sentence Transformer embedding adapter (loaded only when RAG is used)."""

import os
from functools import lru_cache


@lru_cache(maxsize=1)
def _model():
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError as exc:
        raise RuntimeError("RAG dependencies are missing. Install requirements.txt.") from exc
    model_name = os.getenv("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
    return SentenceTransformer(model_name)


def embed_texts(texts):
    return _model().encode(texts, normalize_embeddings=True, convert_to_numpy=True)
