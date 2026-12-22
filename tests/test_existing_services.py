"""Offline regression checks for the original PDF and HTTP behavior."""

import io
import os
import tempfile
import uuid
import unittest
from unittest.mock import patch

import pymupdf

os.environ["DATABASE_PATH"] = str(os.path.join(tempfile.gettempdir(), f"smartclaim-tests-{uuid.uuid4().hex}.db"))

from app.services.gemini_service import GeminiServiceError
from app.services.pdf_service import PDFProcessingError, extract_text_from_pdf
from app.agents.claim_workflow import _review_route
from app.agents.tools import check_coverage, identify_missing_documents
from app.models import database
from app.services.rag_service import chunk_pages
from run import app


def sample_pdf(text="Policy number POL-1"):
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), text)
    content = document.tobytes()
    document.close()
    return content


class ExistingServiceTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_dashboard_and_homepage_load(self):
        home = self.client.get("/")
        self.assertEqual(home.status_code, 200)
        home.close()
        dashboard = self.client.get("/api/dashboard")
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn("llm", dashboard.json)

    def test_extracts_page_text(self):
        pages = extract_text_from_pdf(sample_pdf())
        self.assertEqual(pages[0]["page"], 1)
        self.assertIn("POL-1", pages[0]["text"])

    def test_rejects_non_pdf_bytes(self):
        with self.assertRaises(PDFProcessingError):
            extract_text_from_pdf(b"not a pdf")

    def test_extract_endpoint_rejects_wrong_extension(self):
        response = self.client.post(
            "/api/extract",
            data={"file": (io.BytesIO(b"anything"), "claim.txt")},
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 400)

    @patch("run.analyze_policy", return_value={"policy_number": "POL-1"})
    def test_extract_endpoint_returns_structured_analysis(self, _analyze):
        response = self.client.post(
            "/api/extract",
            data={"file": (io.BytesIO(sample_pdf()), "policy.pdf")},
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["policy_analysis"]["policy_number"], "POL-1")

    @patch("run.extract_with_ocr", return_value=[{"page": 1, "text": "OCR policy text"}])
    @patch("run.extract_text_from_pdf", return_value=[{"page": 1, "text": ""}])
    @patch("run.analyze_policy", return_value={"policy_number": "OCR-1"})
    def test_extract_endpoint_uses_ocr_for_scanned_pdf(self, _analyze, _extract, _ocr):
        response = self.client.post(
            "/api/extract",
            data={"file": (io.BytesIO(sample_pdf()), "scan.pdf")},
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["extracted_content"][0]["text"], "OCR policy text")

    def test_claim_creation_rejects_missing_claim_number(self):
        response = self.client.post("/api/claims", json={"claimant_name": "Sample"})
        self.assertEqual(response.status_code, 400)

    def test_review_requires_existing_assessment_and_persists_decision(self):
        claim_id = database.create_claim({"claim_number": f"TEST-{uuid.uuid4().hex[:10]}"})
        no_assessment = self.client.post(f"/api/claims/{claim_id}/review", json={
            "decision": "approved", "reviewer": "Reviewer A"})
        self.assertEqual(no_assessment.status_code, 409)
        database.save_assessment(claim_id, {"summary": "Preliminary", "human_review_required": True}, 10)
        response = self.client.post(f"/api/claims/{claim_id}/review", json={
            "decision": "documents_requested", "reviewer": "Reviewer A", "note": "Need bills"})
        self.assertEqual(response.status_code, 200)
        claim = database.get_claim(claim_id)
        self.assertEqual(claim["status"], "pending_documents")
        self.assertEqual(claim["reviews"][0]["reviewer"], "Reviewer A")
        self.assertTrue(any(event["event"] == "human_review" for event in claim["audit"]))

    def test_policy_exclusion_language_is_flagged_for_human_review(self):
        check = check_coverage(
            {"incident_type": "cosmetic surgery", "description": "cosmetic procedure"},
            [{"text": "Cosmetic procedures are not covered.", "document": "policy.pdf", "page": 1}],
        )
        self.assertEqual(check["status"], "evidence_found")
        self.assertIn("not covered", check["possible_exclusion_language"])

    def test_unrelated_evidence_leaves_coverage_uncertain(self):
        check = check_coverage(
            {"incident_type": "dental accident", "description": "tooth injury"},
            [{"text": "Hospital expenses are covered up to Rs 5 lakh.", "document": "policy.pdf", "page": 1}],
        )
        self.assertEqual(check["status"], "uncertain")

    def test_missing_documents_and_workflow_route(self):
        missing = identify_missing_documents(
            {"documents": [{"filename": "bill.pdf", "document_type": "claim"}]},
            [{"text": "Required claim documents: Hospital bills, Discharge summary, Medical prescriptions."}],
        )
        self.assertIn("discharge summary", missing)
        self.assertEqual(_review_route({"missing_documents": missing, "coverage_check": {"status": "evidence_found"}}), "needs_attention")

    def test_policy_chunks_keep_source_page_and_overlap(self):
        records = chunk_pages([{"page": 3, "text": "a" * 200}], "policy.pdf", chunk_size=100, overlap=20)
        self.assertEqual(len(records), 3)
        self.assertTrue(all(record["document"] == "policy.pdf" and record["page"] == 3 for record in records))
        self.assertEqual(records[0]["text"][-20:], records[1]["text"][:20])

    @patch("run.ask_gemini", side_effect=GeminiServiceError("provider unavailable"))
    def test_gemini_failure_returns_service_unavailable(self, _gemini):
        response = self.client.post("/api/ask", json={"prompt": "hello"})
        self.assertEqual(response.status_code, 503)

    def test_policy_retrieval_ranks_matching_metadata(self):
        """Exercise FAISS result ordering and metadata mapping with a tiny fake index."""
        import numpy as np
        from app.services.vector_store import PolicyVectorStore

        class FakeIndex:
            def __init__(self, _dimension): self.vectors = np.empty((0, 2), dtype="float32")
            def add(self, vectors): self.vectors = np.vstack([self.vectors, vectors])
            def search(self, query, k):
                scores = self.vectors @ query[0]
                ranked = np.argsort(scores)[::-1][:k]
                return scores[ranked][None, :], ranked[None, :]

        class FakeFaiss:
            IndexFlatIP = FakeIndex

        with patch("app.services.vector_store.embed_texts", side_effect=[
            np.array([[1, 0], [0, 1]], dtype="float32"), np.array([[0, 1]], dtype="float32")
        ]):
            store = PolicyVectorStore.__new__(PolicyVectorStore)
            store.faiss, store.index, store.records = FakeFaiss, None, []
            store.add([{"text": "hospital cover", "document": "one.pdf", "page": 1},
                       {"text": "cosmetic exclusion", "document": "two.pdf", "page": 2}])
            results = store.search("cosmetic", limit=1)
        self.assertEqual(results[0]["document"], "two.pdf")
        self.assertEqual(results[0]["page"], 2)


if __name__ == "__main__":
    unittest.main()
