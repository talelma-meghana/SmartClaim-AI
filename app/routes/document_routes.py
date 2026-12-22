"""Upload and parse policy and claim PDFs."""

import logging
import os
import uuid
from pathlib import Path

from flask import Blueprint, current_app, jsonify, request
from werkzeug.utils import secure_filename

from app.models import database
from app.services.ocr_service import extract_with_ocr
from app.services.pdf_service import PDFProcessingError, extract_text_from_pdf
from app.services.rag_service import index_policy_pages

bp = Blueprint("documents", __name__)
logger = logging.getLogger(__name__)


@bp.post("/api/documents/upload")
def upload_document():
    uploaded = request.files.get("file")
    if not uploaded or not uploaded.filename:
        return jsonify({"error": "A PDF file is required."}), 400
    if Path(uploaded.filename).suffix.lower() != ".pdf":
        return jsonify({"error": "Only PDF files are supported."}), 400
    content = uploaded.read()
    try:
        pages = extract_text_from_pdf(content)
        if not any(page["text"] for page in pages):
            pages = extract_with_ocr(content)
    except PDFProcessingError as exc:
        return jsonify({"error": str(exc)}), 400
    except RuntimeError as exc:
        return jsonify({"error": str(exc)}), 503

    kind = request.form.get("document_type", "claim").lower()
    if kind not in {"policy", "claim"}:
        return jsonify({"error": "document_type must be 'policy' or 'claim'."}), 400

    safe_name = secure_filename(uploaded.filename) or "document.pdf"
    storage_dir = Path(current_app.config["UPLOAD_FOLDER"])
    storage_dir.mkdir(parents=True, exist_ok=True)
    stored_name = f"{uuid.uuid4().hex}_{safe_name}"
    (storage_dir / stored_name).write_bytes(content)

    if kind == "policy":
        try:
            chunks = index_policy_pages(pages, safe_name)
        except RuntimeError as exc:
            (storage_dir / stored_name).unlink(missing_ok=True)
            return jsonify({"error": str(exc)}), 503
        return jsonify({"success": True, "document_type": kind, "filename": safe_name,
                        "pages": len(pages), "indexed_chunks": chunks}), 201

    claim_id = request.form.get("claim_id", type=int)
    if not claim_id or not database.get_claim(claim_id):
        (storage_dir / stored_name).unlink(missing_ok=True)
        return jsonify({"error": "A valid claim_id is required for claim documents."}), 400
    doc_id = database.save_document(claim_id, safe_name, "claim", {"pages": pages})
    return jsonify({"success": True, "document_id": doc_id, "filename": safe_name,
                    "document_type": kind, "pages": len(pages)}), 201
