"""Lets Yuki grab images from replies and links.

Plugs into skills.py and bot.py when imported, instead of editing them.
"""
from __future__ import annotations

import asyncio
import functools
import re
import sys
from pathlib import Path
from urllib.parse import urljoin, urlparse

import discord

import skills

_LINK = re.compile(r"""https?://[^\s<>"'|]+""", re.I)
_CONVERT = re.compile(
    r"\b(convert|turn|make|save|export)\b.{0,50}\b(gif|png|jpe?g|webp)\b"
    r"|\b(to|as)\s+(?:a\s+)?gif\b|\bgif\s+(this|that|it)\b|\bgifify\b",
    re.I,
)


async def download(url: str, hops: int = 4) -> bytes:
    """Download an image link. Only public addresses are allowed, on every redirect."""
    import aiohttp

    for _ in range(hops + 1):
        skills.validate_url(url)
        connector = aiohttp.TCPConnector(resolver=skills._public_resolver(), use_dns_cache=False, force_close=True)
        timeout = aiohttp.ClientTimeout(total=20, connect=6)
        try:
            async with aiohttp.ClientSession(connector=connector, timeout=timeout) as session:
                async with session.get(url, allow_redirects=False) as r:
                    if r.status in (301, 302, 303, 307, 308) and r.headers.get("Location"):
                        url = urljoin(url, r.headers["Location"])
                        continue
                    if r.status >= 400:
                        raise ValueError("couldn't download that image link")
                    ctype = (r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
                    if not ctype.startswith("image/") or "svg" in ctype:
                        raise ValueError("that link isn't a direct image. send the image or its direct link")
                    buf = bytearray()
                    async for chunk in r.content.iter_chunked(65536):
                        buf += chunk
                        if len(buf) > skills.MAX_IMAGE_BYTES:
                            raise ValueError("that linked image is too big for me")
                    return bytes(buf)
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError):
            raise ValueError("couldn't download that image link") from None
    raise ValueError("that image link redirects too many times")


class RemoteImage:
    """An image link that behaves like a Discord attachment."""

    size = 0
    content_type = None

    def __init__(self, url: str):
        self.url = url
        name = Path(urlparse(url).path).name
        self.filename = re.sub(r"[^A-Za-z0-9_.-]+", "_", name)[-100:] or "image.png"

    async def read(self) -> bytes:
        return await download(self.url)


def linked_image(text: str, *, any_link: bool):
    """First image link in the text. any_link also accepts links with no image extension."""
    links = [u.rstrip(".,!?)]}") for u in _LINK.findall(text or "")]
    for url in links:
        try:
            if urlparse(url).path.lower().endswith(skills.IMAGE_EXTS):
                return RemoteImage(url)
        except ValueError:
            continue
    return RemoteImage(links[0]) if any_link and links else None


def message_image(message, *, any_link: bool):
    for a in message.attachments:
        if skills.is_image(a):
            return a
    content = getattr(message, "content", "") or ""
    direct = linked_image(content, any_link=False)
    if direct is not None:
        return direct
    for embed in getattr(message, "embeds", None) or []:
        for part in (embed.image, embed.thumbnail):
            url = getattr(part, "url", None)
            if url:
                return RemoteImage(url)
    return linked_image(content, any_link=any_link)


async def find_image(ctx, scan_history: bool = True):
    """Own attachment or link, then the replied-to message, then recent chat."""
    if ctx._image is not None:
        return ctx._image
    for a in ctx.attachments:
        if skills.is_image(a):
            ctx._image = a
            return a
    ctx._image = linked_image(ctx.user_text, any_link=False)
    if ctx._image is not None or ctx._image_searched:
        return ctx._image
    ctx._image_searched = True
    if ctx.reply_to_id and ctx.channel is not None:
        try:
            ref = await ctx.channel.fetch_message(ctx.reply_to_id)
            ctx._image = message_image(ref, any_link=True)
        except (discord.HTTPException, AttributeError):
            pass
    if ctx._image is None:
        ctx._image = linked_image(ctx.user_text, any_link=True)
    if ctx._image is None and scan_history and hasattr(ctx.channel, "history"):
        try:
            async for m in ctx.channel.history(limit=12):
                ctx._image = message_image(m, any_link=False)
                if ctx._image is not None:
                    break
        except (discord.HTTPException, AttributeError):
            pass
    return ctx._image


def _patch_forcing(main) -> None:
    """Make "gif this" on a reply or link go straight to the converter."""
    original = getattr(main, "forced_skill", None)
    if original is None or getattr(original, "_image_sources", False):
        return

    @functools.wraps(original)
    def forced_skill(text, sctx):
        chosen = original(text, sctx)
        if chosen in (None, "look_at_image") and sctx is not None and _CONVERT.search(text or ""):
            if sctx.reply_to_id or linked_image(text, any_link=False):
                return "convert_image"
        return chosen

    forced_skill._image_sources = True
    main.forced_skill = forced_skill


_init = skills.Ctx.__init__
_load = skills._load_image


@functools.wraps(_init)
def _ctx_init(self, *args, **kwargs):
    # bot.py runs as __main__ and is fully loaded by the time a request is made
    main = sys.modules.get("__main__")
    if main is not None:
        _patch_forcing(main)
    _init(self, *args, **kwargs)


async def _load_image(ctx):
    try:
        return await _load(ctx)
    except ValueError as e:
        return str(e)


skills.Ctx.__init__ = _ctx_init
skills.Ctx.find_image = find_image
skills._load_image = _load_image
