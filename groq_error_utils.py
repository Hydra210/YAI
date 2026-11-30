"""Structured Groq API error classification and safe diagnostic formatting."""
from __future__ import annotations

import re

_ORGANIZATION_RESTRICTED = "organization_restricted"
_MODEL_PERMISSION_CODES = {
    "model_permission_blocked_org",
    "model_permission_blocked_project",
}


def details(exc) -> dict[str, str | None]:
    """Extract the provider's structured error fields without assuming a status code."""
    body = getattr(exc, "body", None)
    if not isinstance(body, dict):
        response = getattr(exc, "response", None)
        try:
            body = response.json() if response is not None else None
        except Exception:
            body = None
    error = body.get("error", body) if isinstance(body, dict) else {}
    if not isinstance(error, dict):
        error = {}
    message = error.get("message")
    if not isinstance(message, str) or not message.strip():
        message = str(exc)
    code = error.get("code")
    error_type = error.get("type")
    return {
        "code": str(code).strip().lower() if code is not None else None,
        "type": str(error_type).strip().lower() if error_type is not None else None,
        "message": message.strip(),
    }


def is_organization_restricted(exc) -> bool:
    info = details(exc)
    return info["code"] == _ORGANIZATION_RESTRICTED or bool(
        re.search(r"\\borganization_restricted\\b", info["message"] or "", re.I)
    )


def is_model_permission_error(exc) -> bool:
    return details(exc)["code"] in _MODEL_PERMISSION_CODES


def safe_message(exc, limit: int = 220) -> str:
    """Return a short diagnostic message with credential-like values redacted."""
    message = details(exc)["message"] or ""
    message = re.sub(r"gsk_[A-Za-z0-9_-]+", "gsk_[REDACTED]", message)
    message = re.sub(r"(?i)\\bBearer\\s+\\S+", "Bearer [REDACTED]", message)
    # Groq may echo the rejected tool generation, which can contain user data.
    message = re.sub(r"(?is),?\\s*['\"]?failed_generation['\"]?\\s*:\\s*.*$", ", failed_generation=[omitted]", message)
    return " ".join(message.split())[:max(40, int(limit))]
