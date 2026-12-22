
"""Small, lazy Gemini client wrapper used by the application services."""

import logging
import os
import threading
import time
from functools import lru_cache

from dotenv import load_dotenv
from google import genai

logger = logging.getLogger(__name__)
_usage_lock = threading.Lock()
_usage = {"calls": 0, "failures": 0, "input_tokens": 0, "output_tokens": 0}
load_dotenv()


class GeminiServiceError(RuntimeError):
    """Raised when Gemini is unavailable or returns an unusable response."""


@lru_cache(maxsize=1)
def _get_client():
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise GeminiServiceError("Gemini is not configured. Set GEMINI_API_KEY in .env.")
    return genai.Client(api_key=api_key)


def ask_gemini(prompt: str, *, response_mime_type: str | None = None) -> str:
    """Send a prompt to the configured model and return its text response.

    The client is created only when called, so the Flask app can start without
    credentials (for example, when running local PDF extraction or tests).
    """
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("Prompt must be a non-empty string.")

    config = {"response_mime_type": response_mime_type} if response_mime_type else None
    started = time.perf_counter()
    with _usage_lock:
        _usage["calls"] += 1
    try:
        response = _get_client().models.generate_content(
            model=os.getenv("GEMINI_MODEL", "gemini-3.8-flash"),
            contents=prompt,
            config=config,
        )
    except GeminiServiceError:
        with _usage_lock:
            _usage["failures"] += 1
        raise
    except Exception as exc:
        with _usage_lock:
            _usage["failures"] += 1
        logger.exception("Gemini generation failed")
        raise GeminiServiceError("Gemini request failed. Check connectivity and model settings.") from exc

    if not response or not response.text:
        with _usage_lock:
            _usage["failures"] += 1
        raise GeminiServiceError("Gemini returned an empty response.")
    usage = getattr(response, "usage_metadata", None)
    prompt_tokens = getattr(usage, "prompt_token_count", 0) or 0
    output_tokens = getattr(usage, "candidates_token_count", 0) or 0
    with _usage_lock:
        _usage["input_tokens"] += prompt_tokens
        _usage["output_tokens"] += output_tokens
    logger.info("Gemini call completed in %d ms; input_tokens=%s output_tokens=%s",
                round((time.perf_counter() - started) * 1000), prompt_tokens, output_tokens)
    return response.text.strip()


def get_llm_metrics():
    """Return process-local counters; provider billing is not estimated."""
    with _usage_lock:
        return {**_usage, "cost": None}
