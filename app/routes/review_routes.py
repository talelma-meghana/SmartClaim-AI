"""Human reviewer decisions and audit trail."""

from flask import Blueprint, jsonify, request

from app.models import database

bp = Blueprint("reviews", __name__)
VALID_DECISIONS = {"approved", "rejected", "documents_requested"}


@bp.post("/api/claims/<int:claim_id>/review")
def review_claim(claim_id):
    data = request.get_json(silent=True) or {}
    decision = data.get("decision")
    reviewer = str(data.get("reviewer", "")).strip()
    note = str(data.get("note", "")).strip()
    if decision not in VALID_DECISIONS:
        return jsonify({"error": f"decision must be one of {sorted(VALID_DECISIONS)}."}), 400
    if not reviewer:
        return jsonify({"error": "reviewer is required."}), 400
    claim = database.get_claim(claim_id)
    if not claim:
        return jsonify({"error": "Claim not found."}), 404
    if not claim.get("assessment"):
        return jsonify({"error": "Run an AI assessment before submitting a review."}), 409
    database.save_review(claim_id, decision, reviewer, note)
    return jsonify({"success": True, "claim_id": claim_id, "decision": decision,
                    "status": database.get_claim(claim_id)["status"]}), 200
