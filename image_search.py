"""Search for safe, direct image URLs that Yuki can post in Discord."""
from __future__ import annotations

import json
import random
import re
import time
from urllib.parse import quote_plus

import skills

_BLOCKED = re.compile(
    r"\b(porn|pornography|nsfw|nude|nudes|naked|explicit|sex(?:ual)?|erotic|"
    r"gore|gory|graphic violence|dismember\w*|decapitat\w*|corpse|"
    r"suicide|self[- ]?harm)\b",
    re.I,
)
_CAT = re.compile(r"\b(cat|cats|kitten|kittens|kitty|kitties|feline)\b", re.I)
_GIF = re.compile(r"\b(?:gif|animated)\b", re.I)


def cat_image_url(text: str) -> str:
    """Return a fresh CATAAS URL, honoring explicit GIF requests or a 45% default chance."""
    path = "/cat/gif" if _GIF.search(text or "") or random.random() < 0.45 else "/cat"
    return f"https://cataas.com{path}?yuki={time.time_ns()}"


async def _verify_image(url: str) -> bool:
    """Confirm a candidate is a publicly reachable image, following safe redirects."""
    import aiohttp
    from urllib.parse import urljoin

    target = str(url or "").strip()
    for _ in range(5):
        try:
            skills.validate_url(target)
            connector = aiohttp.TCPConnector(
                resolver=skills._public_resolver(), use_dns_cache=False, force_close=True
            )
            timeout = aiohttp.ClientTimeout(total=10, connect=5)
            async with aiohttp.ClientSession(connector=connector, timeout=timeout) as session:
                async with session.get(
                    target, allow_redirects=False, headers={"Range": "bytes=0-0"}
                ) as response:
                    if response.status in (301, 302, 303, 307, 308):
                        location = response.headers.get("Location")
                        if not location:
                            return False
                        target = urljoin(target, location)
                        continue
                    ctype = (response.headers.get("Content-Type") or "").split(";")[0].lower()
                    if response.status >= 400 or not ctype.startswith("image/") or "svg" in ctype:
                        return False
                    await response.content.read(1)
                    return True
        except (ValueError, aiohttp.ClientError, TimeoutError, OSError):
            return False
    return False


async def _commons(query: str) -> list[tuple[str, str]]:
    url = (
        "https://commons.wikimedia.org/w/api.php?action=query&generator=search"
        "&gsrnamespace=6&gsrlimit=12&prop=imageinfo&iiprop=url%7Cmime"
        "&iiurlwidth=1200&format=json&gsrsearch=" + quote_plus(query)
    )
    _final, _ctype, body = await skills.fetch_public(url, max_bytes=350_000)
    data = json.loads(body)
    pages = (data.get("query") or {}).get("pages") or {}
    out = []
    for page in pages.values():
        info = (page.get("imageinfo") or [{}])[0]
        image_url = info.get("thumburl") or info.get("url")
        mime = info.get("mime", "")
        if image_url and mime.startswith("image/") and mime != "image/svg+xml":
            out.append((page.get("title", "Image").removeprefix("File:"), image_url))
    return out


async def _provider_images(query: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    serper = __import__("os").getenv("SERPER_API_KEY", "").strip()
    brave = __import__("os").getenv("BRAVE_API_KEY", "").strip()

    if serper:
        try:
            data = await skills._api_json(
                "POST", "https://google.serper.dev/images",
                headers={"X-API-KEY": serper, "Content-Type": "application/json"},
                body={"q": query, "num": 10, "gl": "us", "hl": "en", "safe": "active"},
            )
            for item in data.get("images", []):
                url = item.get("imageUrl") or item.get("imageUrlHttps")
                if url:
                    out.append((item.get("title") or item.get("source") or "Image", url))
        except Exception:
            pass

    if not out and brave:
        try:
            data = await skills._api_json(
                "GET", "https://api.search.brave.com/res/v1/images/search",
                headers={"X-Subscription-Token": brave, "Accept": "application/json"},
                params={"q": query, "count": 10, "safesearch": "strict"},
            )
            for item in data.get("results", []):
                props = item.get("properties") or {}
                url = props.get("url") or item.get("thumbnail", {}).get("src")
                if url:
                    out.append((item.get("title") or "Image", url))
        except Exception:
            pass
    return out


@skills.skill(
    "media",
    "Find and verify a safe, direct image URL for a request to send or show a picture. Use this instead of ordinary web search when someone wants Yuki to post an image. Returns a direct image link that has been checked for reachability and image content. Cat requests always use CATAAS.",
    {"query": skills.P("string", "what the requested image should depict")},
    required=["query"],
)
async def search_images(ctx: skills.Ctx, query: str):
    q = " ".join(str(query or "").split())[:180]
    if not q:
        return "say what image you want"
    if _BLOCKED.search(q):
        return "that image request isn't something i can help find"
    if _CAT.search(q):
        return f"verified random cat image: {cat_image_url(q)}"

    limited = skills._search_limited(ctx)
    if limited:
        return limited

    candidates: list[tuple[str, str]] = []
    try:
        candidates = await _provider_images(q)
    except Exception:
        candidates = []
    try:
        candidates.extend(await _commons(q))
    except Exception:
        pass

    checked = 0
    for title, url in candidates:
        if checked >= 15:
            break
        checked += 1
        if _BLOCKED.search(title):
            continue
        if await _verify_image(url):
            return (
                "(verified direct image URL; safe-search enabled where the provider supports it)\n"
                f"title: {title[:160]}\nimage: {url}\n"
                "post the image URL directly in Discord. Do not substitute a page link or invent another URL."
            )
    return "i couldn't find a working direct image link for that request just now; don't make one up"
