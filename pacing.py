
from __future__ import annotations

import asyncio
import os
import time

GAP = float(os.getenv("SERVER_SEND_GAP_SECONDS", "2"))
_next_slot: dict = {}


async def pace(key) -> None:
    if not key or GAP <= 0:
        return
    now = time.monotonic()
    if len(_next_slot) > 5000:
        for k in [k for k, t in _next_slot.items() if t < now]:
            del _next_slot[k]
    at = max(now, _next_slot.get(key, 0.0))
    _next_slot[key] = at + GAP
    if at > now:
        await asyncio.sleep(at - now)
