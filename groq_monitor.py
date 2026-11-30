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
            "requests_reset_s": None, "requests_updated": 0.0, "last_model": None,
            "last_usage": None, "last_seen": 0.0, "next_token_at": 0.0,
            "label": ident, "in_flight": 0, "total_requests": 0, "total_tokens": 0,
            "last_status": "idle", "events": deque(maxlen=100),
        }
    return _STATES[ident]


def _emit(level: str, event: str, **fields) -> None:
    payload = {"component": "groq_rate_monitor", "event": event, **fields}
    getattr(log, level)("%s", json.dumps(payload, separators=(",", ":"), sort_keys=True))


def max_request_budget(keys) -> int:
    """Return the largest safe single-request budget across the supplied organizations.

    This is a per-organization ceiling, not a combined pool ceiling: one completion
    still runs through one Groq organization.
    """
    budgets = []
    for key in keys:
        state = _state(key)
        limit = state.get("token_limit")
        if limit and state.get("tokens_remaining") is not None:
            budgets.append(int(limit))
        else:
            fallback = _FALLBACK_TPM * _TPM_UTILIZATION
            budgets.append(int(min(float(limit), fallback) if limit else fallback))
    return max(budgets, default=int(_FALLBACK_TPM * _TPM_UTILIZATION))


async def reserve_best(keys, model: str, estimated_tokens: int) -> int:
    """Atomically reserve the healthiest available organization with the most headroom.

    keys is an ordered sequence of (API key, safe display label) pairs. The
    order is only a tie-breaker; capacity and in-flight load drive selection.
    Returns the selected position in keys and waits only when every pool is
    temporarily saturated.
    """
    if not keys:
        raise RuntimeError("no Groq organizations are available")
    estimate = max(1, int(estimated_tokens))

    while True:
        waits = []
        candidates = []
        impossible = 0
        async with _LOCK:
            now = time.monotonic()
            for index, (key, label) in enumerate(keys):
                state = _state(key)
                state["label"] = str(label)[:40]
                window = state["requests"]
                while window and now - window[0] >= 60:
                    window.popleft()

                wait_for = 0.0
                if _CONFIGURED_RPM and len(window) >= _CONFIGURED_RPM:
                    wait_for = max(wait_for, 60 - (now - window[0]))

                remaining = state["tokens_remaining"]
                limit = state["token_limit"]
                reset_s = state["tokens_reset_s"]
                current_remaining = None
                if remaining is not None:
                    elapsed = max(0.0, now - state["tokens_updated"])
                    current_remaining = max(0.0, float(remaining))
                    if reset_s is not None and elapsed >= reset_s:
                        current_remaining = float(limit or current_remaining)
                        state["tokens_reset_s"] = None
                    elif limit:
                        refill = max(1.0, float(limit) / 60.0) * elapsed
                        current_remaining = min(float(limit), current_remaining + refill)
                    if limit and estimate > limit:
                        impossible += 1
                        continue
                    if estimate > current_remaining:
                        if reset_s is not None and elapsed < reset_s:
                            wait_for = max(wait_for, max(0.25, reset_s - elapsed))
                        elif limit:
                            refill_rate = max(1.0, float(limit) / 60.0)
                            wait_for = max(wait_for, (estimate - current_remaining) / refill_rate)
                        else:
                            wait_for = max(wait_for, 1.0)
                else:
                    fallback_capacity = min(float(limit or _FALLBACK_TPM), _FALLBACK_TPM * _TPM_UTILIZATION)
                    if estimate > fallback_capacity:
                        impossible += 1
                        continue
                    if state["next_token_at"] > now:
                        wait_for = max(wait_for, state["next_token_at"] - now)

                daily_remaining = state["requests_remaining"]
                daily_reset = state["requests_reset_s"]
                if daily_remaining is not None and daily_remaining <= 0:
                    daily_elapsed = max(0.0, now - state["requests_updated"])
                    if daily_reset is not None and daily_elapsed >= daily_reset:
                        state["requests_remaining"] = state["request_limit"]
                        state["requests_updated"] = now
                        state["requests_reset_s"] = None
                    else:
                        wait_for = max(wait_for, max(0.25, (daily_reset - daily_elapsed) if daily_reset is not None else 60.0))

                if wait_for > 0:
                    waits.append(wait_for)
                    continue

                if current_remaining is None:
                    headroom = 1.0
                else:
                    headroom = current_remaining / max(1.0, float(limit or current_remaining))
                score = headroom - (state["in_flight"] * 0.35) - (len(window) * 0.01)
                candidates.append((score, index, state, current_remaining, now))

            if candidates:
                _, index, state, current_remaining, now = max(candidates, key=lambda item: item[0])
                key, label = keys[index]
                state["requests"].append(now)
                state["in_flight"] += 1
                state["total_requests"] += 1
                state["last_status"] = "in_flight"
                state["last_model"] = model
                state["last_seen"] = now
                if state["requests_remaining"] is not None:
                    state["requests_remaining"] = max(0, state["requests_remaining"] - 1)
                if current_remaining is not None:
                    state["tokens_remaining"] = max(0.0, current_remaining - estimate)
                    state["tokens_updated"] = now
                else:
                    token_rate = max(1.0, fallback_capacity / 60.0)
                    state["next_token_at"] = max(now, state["next_token_at"]) + (estimate / token_rate)
                _emit("info", "organization_reserved", key=label, account_pool=_key_id(key),
                      model=model, estimated_tokens=estimate, in_flight=state["in_flight"],
                      selection="capacity_aware_load_balance")
                return index

            if impossible == len(keys):
                raise ValueError(
                    f"request estimate ({estimate} tokens) exceeds the safe TPM capacity "
                    "of every configured Groq organization"
                )
            wait_for = min(waits) if waits else 1.0

        _emit("info", "pool_wait", organizations=len(keys), estimated_tokens=estimate,
              wait_seconds=round(wait_for, 3))
        await asyncio.sleep(min(max(wait_for, 0.1), 60))


async def before_request(key: str, model: str, estimated_tokens: int, key_label: str) -> float:
    """Wait for this key's known provider quota to permit the predicted request."""
    started = time.monotonic()
    while True:
        wait_for = 0.0
        async with _LOCK:
            state = _state(key)
            state["label"] = key_label
            now = time.monotonic()
            window = state["requests"]
            while window and now - window[0] >= 60:
                window.popleft()

            # A configured RPM ceiling is an explicit owner setting, not a
            # fabricated value inferred from Groq's RPD response header.
            if _CONFIGURED_RPM and len(window) >= _CONFIGURED_RPM:
                wait_for = max(wait_for, 60 - (now - window[0]))

            remaining = state["tokens_remaining"]
            reset_s = state["tokens_reset_s"]
            if remaining is not None:
                elapsed = max(0.0, now - state["tokens_updated"])
                current_remaining = max(0, remaining)
                if reset_s is not None and elapsed >= reset_s:
                    # The provider's reset window has elapsed; refresh the
                    # local estimate from its last exact limit header.
                    current_remaining = state["token_limit"] or current_remaining
                    state["tokens_reset_s"] = None
                elif state["token_limit"]:
                    # Estimate gradual refill between provider snapshots. The
                    # exact limit comes from headers; this refill is explicitly
                    # an estimate, not a provider-reported remaining value.
                    refill_per_second = max(1.0, state["token_limit"] / 60.0)
                    current_remaining = min(state["token_limit"], current_remaining + elapsed * refill_per_second)
                if estimated_tokens > current_remaining:
                    if reset_s is not None and elapsed < reset_s:
                        wait_for = max(wait_for, max(0.25, reset_s - elapsed))
                    elif state["token_limit"]:
                        refill_per_second = max(1.0, state["token_limit"] / 60.0)
                        wait_for = max(wait_for, (estimated_tokens - current_remaining) / refill_per_second)
            daily_remaining = state["requests_remaining"]
            daily_reset = state["requests_reset_s"]
            if daily_remaining is not None and daily_remaining <= 0 and daily_reset is not None:
                daily_elapsed = max(0.0, now - state["requests_updated"])
                if daily_elapsed >= daily_reset:
                    state["requests_remaining"] = state["request_limit"]
                    state["requests_updated"] = now
                    state["requests_reset_s"] = None
                else:
                    wait_for = max(wait_for, max(0.25, daily_reset - daily_elapsed))

            # Before the first response header arrives, pace this key against
            # the configured fallback TPM. Once exact provider remaining-token
            # data is available, the provider snapshot controls admission.
            if remaining is None:
                token_rate = ((_FALLBACK_TPM * _TPM_UTILIZATION) / 60.0)
                wait_for = max(wait_for, state["next_token_at"] - now)

            if wait_for <= 0:
                window.append(now)
                state["in_flight"] += 1
                state["total_requests"] += 1
                state["last_status"] = "in_flight"
                if state["requests_remaining"] is not None:
                    state["requests_remaining"] = max(0, state["requests_remaining"] - 1)
                state["last_model"] = model
                state["last_seen"] = now
                if remaining is not None:
                    state["tokens_remaining"] = max(0, current_remaining - max(0, estimated_tokens))
                    state["tokens_updated"] = now
                else:
                    token_rate = max(1.0, (_FALLBACK_TPM * _TPM_UTILIZATION) / 60.0)
                    state["next_token_at"] = max(now, state["next_token_at"]) + (max(0, estimated_tokens) / token_rate)
                _emit("info", "request_admitted", key=key_label, account_pool=_key_id(key), model=model,
                      estimated_tokens=estimated_tokens,
                      provider_tpm_remaining=remaining,
                      provider_tpm_limit=state["token_limit"],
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
    state["label"] = key_label
    now = time.monotonic()
    state["in_flight"] = max(0, state["in_flight"] - 1)
    state["last_status"] = "active" if state["in_flight"] else ("success" if status == "success" else "error")
    if token_limit is not None:
        state["token_limit"] = token_limit
    if token_remaining is not None:
        current = state["tokens_remaining"]
        state["tokens_remaining"] = token_remaining if current is None else min(current, token_remaining)
        state["tokens_updated"] = now
    if token_reset is not None:
        state["tokens_reset_s"] = token_reset
    if request_limit is not None:
        state["request_limit"] = request_limit  # Groq header is requests/day, not RPM.
    if request_remaining is not None:
        current_requests = state["requests_remaining"]
        state["requests_remaining"] = request_remaining if current_requests is None else min(current_requests, request_remaining)
    if request_reset is not None:
        state["requests_reset_s"] = request_reset
        state["requests_updated"] = now
    if request_limit is not None and state["requests_remaining"] is None:
        state["requests_remaining"] = request_limit
    state["last_usage"] = usage_data
    if usage_data and isinstance(usage_data.get("total_tokens"), int):
        state["total_tokens"] += max(0, usage_data["total_tokens"])
    state["last_model"] = model
    state["last_seen"] = now
    state["events"].appendleft({"at": time.time(), "key": key_label, "model": model,
                                "status": status, "tokens": (usage_data or {}).get("total_tokens")})

    _emit("info" if status == "success" else "warning", "response_recorded",
          key=key_label, account_pool=_key_id(key), model=model, status=status, provider_tpm_limit=token_limit,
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


def release_reservation(key: str, key_label: str) -> None:
    """Release an in-flight slot when a request task is cancelled.

    Token reservations are intentionally not refunded because the provider may
    already have received part or all of the cancelled request.
    """
    state = _state(key)
    state["label"] = str(key_label)[:40]
    state["in_flight"] = max(0, state.get("in_flight", 0) - 1)
    state["last_status"] = "active" if state["in_flight"] else "cancelled"
    state["last_seen"] = time.monotonic()
    _emit("warning", "request_cancelled", key=key_label, account_pool=_key_id(key),
          in_flight=state["in_flight"])


def register_key(key: str, key_label: str) -> None:
    """Register a configured account without exposing its credential."""
    state = _state(key)
    state["label"] = str(key_label)[:40]


def snapshot(
    allowed_labels: set[str] | None = None,
    aggregate_labels: set[str] | None = None,
    usage_labels: set[str] | None = None,
) -> dict:
    """Return secret-free per-visible-key telemetry and aggregate pool capacity."""
    now = time.monotonic()
    pools = []
    events = []
    for ident, state in list(_STATES.items()):
        if allowed_labels is not None and state.get("label") not in allowed_labels:
            continue
        seen = state.get("last_seen", 0.0)
        pool_remaining = state.get("tokens_remaining")
        pool_limit = int(
            state.get("token_limit") if pool_remaining is not None and state.get("token_limit")
            else min(float(state.get("token_limit") or _FALLBACK_TPM), _FALLBACK_TPM * _TPM_UTILIZATION)
        )
        if pool_remaining is None:
            token_rate = max(1.0, (_FALLBACK_TPM * _TPM_UTILIZATION) / 60.0)
            queued_tokens = max(0.0, state.get("next_token_at", 0.0) - now) * token_rate
            pool_remaining = min(float(pool_limit), max(0.0, (_FALLBACK_TPM * _TPM_UTILIZATION) - queued_tokens))
        else:
            elapsed = max(0.0, now - state.get("tokens_updated", now))
            reset_s = state.get("tokens_reset_s")
            if reset_s is not None and elapsed >= reset_s:
                pool_remaining = float(pool_limit)
            else:
                pool_remaining = min(float(pool_limit), max(0.0, float(pool_remaining)) + elapsed * pool_limit / 60.0)
        pools.append({
            "id": ident,
            "label": state.get("label") or f"account {ident[:6]}",
            "status": "in_flight" if state.get("in_flight", 0) else state.get("last_status", "idle"),
            "in_flight": int(state.get("in_flight", 0)),
            "requests": int(state.get("total_requests", 0)),
            "tokens": int(state.get("total_tokens", 0)),
            "model": state.get("last_model"),
            "last_seen_seconds": round(max(0.0, now - seen), 1) if seen else None,
            "tpm_limit": pool_limit,
            "tpm_remaining": int(round(pool_remaining)),
            "tpm_used": max(0, int(round(pool_limit - pool_remaining))),
            "rpd_limit": state.get("request_limit"),
            "rpd_remaining": state.get("requests_remaining"),
            "rpm_window": len(state.get("requests", ())),
            "last_usage": state.get("last_usage"),
        })
        events.extend(
            event for event in state.get("events", ())
            if allowed_labels is None or event.get("key") in allowed_labels
        )

    capacity_states = [
        state for state in _STATES.values()
        if aggregate_labels is None or state.get("label") in aggregate_labels
    ]
    usage_states = [
        state for state in _STATES.values()
        if usage_labels is None or state.get("label") in usage_labels
    ]
    combined_tpm_limit = 0
    combined_tpm_remaining = 0.0
    capacity_estimated = False
    for state in capacity_states:
        limit = state.get("token_limit")
        remaining = state.get("tokens_remaining")
        if remaining is None:
            # Until the provider reports remaining TPM, admission uses this conservative fallback.
            limit = min(float(limit or _FALLBACK_TPM), _FALLBACK_TPM * _TPM_UTILIZATION)
            capacity_estimated = True
        elif not limit:
            limit = _FALLBACK_TPM * _TPM_UTILIZATION
            capacity_estimated = True
        combined_tpm_limit += int(limit)

        if remaining is None:
            safe_capacity = _FALLBACK_TPM * _TPM_UTILIZATION
            token_rate = max(1.0, safe_capacity / 60.0)
            queued_tokens = max(0.0, state.get("next_token_at", 0.0) - now) * token_rate
            remaining = min(float(limit), max(0.0, safe_capacity - queued_tokens))
        else:
            elapsed = max(0.0, now - state.get("tokens_updated", now))
            reset_s = state.get("tokens_reset_s")
            if reset_s is not None and elapsed >= reset_s:
                remaining = float(limit)
            elif limit:
                remaining = min(float(limit), max(0.0, float(remaining)) + elapsed * float(limit) / 60.0)
        combined_tpm_remaining += max(0.0, float(remaining))

    pools.sort(key=lambda item: (item["status"] != "in_flight", item["label"]))
    events.sort(key=lambda item: item.get("at", 0), reverse=True)
    return {
        "pools": pools,
        "events": events[:100],
        "active_requests": sum(int(state.get("in_flight", 0)) for state in capacity_states),
        "known_accounts": len(capacity_states),
        "total_requests": sum(int(state.get("total_requests", 0)) for state in usage_states),
        "total_tokens": sum(int(state.get("total_tokens", 0)) for state in usage_states),
        "usage_accounts": len(usage_states),
        "combined_tpm_limit": combined_tpm_limit,
        "combined_tpm_remaining": int(round(combined_tpm_remaining)),
        "combined_tpm_used": max(0, int(round(combined_tpm_limit - combined_tpm_remaining))),
        "combined_tpm_estimated": capacity_estimated,
        "generated_at": time.time(),
    }
