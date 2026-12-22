"""Claim intake, analysis, and status endpoints."""

import logging
import re
import time

from flask import Blueprint, jsonify, request

from app.agents.claim_workflow import analyze_claim
from app.models import database
from app.services.gemini_service import GeminiServiceError

bp = Blueprint("claims", __name__)
logger = logging.getLogger(__name__)


@bp.post("/api/claims")
def create_claim():
    data = request.get_json(silent=True) or {}
    number = str(data.get("claim_number", "")).strip()
    if not number or len(number) > 64:
        return jsonify({"error": "claim_number is required (maximum 64 characters)."}), 400
    amount = data.get("requested_amount")
    if amount is not None:
        try:
            amount = float(amount)
            if amount < 0:
                raise ValueError
        except (TypeError, ValueError):
            return jsonify({"error": "requested_amount must be a non-negative number."}), 400
    data["requested_amount"] = amount
    try:
        claim_id = database.create_claim(data)
    except Exception as exc:
        if "UNIQUE constraint failed" in str(exc):
            return jsonify({"error": "claim_number already exists."}), 409
        logger.exception("Claim creation failed")
        return jsonify({"error": "Could not create claim."}), 500
    return jsonify({"success": True, "claim_id": claim_id, "status": "pending_analysis"}), 201


@bp.get("/api/claims")
def list_claims():
    return jsonify({"claims": database.list_claims()})


@bp.get("/api/claims/<int:claim_id>")
def claim_status(claim_id):
    claim = database.get_claim(claim_id)
    if claim is None:
        return jsonify({"error": "Claim not found."}), 404
    return jsonify(claim)


@bp.post("/api/claims/<int:claim_id>/analyze")
def analyze(claim_id):
    claim = database.get_claim(claim_id)
    if not claim:
        return jsonify({"error": "Claim not found."}), 404
    started = time.perf_counter()
    try:
        state = analyze_claim(claim)
        duration_ms = round((time.perf_counter() - started) * 1000)
        database.save_assessment(claim_id, state["assessment"], duration_ms)
        for step in state.get("execution_steps", []):
            with database.connect() as db:
                database.log_event(db, claim_id, "agent_step", {"tool": step})
        return jsonify({"success": True, "duration_ms": duration_ms,
                        "execution_steps": state["execution_steps"],
                        "assessment": state["assessment"]}), 200
    except (GeminiServiceError, RuntimeError) as exc:
        logger.exception("Claim analysis could not complete")
        with database.connect() as db:
            database.log_event(db, claim_id, "analysis_failed", {"reason": str(exc)})
        return jsonify({"success": False, "error": str(exc), "human_review_required": True}), 503
    except Exception:
        logger.exception("Unexpected claim analysis failure")
        return jsonify({"success": False, "error": "Claim analysis failed; retry or review manually."}), 500
