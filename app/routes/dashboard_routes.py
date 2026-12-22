"""Dashboard and grounded policy Q&A endpoints."""

from flask import Blueprint, jsonify, request

from app.models import database
from app.services.gemini_service import GeminiServiceError, get_llm_metrics
from app.services.rag_service import answer_policy_question

bp = Blueprint("dashboard", __name__)


@bp.get("/api/dashboard")
def metrics():
    data = database.dashboard_metrics()
    data["llm"] = get_llm_metrics()
    return jsonify(data)


@bp.post("/api/policy/ask")
def ask_policy():
    question = (request.get_json(silent=True) or {}).get("question", "").strip()
    if not question:
        return jsonify({"error": "question is required."}), 400
    try:
        return jsonify(answer_policy_question(question))
    except (RuntimeError, GeminiServiceError) as exc:
        return jsonify({"error": str(exc)}), 503
