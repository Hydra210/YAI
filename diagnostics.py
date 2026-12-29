from __future__ import annotations

import collections
import email.utils
import logging
import re
import time
from datetime import datetime, timezone
from urllib.parse import urlsplit

log = logging.getLogger("yuki.diagnostics")
_WINDOW_SECONDS = 600
_MAX_EVENTS = 100
_events = collections.deque(maxlen=_MAX_EVENTS)
_http_window = collections.deque()
_status_counts = collections.Counter()
_route_counts = collections.Counter()
_latency = {"count": 0, "total_ms": 0.0, "max_ms": 0.0}
_gateway = {"disconnects": 0, "resumes": 0, "ready": 0, "last_event": None}
_task_errors = collections.Counter()
_external_errors = collections.Counter()
_startup = {"attempts": 0, "failures": 0, "state": "not_started", "last_failure": None, "next_retry_at": None}
_outage = {"down": False, "consecutive_reply_failures": 0, "reason": None, "changed_at": None}
_discord_edge_blocked_until = 0.0


def _now():
    return time.time()


def _safe_route(route):
    path = route if isinstance(route, str) else (getattr(route, "path", None) or getattr(route, "url", None) or "unknown")
    path = str(path).split("?", 1)[0]
    try:
        parsed = urlsplit(path)
        path = parsed.path or path
    except Exception:
        pass
    path = re.sub(r"/\d{15,22}(?=/|$)", "/:id", path)
    return path[:180]


def _safe_header(headers, name):
    try:
        value = headers.get(name)
        return str(value)[:160] if value is not None else None
    except Exception:
        return None


def unwrap_exception(exc):
    """Unwrap discord.py command wrappers to the actual HTTP exception."""
    seen = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        nested = getattr(exc, "original", None)
        if nested is None:
            nested = getattr(exc, "__cause__", None)
        if nested is None:
            nested = getattr(exc, "__context__", None)
        if nested is None or nested is exc:
            break
        exc = nested
    return exc


def _retry_after_seconds(value, now):
    if value is None:
        return None
    try:
        return max(0.0, float(value))
    except (TypeError, ValueError):
        try:
            parsed = email.utils.parsedate_to_datetime(str(value))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return max(0.0, parsed.timestamp() - now)
        except (TypeError, ValueError, OverflowError):
            return None


def _body_kind(exc):
    raw = getattr(exc, "text", None)
    if raw is None:
        raw = str(exc)
    sample = str(raw)[:1000].lstrip().lower()
    if sample.startswith(("<!doctype html", "<html")) or "<html" in sample[:300]:
        return "html"
    if sample.startswith(("{", "[")):
        return "json"
    return "text" if sample else "empty"


def _prune(now=None):
    now = _now() if now is None else now
    cutoff = now - _WINDOW_SECONDS
    while _http_window and _http_window[0][0] < cutoff:
        _http_window.popleft()


def record_discord_success(route, elapsed_ms):
    name = _safe_route(route)
    _status_counts["2xx"] += 1
    _route_counts[name] += 1
    _latency["count"] += 1
    _latency["total_ms"] += max(0.0, float(elapsed_ms))
    _latency["max_ms"] = max(_latency["max_ms"], float(elapsed_ms))


def record_discord_error(route, exc, elapsed_ms):
    now = _now()
    name = _safe_route(route)
    exc = unwrap_exception(exc)
    response = getattr(exc, "response", None)
    status = int(getattr(response, "status", 0) or getattr(exc, "status", 0) or 0)
    headers = getattr(response, "headers", None) or getattr(exc, "headers", {}) or {}
    scope = (_safe_header(headers, "X-RateLimit-Scope") or "unknown").lower()
    retry_after = (_safe_header(headers, "Retry-After")
                   or _safe_header(headers, "X-RateLimit-Reset-After"))
    event = {
        "at": now, "provider": "discord", "status": status or None,
        "route": name, "scope": scope, "retry_after": retry_after,
        "global": _safe_header(headers, "X-RateLimit-Global"),
        "bucket": _safe_header(headers, "X-RateLimit-Bucket"),
        "limit": _safe_header(headers, "X-RateLimit-Limit"),
        "remaining": _safe_header(headers, "X-RateLimit-Remaining"),
        "reset": _safe_header(headers, "X-RateLimit-Reset"),
        "reset_after": _safe_header(headers, "X-RateLimit-Reset-After"),
        "cf_ray": _safe_header(headers, "CF-Ray"),
        "cf_mitigated": _safe_header(headers, "CF-Mitigated"),
        "server": _safe_header(headers, "Server"),
        "content_type": _safe_header(headers, "Content-Type"),
        "body_kind": _body_kind(exc),
        "exception": type(exc).__name__,
        "elapsed_ms": round(float(elapsed_ms), 1),
    }
    cloudflare_html_429 = (
        status == 429
        and event["body_kind"] == "html"
        and (
            "cloudflare" in (event["server"] or "").lower()
            or "1015" in str(getattr(exc, "text", "")).lower()
            or "you are being rate limited" in str(exc).lower()
        )
    )
    if cloudflare_html_429:
        cooldown = _retry_after_seconds(retry_after, now)
        # Cloudflare's HTML 1015 page can outlive a normal Discord bucket.
        # If it omits Retry-After, back off for 15 minutes instead of retrying rapidly.
        cooldown = 900.0 if cooldown is None else max(30.0, cooldown)
        cooldown = min(86400.0, cooldown)
        global _discord_edge_blocked_until
        _discord_edge_blocked_until = max(_discord_edge_blocked_until, now + cooldown)
        event["edge_cooldown_seconds"] = round(cooldown, 1)
        log.error("Discord requests paused for %.0f seconds after a Cloudflare HTML 429", cooldown)
    _events.append(event)
    _status_counts[str(status or "unknown")] += 1
    _route_counts[name] += 1
    if status in (401, 403, 429):
        if not (status == 429 and scope == "shared"):
            _http_window.append((now, status, scope))
    _prune(now)
    log.error(
        "Discord REST failure status=%s route=%s scope=%s retry_after=%s global=%s "
        "bucket=%s remaining=%s cf_ray=%s cf_mitigated=%s server=%s content_type=%s "
        "body_kind=%s elapsed_ms=%.1f",
        status or "unknown", name, scope, retry_after or "unknown",
        event["global"] or "unknown", event["bucket"] or "unknown",
        event["remaining"] or "unknown", event["cf_ray"] or "none",
        event["cf_mitigated"] or "none", event["server"] or "unknown",
        event["content_type"] or "unknown", event["body_kind"], elapsed_ms,
    )


def record_external(provider, status, route, headers=None, body_kind="unknown", elapsed_ms=None):
    provider = re.sub(r"[^a-zA-Z0-9_.-]", "", str(provider))[:32] or "external"
    status = int(status or 0)
    _external_errors[f"{provider}:{status}"] += 1
    headers = headers or {}
    event = {
        "at": _now(), "provider": provider, "status": status or None,
        "route": str(route).split("?", 1)[0][:180],
        "retry_after": _safe_header(headers, "Retry-After"),
        "scope": _safe_header(headers, "X-RateLimit-Scope"),
        "cf_ray": _safe_header(headers, "CF-Ray"),
        "cf_mitigated": _safe_header(headers, "CF-Mitigated"),
        "content_type": _safe_header(headers, "Content-Type"),
        "server": _safe_header(headers, "Server"),
        "global": _safe_header(headers, "X-RateLimit-Global"),
        "bucket": _safe_header(headers, "X-RateLimit-Bucket"),
        "remaining": _safe_header(headers, "X-RateLimit-Remaining"),
        "reset_after": _safe_header(headers, "X-RateLimit-Reset-After"),
        "body_kind": str(body_kind)[:24],
        "elapsed_ms": round(float(elapsed_ms), 1) if elapsed_ms is not None else None,
    }
    _events.append(event)
    log.warning("upstream API failure provider=%s status=%s route=%s retry_after=%s "
                "cf_ray=%s body_kind=%s elapsed_ms=%s",
                provider, status, event["route"], event["retry_after"] or "unknown",
                event["cf_ray"] or "none", event["body_kind"], event["elapsed_ms"])


def record_gateway(event):
    if event in _gateway:
        _gateway[event] += 1
    _gateway["last_event"] = {"event": str(event)[:32], "at": _now()}


def record_task_error(task, *, label="background"):
    if task.cancelled():
        return
    try:
        exc = task.exception()
    except BaseException as error:
        exc = error
    if exc is None:
        return
    _task_errors[str(label)[:48]] += 1
    _events.append({"at": _now(), "provider": "task",
                    "task": str(label)[:48], "exception": type(exc).__name__})
    log.error("background task failed label=%s exception=%s",
              label, type(exc).__name__, exc_info=(type(exc), exc, exc.__traceback__))


def watch_task(task, *, label="background"):
    task.add_done_callback(lambda done: record_task_error(done, label=label))
    return task


def record_startup_attempt():
    _startup["attempts"] += 1
    _startup["state"] = "connecting"
    _startup["next_retry_at"] = None


def record_startup_failure(status, retry_delay, reason, *, blocked=False):
    now = _now()
    _startup["failures"] += 1
    _startup["state"] = "blocked" if blocked else "waiting_to_retry"
    _startup["last_failure"] = {
        "at": now, "status": int(status or 0) or None,
        "reason": str(reason)[:64],
        "retry_delay_seconds": round(float(retry_delay), 1) if retry_delay is not None else None,
    }
    _startup["next_retry_at"] = now + float(retry_delay) if retry_delay is not None else None


def record_startup_stopped():
    _startup["state"] = "stopped"
    _startup["next_retry_at"] = None


def record_startup_ready():
    _startup["state"] = "connected"
    _startup["last_failure"] = None
    _startup["next_retry_at"] = None


def record_reply_failure(reason, threshold=3):
    _outage["consecutive_reply_failures"] += 1
    if _outage["consecutive_reply_failures"] >= max(1, int(threshold)):
        return set_service_outage(True, reason)
    return False


def record_reply_success():
    _outage["consecutive_reply_failures"] = 0


def set_service_outage(down, reason=None):
    down = bool(down)
    changed = _outage["down"] != down
    _outage["down"] = down
    _outage["reason"] = (str(reason)[:100] if down and reason else None)
    if changed:
        _outage["changed_at"] = _now()
    if not down:
        _outage["consecutive_reply_failures"] = 0
    return changed


def service_outage():
    return dict(_outage)


def discord_request_cooldown():
    """Seconds remaining in a Cloudflare edge-rate-limit cooldown."""
    return max(0.0, _discord_edge_blocked_until - _now())


def snapshot():
    now = _now()
    _prune(now)
    invalid = collections.Counter(str(status) for _, status, _ in _http_window)
    by_scope = collections.Counter(scope for _, _, scope in _http_window)
    latency_count = _latency["count"]
    return {
        "window_seconds": _WINDOW_SECONDS,
        "discord_http": {
            "status_counts_since_start": dict(_status_counts),
            "invalid_request_candidates_last_10m": dict(invalid),
            "invalid_request_candidate_total_last_10m": sum(invalid.values()),
            "scope_counts_last_10m": dict(by_scope),
            "top_routes_since_start": dict(_route_counts.most_common(15)),
            "latency": {
                "samples": latency_count,
                "average_ms": round(_latency["total_ms"] / latency_count, 1) if latency_count else None,
                "max_ms": round(_latency["max_ms"], 1) if latency_count else None,
            },
        },
        "gateway": dict(_gateway),
        "discord_startup": dict(_startup),
        "service_outage": dict(_outage),
        "discord_edge_cooldown_seconds": round(discord_request_cooldown(), 1),
        "background_task_errors": dict(_task_errors),
        "upstream_errors": dict(_external_errors),
        "recent_events": list(_events)[-30:],
        "notes": [
            "Invalid-request candidates count this process only; Discord's threshold is per egress IP.",
            "Shared-scope 429s are excluded from invalid-request candidates.",
            "No message contents, prompts, tokens, OAuth secrets, or authorization headers are collected.",
        ],
    }
