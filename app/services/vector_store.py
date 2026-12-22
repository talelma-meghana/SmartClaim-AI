"""Simple FAISS index with parallel source metadata records."""

import numpy as np

from app.services.embedding_service import embed_texts


class PolicyVectorStore:
    def __init__(self):
        try:
            import faiss
        except ImportError as exc:
            raise RuntimeError("FAISS is missing. Install requirements.txt.") from exc
        self.faiss = faiss
        self.index = None
        self.records = []

    def add(self, records):
        if not records:
            return
        vectors = np.asarray(embed_texts([record["text"] for record in records]), dtype="float32")
        if self.index is None:
            self.index = self.faiss.IndexFlatIP(vectors.shape[1])
        self.index.add(vectors)
        self.records.extend(records)

    def search(self, query, limit=4):
        if self.index is None or not self.records:
            return []
        vector = np.asarray(embed_texts([query]), dtype="float32")
        scores, indices = self.index.search(vector, min(limit, len(self.records)))
        return [{**self.records[int(i)], "score": float(score)}
                for score, i in zip(scores[0], indices[0]) if i >= 0]
