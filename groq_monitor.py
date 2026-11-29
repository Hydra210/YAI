"""Provider-side Groq rate-limit telemetry and preflight throttling.

This module is ordinary application middleware. It is never exposed to the
LLM as a function/tool and never places credentials in logs.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import time
from collections import deque

log = logging.getLogger("yuki.groq_monitor")

# RPM is not reliably exposed by Groq response headers. Only enforce an RPM
# ceiling when the owner explicitly configures one; otherwise report local
# rolling request counts as estimates.
_CONFIGURED_RPM = max(0, int(os.getenv("GROQ_RPM_LIMIT", "0")))
_FALLBACK_TPM = max(1000, int(os.getenv("GROQ_TPM_LIMIT", "8000")))
_TPM_UTILIZATION = min(0.95, max(0.50, float(os.getenv("GROQ_TPM_UTILIZATION", "0.82"))))
_STATES: dict[str, dict] = {}
_SHARED_TPM = {"token_limit": None, "tokens_remaining": None, "tokens_updated": 0.0, "tokens_reset_s": None, "request_limit": None, "requests_remaining": None, "requests_reset_s": None, "requests_updated": 0.0, "next_token_at": 0.0}
_LOCK = asyncio.Lock()


def _key_id(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]


def _duration(value) -> float | None:
    if value is None:
        return None
    raw = str(value).strip().lower()
    try:
        return max(0.0, float(raw))
    except ValueError:
        total = 0.0
        for amount, unit in re.findall(r"(\d+(?:\.\d+)?)(ms|s|m|h)", raw):
            total += float(amount) * {"ms": .001, "s": 1, "m": 60, "h": 3600}[unit]
        return total or None


def _number(headers, *names):
    for name in names:
        value = headers.get(name)
        if value is not None:
            try:
                return int(float(value))
            except (TypeError, ValueError):
                pass
    return None


def _state(key: str) -> dict:
    ident = _key_id(key)
    if ident not in _STATES:
        _STATES[ident] = {
            "requests": deque(), "token_limit": None, "tokens_remaining": None,
            "tokens_updated": 0.0, "tokens_reset_s": None,
            "request_limit": None, "requests_remaining": None,
            "requests_reset_s": None, "last_model": None,
            "last_usage": None, "last_seen": 0.0, "tpm": _SHARED_TPM,
        }
    return _STATES[ident]


def _emit(level: str, event: str, **fields) -> None:
    payload = {"component": "groq_rate_monitor", "event": event, **fields}
    getattr(log, level)("%s", json.dumps(payload, separators=(",", ":"), sort_keys=True))


async def before_request(key: str, model: str, estimated_tokens: int, key_label: str) -> float:
    """Wait for this key's known provider quota to permit the predicted request."""
    started = time.monotonic()
    while True:
        wait_for = 0.0
        async with _LOCK:
            state = _state(key)
            now = time.monotonic()
            window = state["requests"]
            while window and now - window[0] >= 60:
                window.popleft()

            # A configured RPM ceiling is an explicit owner setting, not a
            # fabricated value inferred from Groq's RPD response header.
            if _CONFIGURED_RPM and len(window) >= _CONFIGURED_RPM:
                wait_for = max(wait_for, 60 - (now - window[0]))

            remaining = state["tpm"]["tokens_remaining"]
            reset_s = state["tpm"]["tokens_reset_s"]
            if remaining is not None:
                elapsed = max(0.0, now - state["tpm"]["tokens_updated"])
                current_remaining = max(0, remaining)
                if reset_s is not None and elapsed >= reset_s:
                    # The provider's reset window has elapsed; refresh the
                    # local estimate from its last exact limit header.
                    current_remaining = state["tpm"]["token_limit"] or current_remaining
                    state["tpm"]["tokens_reset_s"] = None
                elif state["tpm"]["token_limit"]:
                    # Estimate gradual refill between provider snapshots. The
                    # exact limit comes from headers; this refill is explicitly
                    # an estimate, not a provider-reported remaining value.
                    refill_per_second = max(1.0, state["tpm"]["token_limit"] / 60.0)
                    current_remaining = min(state["tpm"]["token_limit"], current_remaining + elapsed * refill_per_second)
                if estimated_tokens > current_remaining:
                    if reset_s is not None and elapsed < reset_s:
                        wait_for = max(wait_for, max(0.25, reset_s - elapsed))
                    elif state["tpm"]["token_limit"]:
                        refill_per_second = max(1.0, state["tpm"]["token_limit"] / 60.0)
                        wait_for = max(wait_for, (estimated_tokens - current_remaining) / refill_per_second)
            daily_remaining = state["tpm"]["requests_remaining"]
            daily_reset = state["tpm"]["requests_reset_s"]
            if daily_remaining is not None and daily_remaining <= 0 and daily_reset is not None:
                daily_elapsed = max(0.0, now - state.get("requests_updated", 0.0))
                if daily_elapsed >= daily_reset:
                    state["tpm"]["requests_remaining"] = state["tpm"]["request_limit"]
                    state["tpm"]["requests_updated"] = now
                    state["tpm"]["requests_reset_s"] = None
                else:
                    wait_for = max(wait_for, max(0.25, daily_reset - daily_elapsed))

            # Before the first response header arrives, pace this key against
            # the configured fallback TPM. Once exact provider remaining-token
            # data is available, the provider snapshot controls admission.
            if remaining is None:
                token_rate = ((_FALLBACK_TPM * _TPM_UTILIZATION) / 60.0)
                wait_for = max(wait_for, state["tpm"]["next_token_at"] - now)

            if wait_for <= 0:
                window.append(now)
                if state["tpm"]["requests_remaining"] is not None:
                    state["tpm"]["requests_remaining"] = max(0, state["tpm"]["requests_remaining"] - 1)
                state["last_model"] = model
                state["last_seen"] = now
                if remaining is not None:
                    state["tpm"]["tokens_remaining"] = max(0, current_remaining - max(0, estimated_tokens))
                    state["tpm"]["tokens_updated"] = now
                else:
                    token_rate = max(1.0, (_FALLBACK_TPM * _TPM_UTILIZATION) / 60.0)
                    state["tpm"]["next_token_at"] = max(now, state["tpm"]["next_token_at"]) + (max(0, estimated_tokens) / token_rate)
                _emit("info", "request_admitted", key=key_label, model=model,
                      estimated_tokens=estimated_tokens,
                      provider_tpm_remaining=remaining,
                      provider_tpm_limit=state["tpm"]["token_limit"],
                      rpm_window_count=len(window),
                      rpm_limit=_CONFIGURED_RPM or None,
                      rpm_limit_source="configured" if _CONFIGURED_RPM else "not_reported")
                break

        _emit("warning", "request_throttled", key=key_label, model=model,
              estimated_tokens=estimated_tokens, wait_seconds=round(wait_for, 3),
              reason="configured_rpm_or_provider_tpm_remaining")
        await asyncio.sleep(min(max(wait_for, 0.1), 3600))

    waited = time.monotonic() - started
    if waited >= 0.05:
        _emit("info", "throttle_complete", key=key_label, model=model,
              waited_seconds=round(waited, 3), estimated_tokens=estimated_tokens)
    return waited


def record_response(key: str, model: str, headers, usage, key_label: str, status: str = "success") -> None:
    """Save exact provider headers and actual usage when the response supplies them."""
    normalized = {str(k).lower(): v for k, v in (headers or {}).items()}
    token_limit = _number(normalized, "x-ratelimit-limit-tokens")
    token_remaining = _number(normalized, "x-ratelimit-remaining-tokens")
    request_limit = _number(normalized, "x-ratelimit-limit-requests")
    request_remaining = _number(normalized, "x-ratelimit-remaining-requests")
    token_reset = _duration(normalized.get("x-ratelimit-reset-tokens"))
    request_reset = _duration(normalized.get("x-ratelimit-reset-requests"))
    usage_data = None
    if usage is not None:
        usage_data = {
            "prompt_tokens": getattr(usage, "prompt_tokens", None),
            "completion_tokens": getattr(usage, "completion_tokens", None),
            "total_tokens": getattr(usage, "total_tokens", None),
        }

    state = _state(key)
    now = time.monotonic()
    if token_limit is not None:
        state["tpm"]["token_limit"] = token_limit
    if token_remaining is not None:
        state["tpm"]["tokens_remaining"] = token_remaining
        state["tpm"]["tokens_updated"] = now
    if token_reset is not None:
        state["tpm"]["tokens_reset_s"] = token_reset
    if request_limit is not None:
        state["tpm"]["request_limit"] = request_limit  # Groq header is requests/day, not RPM.
    if request_remaining is not None:
        state["tpm"]["requests_remaining"] = request_remaining
    if request_reset is not None:
        state["tpm"]["requests_reset_s"] = request_reset
        state["tpm"]["requests_updated"] = now
    if request_limit is not None and state["tpm"]["requests_remaining"] is None:
        state["tpm"]["requests_remaining"] = request_limit
    state["last_usage"] = usage_data
    state["last_model"] = model
    state["last_seen"] = now

    _emit("info" if status == "success" else "warning", "response_recorded",
          key=key_label, model=model, status=status, provider_tpm_limit=token_limit,
          provider_tpm_remaining=token_remaining, provider_tpm_reset_seconds=token_reset,
          provider_request_limit_per_day=request_limit,
          provider_requests_remaining_today=request_remaining,
          provider_requests_reset_seconds=request_reset,
          actual_usage=usage_data,
          rpm_window_count=len(state["requests"]),
          rpm_limit=_CONFIGURED_RPM or None,
          rpm_limit_source="configured" if _CONFIGURED_RPM else "not_reported")


def record_error(key: str, model: str, error, key_label: str) -> None:
    response = getattr(error, "response", None)
    headers = getattr(response, "headers", {}) or {}
    status = getattr(error, "status_code", None)
    record_response(key, model, headers, None, key_label, status=f"http_{status or 'error'}")
    _emit("error", "request_failed", key=key_label, model=model,
          status_code=status, error_type=type(error).__name__,
          retry_after=(_duration(headers.get("retry-after")) if hasattr(headers, "get") else None))
