
import json
import logging

from app.services.gemini_service import ask_gemini

logger = logging.getLogger(__name__)


def analyze_policy(extracted_pages):

    # Combine text from all PDF pages
    policy_text = "\n".join(
        page["text"] for page in extracted_pages
    )

    prompt = f"""
    You are an insurance policy analysis assistant.

    Read the following insurance policy carefully.

    Answer using ONLY the information provided
    in the policy.

    If information is missing, clearly say
    that it is not mentioned in the policy.

    INSURANCE POLICY:

    {policy_text}

    Return only a JSON object with these keys: policy_number, policy_holder,
    insurance_type, maximum_coverage, waiting_period, exclusions,
    required_claim_documents. Use null or [] when the policy does not say.

    Do not make any final claim approval decisions.
    """

    # Send policy information to Gemini
    raw = ask_gemini(prompt, response_mime_type="application/json")
    try:
        parsed = json.loads(raw)
        if not isinstance(parsed, dict):
            raise ValueError("Expected a JSON object.")
        return parsed
    except (json.JSONDecodeError, ValueError):
        # Older Gemini responses may ignore JSON mode. Preserve their analysis
        # without pretending free-form text is structured data.
        logger.warning("Policy extraction response was not valid JSON")
        return {"raw_analysis": raw, "structured": False}
