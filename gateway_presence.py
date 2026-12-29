from __future__ import annotations

import asyncio
import json
import logging
import platform
import random
import time
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from dataclasses import dataclass
from typing import Optional

import aiohttp

# This temporary client is deliberately isolated: it does not dispatch events,
# process messages, or issue REST requests. It only maintains a Gateway session.
_GATEWAY_URL = "wss://gateway.discord.gg/?v=10&encoding=json"
_CONNECT_TIMEOUT = 20.0
_MAX_RECONNECT_DELAY = 15.0


class _GatewayEnded(Exception):
    def __init__(self, reason: str, *, resumable: bool = True,
                 reset_session: bool = False):
        super().__init__(reason)
        self.resumable = resumable
        self.reset_session = reset_session


@dataclass
class _GatewaySession:
    session_id: Optional[str] = None
    resume_url: Optional[str] = None
    sequence: Optional[int] = None
    identify_sent: bool = False
    reidentify_used: bool = False

    @property
    def can_resume(self) -> bool:
        return bool(self.session_id and self.resume_url and self.sequence is not None)

    def websocket_url(self) -> str:
        base = self.resume_url if self.can_resume else _GATEWAY_URL
        parsed = urlsplit(base)
        query = dict(parse_qsl(parsed.query, keep_blank_values=True))
        query.setdefault("v", "10")
        query.setdefault("encoding", "json")
        return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, urlencode(query), parsed.fragment))


def _resume_payload(token: str, state: _GatewaySession) -> dict:
    if not state.can_resume:
        raise ValueError("A READY session with a sequence is required to resume")
    return {
        "op": 6,
        "d": {
            "token": token,
            "session_id": state.session_id,
            "seq": state.sequence,
        },
    }


def presence_payload(diagnostics) -> dict:
    """Mirror bot.py's automatic maintenance presence for Gateway-only mode."""
    outage = diagnostics.service_outage()
    edge_cooldown = diagnostics.discord_request_cooldown()
    maintenance = bool(outage.get("down")) or edge_cooldown > 0
    return {
        "status": "dnd" if maintenance else "online",
        "since": None,
        "activities": [{"name": "Under maintenance", "type": 0}] if maintenance else [],
        "afk": False,
    }


def _record_dispatch(packet: dict, state: _GatewaySession,
                     logger: logging.Logger) -> None:
    sequence = packet.get("s")
    if sequence is not None:
        state.sequence = sequence

    event = packet.get("t")
    data = packet.get("d") or {}
    if event == "READY":
        state.session_id = data.get("session_id")
        state.resume_url = data.get("resume_gateway_url")
        logger.info(
            "Temporary Gateway session READY; Yuki is online-only during REST cooldown"
        )
    elif event == "RESUMED":
        logger.info("Temporary Gateway session successfully resumed")


async def _read_gateway(ws: aiohttp.ClientWebSocketResponse, ack: asyncio.Event,
                        logger: logging.Logger, state: _GatewaySession) -> None:
    async for message in ws:
        if message.type == aiohttp.WSMsgType.TEXT:
            try:
                packet = json.loads(message.data)
            except (TypeError, ValueError):
                continue
            op = packet.get("op")
            if op == 1:  # Discord requested an immediate heartbeat.
                ack.clear()
                await ws.send_json({"op": 1, "d": state.sequence})
            elif op == 11:  # Heartbeat ACK.
                ack.set()
            elif op == 7:
                raise _GatewayEnded("Gateway requested reconnect", resumable=True)
            elif op == 9:
                resumable = packet.get("d") is True
                raise _GatewayEnded(
                    "Gateway invalidated the session",
                    resumable=resumable,
                    reset_session=not resumable,
                )
            elif op == 0:
                _record_dispatch(packet, state, logger)
        elif message.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.CLOSE):
            code = message.data if isinstance(message.data, int) else getattr(ws, "close_code", None)
            if code in (4006, 4007, 4009):
                raise _GatewayEnded(
                    f"Gateway closed the session with code {code}",
                    resumable=False,
                    reset_session=True,
                )
            if code in (4004, 4010, 4011, 4012, 4013, 4014):
                raise _GatewayEnded(
                    f"Gateway rejected the connection with code {code}",
                    resumable=False,
                )
            raise _GatewayEnded(f"Gateway connection closed (code {code})", resumable=True)
        elif message.type == aiohttp.WSMsgType.ERROR:
            raise _GatewayEnded("Gateway websocket error", resumable=True)
    raise _GatewayEnded("Gateway websocket ended", resumable=True)


async def _heartbeat(ws: aiohttp.ClientWebSocketResponse, ack: asyncio.Event,
                     interval_ms: int, state: _GatewaySession) -> None:
    interval = max(1.0, interval_ms / 1000.0)
    # Discord recommends randomizing the first heartbeat after Hello.
    await asyncio.sleep(random.random() * interval)
    while True:
        if not ack.is_set():
            raise _GatewayEnded("Gateway heartbeat was not acknowledged", resumable=True)
        ack.clear()
        await ws.send_json({"op": 1, "d": state.sequence})
        await asyncio.sleep(interval)


async def _run_gateway_connection(session: aiohttp.ClientSession, token: str,
                                  logger: logging.Logger, diagnostics,
                                  state: _GatewaySession, deadline: float) -> None:
    async with session.ws_connect(
        state.websocket_url(),
        heartbeat=None,
        autoping=True,
        receive_timeout=None,
        max_msg_size=4 * 1024 * 1024,
    ) as ws:
        # Gateway Hello must arrive before Identify or Resume.
        hello = await asyncio.wait_for(ws.receive_json(), timeout=_CONNECT_TIMEOUT)
        if hello.get("op") != 10:
            raise _GatewayEnded("Gateway did not send Hello", resumable=False)
        interval_ms = int(hello["d"]["heartbeat_interval"])
        ack = asyncio.Event()
        ack.set()  # No heartbeat is outstanding before the first interval.

        reader = asyncio.create_task(
            _read_gateway(ws, ack, logger, state),
            name="yuki-gateway-presence-reader",
        )
        heartbeats = asyncio.create_task(
            _heartbeat(ws, ack, interval_ms, state),
            name="yuki-gateway-presence-heartbeat",
        )
        expiry = asyncio.create_task(
            asyncio.sleep(max(0.0, deadline - time.monotonic())),
            name="yuki-gateway-presence-expiry",
        )
        tasks = {reader, heartbeats, expiry}
        try:
            if state.can_resume:
                await ws.send_json(_resume_payload(token, state))
                logger.info(
                    "Temporary Gateway Resume sent; preserving Yuki's online-only presence"
                )
            else:
                if state.identify_sent:
                    raise _GatewayEnded(
                        "Gateway disconnected before a resumable READY session was established",
                        resumable=False,
                    )
                state.identify_sent = True
                await ws.send_json({
                    "op": 2,
                    "d": {
                        "token": token,
                        "intents": 0,
                        "properties": {
                            "os": platform.system().lower(),
                            "browser": "discord.py",
                            "device": "discord.py",
                        },
                        "presence": presence_payload(diagnostics),
                    },
                })
                logger.info(
                    "Temporary Gateway Identify sent with automatic maintenance presence; "
                    "normal bot features remain paused"
                )

            done, pending = await asyncio.wait(
                tasks, return_when=asyncio.FIRST_COMPLETED
            )
            if expiry in done:
                logger.info(
                    "REST cooldown wait ended; closing temporary Gateway session "
                    "before normal startup"
                )
                return
            for task in done:
                exception = task.exception()
                if exception:
                    raise exception
            raise _GatewayEnded("Gateway task ended unexpectedly", resumable=True)
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)


async def hold_online(token: str, duration: float, logger: logging.Logger,
                      diagnostics) -> None:
    """Maintain a Gateway-only presence, resuming the same session after reconnects.

    The bot never processes messages or makes REST requests in this mode. A
    reconnect resumes the established session using its session ID and latest
    dispatch sequence. A fresh Identify is only allowed after Discord explicitly
    invalidates that session, and at most once after the initial Identify.
    """
    duration = max(0.0, float(duration))
    if duration <= 0:
        return
    deadline = time.monotonic() + duration
    timeout = aiohttp.ClientTimeout(total=None, connect=_CONNECT_TIMEOUT)
    state = _GatewaySession()
    reconnect_delay = 1.0

    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            while time.monotonic() < deadline:
                try:
                    await _run_gateway_connection(
                        session, token, logger, diagnostics, state, deadline
                    )
                    return
                except asyncio.CancelledError:
                    raise
                except _GatewayEnded as exc:
                    logger.warning("Temporary Gateway session ended (%s)", exc)
                    if exc.reset_session:
                        if not state.reidentify_used:
                            state.session_id = None
                            state.resume_url = None
                            state.sequence = None
                            state.reidentify_used = True
                            state.identify_sent = False
                        else:
                            logger.error(
                                "Gateway invalidated a second session; stopping to avoid "
                                "repeated Identify attempts during the REST cooldown"
                            )
                            return
                    elif not exc.resumable or not state.can_resume:
                        return
                except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as exc:
                    logger.warning("Temporary Gateway transport failed (%s)", exc)
                    # Before the first Identify, retrying a failed socket/Hello
                    # is safe. After Identify, require a READY session so we
                    # never send duplicate Identify packets on a flaky link.
                    if not state.can_resume and state.identify_sent:
                        return

                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return
                delay = min(reconnect_delay, _MAX_RECONNECT_DELAY, remaining)
                await asyncio.sleep(delay)
                reconnect_delay = min(reconnect_delay * 2, _MAX_RECONNECT_DELAY)
    except asyncio.CancelledError:
        raise
    except (aiohttp.ClientError, asyncio.TimeoutError, OSError, KeyError,
            TypeError, ValueError) as exc:
        logger.warning(
            "Temporary Gateway presence unavailable; normal startup will retry "
            "after cooldown (%s)",
            exc,
        )
