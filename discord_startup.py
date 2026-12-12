"""Resilient Discord startup with conservative, server-directed retry delays."""
from __future__ import annotations

import asyncio
import email.utils
import json
import logging
import time
from datetime import datetime, timezone

import aiohttp
import discord


def _header(headers, name):
    try:
        value = headers.get(name)
        return str(value).strip() if value is not None else None
    except Exception:
        return None


def _retry_after_from_exception(exc):
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", {}) or {}
    for name in ("Retry-After", "X-RateLimit-Reset-After"):
        raw = _header(headers, name)
        if not raw:
            continue
        try:
            return max(0.0, float(raw))
        except (TypeError, ValueError):
            try:
                parsed = email.utils.parsedate_to_datetime(raw)
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=timezone.utc)
                return max(0.0, (parsed - datetime.now(timezone.utc)).total_seconds())
            except (TypeError, ValueError, OverflowError):
                pass

    raw = getattr(exc, "retry_after", None)
    try:
        if raw is not None:
            return max(0.0, float(raw))
    except (TypeError, ValueError):
        pass

    body = getattr(exc, "text", None)
    if body:
        try:
            value = json.loads(body).get("retry_after")
            if value is not None:
                return max(0.0, float(value))
        except (ValueError, TypeError, AttributeError):
            pass
    return None


def retry_delay(exc, attempt: int) -> float:
    """Use Discord's explicit delay when available; otherwise use capped backoff."""
    if getattr(exc, "status", None) == 429:
        explicit = _retry_after_from_exception(exc)
        if explicit is not None:
            # Do not retry before a server-supplied cooldown expires.
            return max(1.0, explicit)
    return min(900.0, 30.0 * (2 ** min(max(0, attempt - 1), 5)))


def is_permanent_auth_failure(exc) -> bool:
    """401/403 JSON responses usually mean a bad token or revoked application access."""
    status = getattr(exc, "status", None)
    if status not in (401, 403):
        return False
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", {}) or {}
    content_type = (_header(headers, "Content-Type") or "").lower()
    body = str(getattr(exc, "text", "") or "").lower()
    # Cloudflare edge denials are transient restrictions, not invalid credentials.
    if "text/html" in content_type or "cloudflare" in body or "error 1015" in body:
        return False
    return True


async def run(client, token: str, diagnostics, logger: logging.Logger):
    """Keep the host process alive while Discord is temporarily unavailable."""
    attempt = 0
    while True:
        diagnostics.record_startup_attempt()
        try:
            await client.start(token)
            diagnostics.record_startup_stopped()
            return
        except discord.HTTPException as exc:
            status = getattr(exc, "status", 0) or 0
            if is_permanent_auth_failure(exc):
                diagnostics.record_startup_failure(status, None, type(exc).__name__, blocked=True)
                logger.critical(
                    "Discord authentication was rejected (HTTP %s). The health/dashboard server "
                    "will remain online; fix the bot token or application access and redeploy.",
                    status,
                )
                await asyncio.Event().wait()
                return
            attempt += 1
            delay = retry_delay(exc, attempt)
            diagnostics.record_startup_failure(status, delay, type(exc).__name__)
            logger.warning(
                "Discord startup failed (HTTP %s); keeping the web service online and retrying in %.0f seconds",
                status, delay,
            )
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as exc:
            attempt += 1
            delay = retry_delay(exc, attempt)
            diagnostics.record_startup_failure(0, delay, type(exc).__name__)
            logger.warning(
                "Discord connection could not be established; keeping the web service online and retrying in %.0f seconds (%s)",
                delay, type(exc).__name__,
            )
        except Exception as exc:
            attempt += 1
            delay = retry_delay(exc, attempt)
            diagnostics.record_startup_failure(0, delay, type(exc).__name__)
            logger.exception(
                "Unexpected Discord startup failure; keeping the web service online and retrying in %.0f seconds",
                delay,
            )
        await asyncio.sleep(delay)
