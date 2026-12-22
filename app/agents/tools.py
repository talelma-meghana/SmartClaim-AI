"""Small domain tools called by the LangGraph workflow."""

import json

from app.services.gemini_service import ask_gemini
from app.services.rag_service import search_policy as retrieve_policy

REQUIRED_DOCUMENTS = ["hospital bills", "discharge summary", "medical prescriptions"]


def extract_claim_details(claim):
    """Extract structured details from the claim and its OCR/PDF text."""
    document_text = "\n".join(
        "\n".join(page.get("text", "") for page in document.get("extracted_data", {}).get("pages", []))
        for document in claim.get("documents", [])
    )
    details = {key: claim.get(key) for key in
               ("claim_number", "policy_number", "claimant_name", "incident_type", "incident_date", "description", "requested_amount")}
    if document_text.strip():
        prompt = ("Extract only facts stated in this claim document. Return a JSON object with keys "
                  "claimant_name, policy_number, incident_type, incident_date, description, requested_amount. "
                  "Use null for unknown values. Do not decide coverage.\n\n" + document_text[:16000])
        try:
            extracted = json.loads(ask_gemini(prompt, response_mime_type="application/json"))
            if isinstance(extracted, dict):
                details.update({key: value for key, value in extracted.items() if value is not None})
        except (ValueError, json.JSONDecodeError):
            # Keep user-entered claim fields; the workflow flags uncertainty.
            pass
    return details


def search_policy(claim_details):
    query = " ".join(str(claim_details.get(key) or "") for key in
                     ("incident_type", "description", "requested_amount"))
    results = retrieve_policy(query or "policy coverage exclusions waiting period")
    results += retrieve_policy("required claim documents and documents to submit", limit=3)
    unique = {}
    for result in results:
        unique[(result["document"], result["page"], result["text"])] = result
    return list(unique.values())


def check_coverage(claim_details, evidence):
    if not evidence:
        return {"status": "uncertain", "reason": "No indexed policy evidence was retrieved."}
    text = " ".join(item["text"].lower() for item in evidence)
    incident = (claim_details.get("incident_type") or "").lower()
    description = (claim_details.get("description") or "").lower()
    terms = set((incident + " " + description).split()) - {"claim", "treatment", "hospital", "for", "and", "the"}
    relevant = any(term in text for term in terms if len(term) > 3)
    # This check only flags possible policy wording for a human; it is not an outcome.
    exclusion_phrases = [phrase for phrase in ("not covered", "excluded", "exclusion", "waiting period") if phrase in text]
    return {"status": "evidence_found" if relevant else "uncertain",
            "reason": "Potentially relevant policy wording found; an authorized reviewer must interpret it." if relevant else
                      "Retrieved excerpts do not clearly establish whether this claim is covered.",
            "possible_exclusion_language": exclusion_phrases}


def identify_missing_documents(claim, evidence):
    policy_text = " ".join(item.get("text", "") for item in evidence).lower()
    # Only check document types explicitly named in retrieved policy text.
    required = [name for name in REQUIRED_DOCUMENTS if name in policy_text]
    present = " ".join(
        str(item.get("filename", "")).lower() + " " + str(item.get("document_type", "")).lower()
        for item in claim.get("documents", [])
    )
    aliases = {"hospital bills": ("hospital bill", "hospital bills", "medical bill", "invoice"),
               "discharge summary": ("discharge summary", "discharge.pdf"),
               "medical prescriptions": ("prescription", "prescriptions", "medical prescription")}
    return [name for name in required if not any(alias in present for alias in aliases.get(name, (name,)))]


def generate_claim_assessment(details, evidence, coverage_check, missing_documents):
    if not evidence:
        return {"summary": "No relevant policy clauses were retrieved. Coverage cannot be assessed from the indexed documents.",
                "review_reasons": ["Policy evidence is unavailable; manual policy review is required."],
                "human_review_required": True, "policy_evidence": [],
                "coverage_check": coverage_check, "missing_documents": missing_documents,
                "claim_details": details, "status": "pending_review"}
    excerpts = "\n".join(f"[{item['document']}, page {item['page']}] {item['text']}" for item in evidence)
    prompt = ("Prepare a concise preliminary insurance claim assessment for a human reviewer. "
              "Never approve or reject the claim. Do not infer facts or policy terms. State uncertainty and missing evidence. "
              "Return JSON with keys summary, review_reasons, human_review_required (always true).\n\n"
              f"CLAIM FACTS: {json.dumps(details)}\nPOLICY CHECK: {json.dumps(coverage_check)}\n"
              f"MISSING DOCUMENTS: {json.dumps(missing_documents)}\nPOLICY EXCERPTS:\n{excerpts}")
    try:
        result = json.loads(ask_gemini(prompt, response_mime_type="application/json"))
    except (ValueError, json.JSONDecodeError):
        result = {"summary": "AI could not produce a structured assessment. Please review the claim and cited evidence.",
                  "review_reasons": ["Structured assessment generation failed."], "human_review_required": True}
    if not isinstance(result, dict):
        result = {"summary": "AI returned an unexpected response. Human review is required.", "review_reasons": [], "human_review_required": True}
    result["human_review_required"] = True
    result["policy_evidence"] = evidence
    result["coverage_check"] = coverage_check
    result["missing_documents"] = missing_documents
    result["claim_details"] = details
    result["status"] = "pending_review"
    return result
