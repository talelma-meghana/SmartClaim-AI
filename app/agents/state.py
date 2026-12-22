"""Typed state passed between LangGraph claim-processing nodes."""

from typing import Any, TypedDict


class ClaimState(TypedDict, total=False):
    claim: dict[str, Any]
    extracted_details: dict[str, Any]
    policy_evidence: list[dict[str, Any]]
    coverage_check: dict[str, Any]
    missing_documents: list[str]
    assessment: dict[str, Any]
    execution_steps: list[str]
    review_route: str
    error: str
