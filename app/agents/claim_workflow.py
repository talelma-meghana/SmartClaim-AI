"""An explicit, inspectable LangGraph workflow for preliminary claim review."""

import logging

from app.agents.state import ClaimState
from app.agents.tools import (check_coverage, extract_claim_details,
                              generate_claim_assessment, identify_missing_documents,
                              search_policy)

logger = logging.getLogger(__name__)


def _step(state, name):
    steps = list(state.get("execution_steps", []))
    steps.append(name)
    logger.info("Claim workflow step: %s", name)
    return steps


def _extract_node(state):
    return {"extracted_details": extract_claim_details(state["claim"]),
            "execution_steps": _step(state, "extract_claim_details")}


def _search_node(state):
    return {"policy_evidence": search_policy(state["extracted_details"]),
            "execution_steps": _step(state, "search_policy")}


def _coverage_node(state):
    return {"coverage_check": check_coverage(state["extracted_details"], state.get("policy_evidence", [])),
            "execution_steps": _step(state, "check_coverage")}


def _documents_node(state):
    return {"missing_documents": identify_missing_documents(state["claim"], state.get("policy_evidence", [])),
            "execution_steps": _step(state, "identify_missing_documents")}


def _review_route(state):
    """Route incomplete or uncertain cases explicitly to reviewer attention."""
    if (state.get("missing_documents")
            or state.get("coverage_check", {}).get("status") != "evidence_found"
            or state.get("coverage_check", {}).get("possible_exclusion_language")):
        return "needs_attention"
    return "evidence_ready"


def _needs_attention_node(state):
    return {"review_route": "needs_attention",
            "execution_steps": _step(state, "route_to_reviewer_attention")}


def _evidence_ready_node(state):
    return {"review_route": "evidence_ready",
            "execution_steps": _step(state, "route_with_policy_evidence")}


def _assessment_node(state):
    result = generate_claim_assessment(state["extracted_details"], state.get("policy_evidence", []),
                                       state["coverage_check"], state["missing_documents"])
    result["review_route"] = state.get("review_route", "needs_attention")
    return {"assessment": result, "execution_steps": _step(state, "generate_claim_assessment")}


def build_claim_graph():
    try:
        from langgraph.graph import END, START, StateGraph
    except ImportError as exc:
        raise RuntimeError("LangGraph is not installed. Install requirements.txt.") from exc
    graph = StateGraph(ClaimState)
    graph.add_node("extract_claim_details", _extract_node)
    graph.add_node("search_policy", _search_node)
    graph.add_node("check_coverage", _coverage_node)
    graph.add_node("identify_missing_documents", _documents_node)
    graph.add_node("needs_attention", _needs_attention_node)
    graph.add_node("evidence_ready", _evidence_ready_node)
    graph.add_node("generate_claim_assessment", _assessment_node)
    graph.add_edge(START, "extract_claim_details")
    graph.add_conditional_edges("extract_claim_details", lambda _state: "search_policy",
                                {"search_policy": "search_policy"})
    graph.add_edge("search_policy", "check_coverage")
    graph.add_edge("check_coverage", "identify_missing_documents")
    graph.add_conditional_edges("identify_missing_documents", _review_route,
                                {"needs_attention": "needs_attention",
                                 "evidence_ready": "evidence_ready"})
    graph.add_edge("needs_attention", "generate_claim_assessment")
    graph.add_edge("evidence_ready", "generate_claim_assessment")
    graph.add_edge("generate_claim_assessment", END)
    return graph.compile()


def analyze_claim(claim):
    """Execute each named domain tool in order and return state plus evidence."""
    workflow = build_claim_graph()
    return workflow.invoke({"claim": claim, "execution_steps": []})
