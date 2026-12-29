from __future__ import annotations

import asyncio
import json
import logging
import platform
import time

import aiohttp

# discord.py uses this same default Gateway endpoint when it has no cached URL.
# This temporary client is deliberately isolated: it does not dispatch events,
# process messages, or issue REST requests. It only maintains one Gateway session.
_GATEWAY_URL = "wss://gateway.discord.gg/?v=10&encoding=json"
_CONNECT_TIMEOUT = 20.0


class _GatewayEnded(Exception):
    pass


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


async def _read_gateway(ws: aiohttp.ClientWebSocketResponse, ack: asyncio.Event,
                        logger: logging.Logger) -> None:
    async for message in ws:
        if message.type == aiohttp.WSMsgType.TEXT:
            try:
                packet = json.loads(message.data)
            except (TypeError, ValueError):
                continue
            op = packet.get("op")
            if op == 1:  # Discord requested an immediate heartbeat.
                ack.clear()
                await ws.send_json({"op": 1, "d": None})
            elif op == 11:  # Heartbeat ACK.
                ack.set()
            elif op == 7:
                raise _GatewayEnded("Gateway requested reconnect")
            elif op == 9:
                raise _GatewayEnded("Gateway rejected or invalidated the session")
            elif op == 0 and packet.get("t") == "READY":
                logger.info("Temporary Gateway presence authenticated; Yuki is online-only during REST cooldown")
        elif message.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.CLOSE):
            raise _GatewayEnded("Gateway connection closed")
        elif message.type == aiohttp.WSMsgType.ERROR:
            raise _GatewayEnded("Gateway websocket error")
    raise _GatewayEnded("Gateway websocket ended")


async def _heartbeat(ws: aiohttp.ClientWebSocketResponse, ack: asyncio.Event,
                     interval_ms: int) -> None:
    interval = max(1.0, interval_ms / 1000.0)
    while True:
        await asyncio.sleep(interval)
        if not ack.is_set():
            raise _GatewayEnded("Gateway heartbeat was not acknowledged")
        ack.clear()
        await ws.send_json({"op": 1, "d": None})


async def hold_online(token: str, duration: float, logger: logging.Logger, diagnostics) -> None:
    """Try one Gateway-only session and keep it alive for at most duration seconds.

    A single Identify is sent per invocation. Any disconnect ends this attempt;
    callers must not spin/re-identify during a Discord REST cooldown.
    """
    duration = max(0.0, float(duration))
    if duration <= 0:
        return
    deadline = time.monotonic() + duration

    timeout = aiohttp.ClientTimeout(total=None, connect=_CONNECT_TIMEOUT)
    tasks: set[asyncio.Task] = set()
    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.ws_connect(
                _GATEWAY_URL,
                heartbeat=None,
                autoping=True,
                receive_timeout=None,
                max_msg_size=4 * 1024 * 1024,
            ) as ws:
                # Gateway Hello must arrive before Identify.
                hello = await asyncio.wait_for(ws.receive_json(), timeout=_CONNECT_TIMEOUT)
                if hello.get("op") != 10:
                    raise _GatewayEnded("Gateway did not send Hello")
                interval_ms = int(hello["d"]["heartbeat_interval"])
                ack = asyncio.Event()
                ack.set()  # No heartbeat is outstanding before the first interval.
                reader = asyncio.create_task(_read_gateway(ws, ack, logger), name="yuki-gateway-presence-reader")
                heartbeats = asyncio.create_task(_heartbeat(ws, ack, interval_ms), name="yuki-gateway-presence-heartbeat")
                expiry = asyncio.create_task(
                    asyncio.sleep(max(0.0, deadline - time.monotonic())),
                    name="yuki-gateway-presence-expiry",
                )
                tasks = {reader, heartbeats, expiry}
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
                logger.info("Temporary Gateway Identify sent with automatic maintenance presence; normal bot features remain paused pending READY")
                done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    if task is not expiry:
                        exception = task.exception()
                        if exception:
                            raise exception
                for task in pending:
                    task.cancel()
                await asyncio.gather(*pending, return_exceptions=True)
                tasks.clear()
                if expiry in done:
                    logger.info("REST cooldown wait ended; closing temporary Gateway session before normal startup")
    except asyncio.CancelledError:
        raise
    except (aiohttp.ClientError, asyncio.TimeoutError, OSError, KeyError, TypeError, ValueError, _GatewayEnded) as exc:
        logger.warning("Temporary Gateway presence unavailable; normal startup will retry after cooldown (%s)", exc)
    finally:
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
