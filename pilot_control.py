"""Owner-only Yuki Pilot control plane.

The browser receives an opaque HttpOnly session cookie. The shared KEYS_PAGE_TOKEN
is used only at login; it is never stored in browser storage or sent on later API calls.
Pilot mode is a short lease renewed by heartbeat, so closing/disconnecting the page
automatically restores normal bot behavior.
"""
from __future__ import annotations

import asyncio
import hmac
import json
import re
import secrets
import time
from urllib.parse import urlsplit
from pathlib import Path
from aiohttp import web
import discord

SESSIONS: dict[str, dict] = {}
ACTIVE: dict | None = None
NOTIFICATIONS: list[dict] = []
INDICATORS = {"thinking": True, "searching_web": True}
ACTIVE_INDICATORS: dict[str, tuple[str, object]] = {}
TYPING_USERS: dict[str, dict[str, dict]] = {}
LEASE_SECONDS = 20
MAX_NOTIFICATIONS = 150
MAX_BODY = 16_384
PEOPLE_CACHE: dict[int, tuple[float, list]] = {}
PEOPLE_CACHE_TTL = 300
PEOPLE_FETCH_LOCK = asyncio.Lock()


def is_active() -> bool:
    global ACTIVE
    if ACTIVE and ACTIVE.get("until", 0) <= time.monotonic():
        ACTIVE = None
    return ACTIVE is not None


def indicator_enabled(kind: str) -> bool:
    return bool(INDICATORS.get(kind, False))


def register_indicator(message: discord.Message, kind: str) -> None:
    if message is not None:
        ACTIVE_INDICATORS[str(message.id)] = (kind, message)


def unregister_indicator(message_id: int | str) -> None:
    ACTIVE_INDICATORS.pop(str(message_id), None)


async def set_indicator(kind: str, enabled: bool) -> None:
    if kind not in INDICATORS:
        raise ValueError("unknown indicator")
    INDICATORS[kind] = bool(enabled)
    if enabled:
        return
    for message_id, (active_kind, message) in list(ACTIVE_INDICATORS.items()):
        if active_kind != kind:
            continue
        ACTIVE_INDICATORS.pop(message_id, None)
        try:
            await message.delete()
        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
            pass


def record_typing(channel, user) -> None:
    if user.bot:
        return
    channel_id = str(getattr(channel, "id", ""))
    if not channel_id:
        return
    users = TYPING_USERS.setdefault(channel_id, {})
    users[str(user.id)] = {
        "id": str(user.id),
        "name": getattr(user, "display_name", getattr(user, "name", "Someone")),
        "avatar": str(user.display_avatar.url) if getattr(user, "display_avatar", None) else None,
        "at": time.monotonic(),
    }


def typing_in_channel(channel_id: str) -> list[dict]:
    now = time.monotonic()
    users = TYPING_USERS.get(str(channel_id), {})
    for uid, item in list(users.items()):
        if now - item["at"] > 9:
            users.pop(uid, None)
    if not users:
        TYPING_USERS.pop(str(channel_id), None)
        return []
    return [{"id": item["id"], "name": item["name"], "avatar": item["avatar"]}
            for item in users.values()]


def is_explicit_dm_request(content: str) -> bool:
    """Recognize a direct, positive request to DM the person who wrote the message."""
    text = content or ""
    asks_for_dm = bool(re.search(
        r"\b(dm|message|text)\s+me\b|\bsend me (?:a )?(?:dm|message|private message)\b|\bmessage me privately\b|\bhit me up in dms\b",
        text, re.I,
    ))
    rejects_dm = bool(re.search(
        r"\b(don't|do not|never|stop|can't|cannot)\b.{0,24}\b(dm|message|text)\b",
        text, re.I,
    ))
    return asks_for_dm and not rejects_dm


def notify_interaction(interaction: discord.Interaction) -> None:
    if not is_active():
        return
    user = interaction.user
    channel = interaction.channel
    guild = interaction.guild
    command = getattr(interaction, "command", None)
    name = getattr(command, "qualified_name", "application command")
    NOTIFICATIONS.append({
        "id": str(interaction.id),
        "channel_id": str(interaction.channel_id or 0),
        "guild_id": str(guild.id) if guild else None,
        "guild": guild.name if guild else "Direct Messages",
        "channel": getattr(channel, "name", "direct-message"),
        "author": {"id": str(user.id), "name": user.display_name,
                   "avatar": str(user.display_avatar.url)},
        "content": "/" + name,
        "created_at": interaction.created_at.isoformat(),
    })
    del NOTIFICATIONS[:-MAX_NOTIFICATIONS]


def notify(message: discord.Message) -> None:
    if not is_active() or message.author.bot:
        return
    NOTIFICATIONS.append({
        "id": str(message.id),
        "channel_id": str(message.channel.id),
        "guild_id": str(message.guild.id) if message.guild else None,
        "guild": message.guild.name if message.guild else "Direct Messages",
        "channel": getattr(message.channel, "name", "direct-message"),
        "author": {"id": str(message.author.id), "name": message.author.display_name,
                   "avatar": str(message.author.display_avatar.url)},
        "content": (message.content or "")[:2000],
        "created_at": message.created_at.isoformat(),
    })
    del NOTIFICATIONS[:-MAX_NOTIFICATIONS]


def setup_pilot(app: web.Application, context) -> None:
    client: discord.Client = context.client
    password = __import__("os").environ.get("KEYS_PAGE_TOKEN", "").strip()
    sessions = SESSIONS
    cookie = "yuki_pilot_session"

    def csrf_ok(request: web.Request) -> bool:
        # Render terminates TLS before forwarding to aiohttp, so compare the
        # canonical host and require HTTPS externally rather than trusting X-Forwarded-*.
        try:
            origin = urlsplit(request.headers.get("Origin", ""))
            local = request.host.split(":", 1)[0] in ("localhost", "127.0.0.1")
            return bool(origin.netloc and hmac.compare_digest(origin.netloc, request.host)
                        and origin.scheme == ("http" if local else "https"))
        except ValueError:
            return False

    def session(request: web.Request):
        token = request.cookies.get(cookie, "")
        item = sessions.get(token)
        if not item or item["expires"] <= time.monotonic():
            sessions.pop(token, None)
            return None
        return item

    def require(request: web.Request):
        item = session(request)
        if not item:
            raise web.HTTPUnauthorized(text="pilot login required")
        if request.method not in ("GET", "HEAD"):
            if not csrf_ok(request) or not hmac.compare_digest(
                request.headers.get("X-Pilot-CSRF", ""), item["csrf"]
            ):
                raise web.HTTPForbidden(text="request verification failed")
        return item

    def require_active(request: web.Request):
        item = require(request)
        token = request.cookies.get(cookie, "")
        if not is_active() or not ACTIVE or ACTIVE.get("session") != token:
            raise web.HTTPConflict(text="enter Yuki Pilot mode before sending as Yuki")
        return item

    async def page(_request):
        index = Path(__file__).parent / "web" / "pilot-ui" / "index.html"
        if not index.is_file():
            return web.Response(text="Pilot UI build is missing", status=503)
        return web.FileResponse(index, headers={
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "X-Frame-Options": "DENY",
            "Content-Security-Policy": "default-src 'none'; img-src 'self' https://cdn.discordapp.com https://media.discordapp.net; media-src 'self' https://cdn.discordapp.com https://media.discordapp.net; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; form-action 'self'; base-uri 'none'; object-src 'none'; frame-ancestors 'none'",
        })

    login_failures: dict[str, list[float]] = {}

    async def login(request):
        if not password:
            return web.json_response({"error": "KEYS_PAGE_TOKEN is not configured"}, status=503)
        ip = request.remote or "unknown"
        now = time.monotonic()
        recent = [stamp for stamp in login_failures.get(ip, []) if now - stamp < 300]
        login_failures[ip] = recent
        if len(recent) >= 10:
            return web.json_response({"error": "too many attempts; try again later"}, status=429)
        if not csrf_ok(request):
            return web.json_response({"error": "request verification failed"}, status=403)
        try:
            body = await request.json()
        except Exception:
            return web.json_response({"error": "invalid request"}, status=400)
        if not isinstance(body, dict):
            return web.json_response({"error": "invalid request"}, status=400)
        supplied = body.get("password", "")
        if not isinstance(supplied, str) or len(supplied) > 512 or not hmac.compare_digest(supplied, password):
            login_failures[ip].append(now)
            return web.json_response({"error": "incorrect password"}, status=401)
        login_failures.pop(ip, None)
        token = secrets.token_urlsafe(32)
        csrf = secrets.token_urlsafe(24)
        sessions[token] = {"csrf": csrf, "expires": time.monotonic() + 12 * 3600}
        response = web.json_response({"ok": True, "csrf": csrf})
        response.set_cookie(cookie, token, httponly=True, secure=request.host.split(":", 1)[0] not in ("localhost", "127.0.0.1"),
                            samesite="Strict", path="/pilot", max_age=12 * 3600)
        response.headers["Cache-Control"] = "no-store"
        return response

    async def logout(request):
        item = require(request)
        token = request.cookies.get(cookie, "")
        sessions.pop(token, None)
        global ACTIVE
        if ACTIVE and ACTIVE.get("session") == token:
            ACTIVE = None
        response = web.json_response({"ok": True})
        response.del_cookie(cookie, path="/pilot")
        return response

    async def status(request):
        item = require(request)
        return web.json_response({
            "csrf": item["csrf"],
            "active": is_active(),
            "lease_seconds": max(0, int(ACTIVE["until"] - time.monotonic())) if ACTIVE else 0,
            "notifications": len(NOTIFICATIONS),
            "bot_ready": client.is_ready(),
            "guild_count": len(client.guilds),
            "owned": bool(ACTIVE and ACTIVE.get("session") == request.cookies.get(cookie, "")),
        }, headers={"Cache-Control": "no-store"})

    async def start(request):
        require(request)
        global ACTIVE
        token = request.cookies.get(cookie, "")
        if is_active() and ACTIVE.get("session") != token:
            return web.json_response({"error": "another pilot session is active"}, status=409)
        NOTIFICATIONS.clear()
        ACTIVE = {"session": token, "until": time.monotonic() + LEASE_SECONDS}
        return web.json_response({"ok": True, "active": True})

    async def heartbeat(request):
        require(request)
        token = request.cookies.get(cookie, "")
        if not is_active() or ACTIVE.get("session") != token:
            return web.json_response({"active": False}, status=409)
        ACTIVE["until"] = time.monotonic() + LEASE_SECONDS
        return web.json_response({"active": True})

    async def stop(request):
        require(request)
        global ACTIVE
        token = request.cookies.get(cookie, "")
        if ACTIVE and ACTIVE.get("session") == token:
            ACTIVE = None
        return web.json_response({"active": False})

    async def guilds(request):
        require(request)
        rows = []
        for guild in client.guilds:
            me = guild.me
            rows.append({"id": str(guild.id), "name": guild.name,
                         "icon": str(guild.icon.url) if guild.icon else None,
                         "channels": sum(1 for c in guild.text_channels
                                         if me and c.permissions_for(me).view_channel)})
        return web.json_response({"guilds": rows})

    async def channels(request):
        require(request)
        gid = request.match_info["guild_id"]
        try:
            guild = client.get_guild(int(gid))
        except (ValueError, TypeError):
            guild = None
        if guild is None:
            return web.json_response({"error": "server unavailable"}, status=404)
        me = guild.me
        categories = [
            {"id": str(category.id), "name": category.name, "position": category.position}
            for category in guild.categories
            if me and category.permissions_for(me).view_channel
        ]
        rows = []
        for channel in list(guild.channels) + list(guild.threads):
            if not isinstance(channel, (discord.TextChannel, discord.Thread)):
                continue
            if me and not channel.permissions_for(me).view_channel:
                continue
            parent = getattr(channel, "parent", None) if isinstance(channel, discord.Thread) else channel
            category_id = getattr(parent, "category_id", None)
            rows.append({
                "id": str(channel.id), "name": channel.name,
                "type": "thread" if isinstance(channel, discord.Thread) else "text",
                "category_id": str(category_id) if category_id else None,
                "parent_id": str(channel.parent_id) if isinstance(channel, discord.Thread) else None,
                "position": getattr(channel, "position", 0),
            })
        rows.sort(key=lambda item: (item["position"], item["name"].casefold()))
        return web.json_response({
            "channels": rows, "categories": categories,
            "guild": {"id": str(guild.id), "name": guild.name},
        })

    async def dms(request):
        require(request)
        rows = []
        for channel in client.private_channels:
            if isinstance(channel, discord.DMChannel):
                user = channel.recipient
                rows.append({"id": str(channel.id), "name": user.display_name,
                             "avatar": str(user.display_avatar.url), "type": "dm"})
            elif isinstance(channel, discord.GroupChannel):
                rows.append({"id": str(channel.id), "name": channel.name or
                             ", ".join(u.display_name for u in channel.recipients[:3]), "type": "group"})
        return web.json_response({"dms": rows})

    async def cached_guild_members(guild):
        cached = PEOPLE_CACHE.get(guild.id)
        if cached and time.monotonic() - cached[0] < PEOPLE_CACHE_TTL:
            return cached[1]
        # Do not assume guild.members is complete: it can be empty/partial when
        # startup chunking has not finished. Fetch the complete member list via
        # Discord's member endpoint and cache it briefly for search requests.
        async with PEOPLE_FETCH_LOCK:
            cached = PEOPLE_CACHE.get(guild.id)
            if cached and time.monotonic() - cached[0] < PEOPLE_CACHE_TTL:
                return cached[1]
            members = [member async for member in guild.fetch_members(limit=None)]
            PEOPLE_CACHE[guild.id] = (time.monotonic(), members)
            return members

    async def people(request):
        require(request)
        query = request.query.get("q", "").strip().casefold()[:80]
        found = {}
        try:
            for guild in client.guilds:
                for member in await cached_guild_members(guild):
                    if member.bot or (client.user and member.id == client.user.id):
                        continue
                    name = member.display_name or member.name
                    username = member.name
                    if query and query not in name.casefold() and query not in username.casefold():
                        continue
                    row = found.setdefault(str(member.id), {
                        "id": str(member.id), "name": name, "username": username,
                        "avatar": str(member.display_avatar.url), "guilds": [],
                        "guild_ids": [], "roles_by_guild": {},
                    })
                    if guild.name not in row["guilds"] and len(row["guilds"]) < 8:
                        row["guilds"].append(guild.name)
                    guild_id = str(guild.id)
                    if guild_id not in row["guild_ids"]:
                        row["guild_ids"].append(guild_id)
                    top_role = member.top_role
                    row["roles_by_guild"][guild_id] = {
                        "name": top_role.name if top_role and top_role.name != "@everyone" else "Members",
                        "position": int(top_role.position) if top_role else 0,
                    }
        except discord.Forbidden:
            return web.json_response({
                "error": "Discord refused the member list. Enable Server Members Intent in the Developer Portal, then restart Yuki."
            }, status=403)
        except discord.HTTPException:
            return web.json_response({
                "error": "Discord could not return the server member list. Check the bot connection and Server Members Intent."
            }, status=502)
        rows = sorted(found.values(), key=lambda item: item["name"].casefold())[:1500]
        return web.json_response({"people": rows, "count": len(found)})

    async def open_dm(request):
        require(request)
        try:
            body = await request.json()
            user_id = int(body.get("user_id"))
            if user_id <= 0 or (client.user and user_id == client.user.id):
                raise ValueError
        except Exception:
            return web.json_response({"error": "invalid user"}, status=400)
        # Only allow people in a server shared with Yuki; resolve through the
        # complete cached member list, not only the gateway's partial member cache.
        member = None
        try:
            for guild in client.guilds:
                member = guild.get_member(user_id)
                if member is None:
                    cached = PEOPLE_CACHE.get(guild.id)
                    if cached and time.monotonic() - cached[0] < PEOPLE_CACHE_TTL:
                        member = next((m for m in cached[1] if m.id == user_id), None)
                if member is None:
                    try:
                        member = await guild.fetch_member(user_id)
                    except discord.NotFound:
                        continue
                if member is not None:
                    break
        except discord.Forbidden:
            return web.json_response({
                "error": "Discord refused member lookup. Enable Server Members Intent in the Developer Portal, then restart Yuki."
            }, status=403)
        if member is None:
            return web.json_response({"error": "user is not in a server shared with Yuki"}, status=404)
        try:
            channel = await member.create_dm()
        except (discord.HTTPException, discord.Forbidden):
            return web.json_response({"error": "could not open this DM"}, status=403)
        return web.json_response({"id": str(channel.id), "name": member.display_name,
                                  "avatar": str(member.display_avatar.url)})

    async def messages(request):
        require(request)
        try:
            cid = int(request.match_info["channel_id"])
            limit = min(100, max(1, int(request.query.get("limit", "60"))))
            after_raw = request.query.get("after")
            after_id = int(after_raw) if after_raw else None
            if after_id is not None and after_id <= 0:
                raise ValueError("invalid message cursor")
        except (ValueError, TypeError):
            return web.json_response({"error": "invalid channel"}, status=400)
        channel = client.get_channel(cid)
        if channel is None:
            try:
                channel = await client.fetch_channel(cid)
            except (discord.HTTPException, discord.NotFound, discord.Forbidden):
                return web.json_response({"error": "channel unavailable"}, status=404)
        if isinstance(channel, discord.TextChannel):
            perms = channel.permissions_for(channel.guild.me)
            if not perms.view_channel or not perms.read_message_history:
                return web.json_response({"error": "missing channel or history permission"}, status=403)
        elif isinstance(channel, discord.Thread):
            perms = channel.permissions_for(channel.guild.me)
            if not perms.view_channel or not perms.read_message_history:
                return web.json_response({"error": "missing thread or history permission"}, status=403)
        rows = []
        try:
            if after_id is None:
                # Discord returns newest-first by default. Reverse this page so the
                # browser receives chronological messages ending at the real latest one.
                page = [m async for m in channel.history(limit=limit)]
                page.reverse()
            else:
                # Incremental live-feed poll: only messages newer than the last ID.
                page = [m async for m in channel.history(
                    limit=limit, after=discord.Object(id=after_id), oldest_first=True
                )]
            for m in page:
                rows.append({"id": str(m.id), "content": m.content,
                             "author": {"id": str(m.author.id), "name": m.author.display_name,
                                        "avatar": str(m.author.display_avatar.url),
                                        "bot": bool(m.author.bot), "is_yuki": bool(client.user and m.author.id == client.user.id)},
                             "created_at": m.created_at.isoformat(),
                             "edited_at": m.edited_at.isoformat() if m.edited_at else None,
                             "reply_to": str(m.reference.message_id) if m.reference and m.reference.message_id else None,
                             "attachments": [{
                                 "url": a.url, "name": a.filename,
                                 "content_type": a.content_type, "size": a.size,
                             } for a in m.attachments],
                             "embeds": [{
                                 "title": e.title, "description": e.description,
                                 "url": e.url,
                                 "image": e.image.url if e.image else None,
                                 "thumbnail": e.thumbnail.url if e.thumbnail else None,
                             } for e in m.embeds],
                             "reactions": [{"emoji": str(r.emoji), "count": r.count} for r in m.reactions]})
        except (discord.HTTPException, discord.Forbidden):
            return web.json_response({"error": "could not read messages"}, status=403)
        return web.json_response({"messages": rows, "channel_id": str(cid)})

    async def send(request):
        require_active(request)
        try:
            body = await request.json()
            cid = int(body.get("channel_id"))
            content = body.get("content", "")
            reply_id = int(body["reply_to"]) if body.get("reply_to") else None
        except (ValueError, TypeError, Exception):
            return web.json_response({"error": "invalid message"}, status=400)
        if not isinstance(content, str) or not content.strip() or len(content) > 1900:
            return web.json_response({"error": "message must contain 1–1900 characters"}, status=400)
        channel = client.get_channel(cid)
        if channel is None:
            try:
                channel = await client.fetch_channel(cid)
            except (discord.HTTPException, discord.Forbidden, discord.NotFound):
                return web.json_response({"error": "channel unavailable"}, status=404)
        if isinstance(channel, (discord.TextChannel, discord.Thread)):
            perms = channel.permissions_for(channel.guild.me)
            if not perms.view_channel or not perms.send_messages:
                return web.json_response({"error": "Yuki cannot send in this channel"}, status=403)
        elif not isinstance(channel, (discord.DMChannel, discord.GroupChannel)):
            return web.json_response({"error": "unsupported conversation type"}, status=400)
        kwargs = {"allowed_mentions": discord.AllowedMentions.none()}
        if reply_id:
            try:
                ref = await channel.fetch_message(reply_id)
                kwargs["reference"] = ref
                kwargs["mention_author"] = False
            except (discord.HTTPException, discord.Forbidden):
                return web.json_response({"error": "reply target unavailable"}, status=404)
        try:
            sent = await channel.send(content.strip(), **kwargs)
        except (discord.HTTPException, discord.Forbidden):
            return web.json_response({"error": "Discord refused to send this message"}, status=403)
        return web.json_response({"ok": True, "message_id": str(sent.id)})

    feature_defaults = {
        "reactions": ("REACT_CHANCE", 0.2, "float"),
        "rival_roasts": ("ROAST_CHANCE", 0.15, "float"),
        "slang_learning": ("slang.CHECK_CHANCE", 0.12, "float"),
        "ai_reactions": ("REACT_USE_AI", True, "bool"),
    }

    def get_feature(key):
        attr, default, kind = feature_defaults[key]
        target = context
        parts = attr.split(".")
        for part in parts[:-1]:
            target = getattr(target, part)
        value = getattr(target, parts[-1], default)
        return bool(value) if kind == "bool" else float(value) > 0

    def set_feature(key, enabled):
        attr, default, kind = feature_defaults[key]
        target = context
        parts = attr.split(".")
        for part in parts[:-1]:
            target = getattr(target, part)
        setattr(target, parts[-1], bool(enabled) if kind == "bool" else (default if enabled else 0.0))

    async def features(request):
        require(request)
        return web.json_response({"features": {key: get_feature(key) for key in feature_defaults}})

    async def feature_update(request):
        require(request)
        try:
            body = await request.json()
            key, enabled = body.get("key"), body.get("enabled")
        except Exception:
            return web.json_response({"error": "invalid request"}, status=400)
        if key not in feature_defaults or type(enabled) is not bool:
            return web.json_response({"error": "unknown feature or invalid value"}, status=400)
        set_feature(key, enabled)
        return web.json_response({"ok": True, "key": key, "enabled": get_feature(key)})

    async def indicators(request):
        require(request)
        return web.json_response({"indicators": dict(INDICATORS)})

    async def indicator_update(request):
        require(request)
        try:
            body = await request.json()
            key, enabled = body.get("key"), body.get("enabled")
            if key not in INDICATORS or type(enabled) is not bool:
                return web.json_response({"error": "unknown indicator or invalid value"}, status=400)
            await set_indicator(key, enabled)
        except Exception as exc:
            return web.json_response({"error": str(exc) or "invalid indicator request"}, status=400)
        return web.json_response({"ok": True, "key": key, "enabled": INDICATORS[key]})

    async def typing_status(request):
        require(request)
        channel_id = request.query.get("channel_id", "")
        return web.json_response({"users": typing_in_channel(channel_id)})

    async def typing_start(request):
        require_active(request)
        try:
            body = await request.json()
            cid = int(body.get("channel_id"))
        except Exception:
            return web.json_response({"error": "invalid channel"}, status=400)
        channel = client.get_channel(cid)
        if channel is None:
            try:
                channel = await client.fetch_channel(cid)
            except (discord.HTTPException, discord.Forbidden, discord.NotFound):
                return web.json_response({"error": "channel unavailable"}, status=404)
        if not isinstance(channel, (discord.TextChannel, discord.Thread, discord.DMChannel, discord.GroupChannel)):
            return web.json_response({"error": "unsupported channel"}, status=400)
        try:
            await channel.trigger_typing()
        except (discord.HTTPException, discord.Forbidden):
            return web.json_response({"error": "could not send typing indicator"}, status=403)
        return web.json_response({"ok": True})

    async def diagnostics(request):
        require(request)
        stats = getattr(context, "STATS", {})
        return web.json_response({
            "ready": client.is_ready(), "latency_ms": round(client.latency * 1000) if client.latency == client.latency else None,
            "guilds": len(client.guilds), "cached_private_channels": len(client.private_channels),
            "uptime_s": max(0, int(time.time() - stats.get("started", time.time()))),
            "last_reply_s_ago": max(0, int(time.time() - stats["last_reply"])) if stats.get("last_reply") else None,
            "replies": stats.get("replies", 0), "errors": stats.get("errors", 0),
            "timeouts": stats.get("timeouts", 0), "inflight": len(getattr(context, "inflight", ())),
            "pilot_active": is_active(), "pending_notifications": len(NOTIFICATIONS),
            "sessions": len(sessions),
        })

    async def message_action(request):
        require_active(request)
        try:
            body = await request.json()
            cid, mid = int(body.get("channel_id")), int(body.get("message_id"))
            action = body.get("action")
        except Exception:
            return web.json_response({"error": "invalid request"}, status=400)
        channel = client.get_channel(cid)
        if channel is None:
            return web.json_response({"error": "channel unavailable"}, status=404)
        try:
            message = await channel.fetch_message(mid)
        except (discord.HTTPException, discord.Forbidden):
            return web.json_response({"error": "message unavailable"}, status=404)
        if action in ("edit", "delete") and (not client.user or message.author.id != client.user.id):
            return web.json_response({"error": "Yuki can only edit or delete his own messages"}, status=403)
        try:
            if action == "edit":
                content = body.get("content", "")
                if not isinstance(content, str) or not content.strip() or len(content) > 1900:
                    return web.json_response({"error": "message must contain 1–1900 characters"}, status=400)
                await message.edit(content=content.strip(), allowed_mentions=discord.AllowedMentions.none())
            elif action == "delete":
                await message.delete()
            elif action == "react":
                emoji = body.get("emoji", "")
                if not isinstance(emoji, str) or not emoji or len(emoji) > 32:
                    return web.json_response({"error": "invalid reaction"}, status=400)
                await message.add_reaction(emoji)
            else:
                return web.json_response({"error": "unknown action"}, status=400)
        except (discord.HTTPException, discord.Forbidden):
            return web.json_response({"error": "Discord refused that action"}, status=403)
        return web.json_response({"ok": True})

    async def notification_list(request):
        require(request)
        after = request.query.get("after", "")
        try:
            after_id = int(after) if after else 0
        except ValueError:
            return web.json_response({"error": "invalid notification cursor"}, status=400)
        items = [x for x in NOTIFICATIONS if int(x["id"]) > after_id]
        items.sort(key=lambda item: int(item["id"]))
        return web.json_response({"notifications": items[-80:]})

    app._client_max_size = min(app._client_max_size, MAX_BODY)
    app.router.add_static("/pilot/assets/", str(Path(__file__).parent / "web" / "pilot-ui" / "assets"), show_index=False)
    app.router.add_get("/pilot", page)
    app.router.add_post("/pilot/api/login", login)
    app.router.add_post("/pilot/api/logout", logout)
    app.router.add_get("/pilot/api/status", status)
    app.router.add_get("/pilot/api/features", features)
    app.router.add_post("/pilot/api/feature", feature_update)
    app.router.add_get("/pilot/api/indicators", indicators)
    app.router.add_post("/pilot/api/indicator", indicator_update)
    app.router.add_get("/pilot/api/typing", typing_status)
    app.router.add_post("/pilot/api/typing/start", typing_start)
    app.router.add_get("/pilot/api/diagnostics", diagnostics)
    app.router.add_post("/pilot/api/start", start)
    app.router.add_post("/pilot/api/heartbeat", heartbeat)
    app.router.add_post("/pilot/api/stop", stop)
    app.router.add_get("/pilot/api/guilds", guilds)
    app.router.add_get("/pilot/api/dms", dms)
    app.router.add_get("/pilot/api/people", people)
    app.router.add_post("/pilot/api/dms/open", open_dm)
    app.router.add_get("/pilot/api/guilds/{guild_id}/channels", channels)
    app.router.add_get("/pilot/api/channels/{channel_id}/messages", messages)
    app.router.add_post("/pilot/api/send", send)
    app.router.add_post("/pilot/api/message-action", message_action)
    app.router.add_get("/pilot/api/notifications", notification_list)


PILOT_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#090909">
<title>yuki / control pilot</title>
<style>
:root{color-scheme:dark;--bg:#090909;--panel:#111;--panel2:#171717;--line:#292929;--muted:#858585;--text:#eee;--green:#9bc7a2;--red:#d87575;--blue:#aab7c8}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:14px Inter,system-ui,-apple-system,Segoe UI,sans-serif;height:100dvh;overflow:hidden}
button,input{font:inherit}button{color:inherit;background:#191919;border:1px solid var(--line);border-radius:7px;padding:8px 11px;cursor:pointer}button:hover{border-color:#777}button:disabled{opacity:.4;cursor:default}
input{background:#0b0b0b;color:white;border:1px solid var(--line);border-radius:7px;padding:12px;outline:none}
.hidden{display:none!important}.muted{color:var(--muted)}.tiny{font-size:11px;letter-spacing:.08em;text-transform:uppercase;color:var(--muted)}
#login{height:100%;display:grid;place-items:center;padding:20px}.login-card{width:min(390px,100%);background:var(--panel);border:1px solid var(--line);padding:28px;border-radius:14px;box-shadow:0 20px 80px #000}
.login-card h1{font-weight:550;letter-spacing:-.04em}.login-card input{width:100%;margin:12px 0}.login-card button{width:100%}
#app{height:100%;display:grid;grid-template-rows:48px 1fr 25px}
.top{display:flex;align-items:center;justify-content:space-between;padding:0 14px;border-bottom:1px solid var(--line);background:#0d0d0d}
.brand{font-weight:650;letter-spacing:.04em}.brand span{color:#777;font-weight:400}.top-right{display:flex;align-items:center;gap:12px}
.pip{width:7px;height:7px;border-radius:50%;background:#777;display:inline-block;margin-right:6px}.pip.live{background:var(--green);box-shadow:0 0 9px #9bc7a255}
.layout{min-height:0;min-width:0;overflow:hidden;display:grid;grid-template-columns:64px 230px minmax(0,1fr)}
.servers{background:#0c0c0c;border-right:1px solid var(--line);padding:10px 8px;overflow:auto;display:flex;flex-direction:column;gap:8px;align-items:center}
.server{width:44px;height:44px;border-radius:15px;padding:0;display:grid;place-items:center;font-weight:650;background:#1a1a1a;overflow:hidden}.server img{width:100%;height:100%;object-fit:cover}
.side{background:#101010;border-right:1px solid var(--line);min-width:0;overflow:auto}.side-head{padding:15px;border-bottom:1px solid var(--line);font-weight:600}
.section{padding:12px 10px 5px}.section-title{font-size:10px;color:#777;letter-spacing:.12em;margin:10px 8px}.channel{width:100%;display:flex;gap:8px;align-items:center;text-align:left;background:transparent;border:0;color:#aaa;padding:8px;border-radius:5px;overflow:hidden}.channel.active,.channel:hover{background:#222;color:#fff}.channel .hash{color:#666;font-size:16px}.people-row{gap:9px}.people-avatar{width:34px;height:34px;flex:0 0 34px;padding:0;border:0;border-radius:50%;overflow:hidden;background:#292929}.people-avatar img{width:100%;height:100%;object-fit:cover}.people-name{min-width:0;flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.profile-backdrop{position:fixed;inset:0;z-index:35;background:#000b;display:grid;place-items:center;padding:18px}.profile-card{width:min(340px,100%);background:#151515;border:1px solid #444;border-radius:14px;padding:20px;text-align:center;box-shadow:0 18px 60px #000}.profile-card .profile-avatar{width:88px;height:88px;border-radius:50%;object-fit:cover;background:#292929}.profile-card h3{margin:12px 0 3px}.profile-card .profile-meta{color:#888;font-size:12px;line-height:1.5;margin:8px 0 16px}.profile-actions{display:flex;justify-content:center;gap:8px}
.chat{min-width:0;min-height:0;height:100%;overflow:hidden;display:grid;grid-template-rows:52px minmax(0,1fr) auto;background:#111}.chat-head{border-bottom:1px solid var(--line);display:flex;align-items:center;padding:0 18px;gap:10px;min-width:0}.chat-head strong{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.messages{min-height:0;min-width:0;overflow-y:auto;overflow-x:hidden;overscroll-behavior:contain;-webkit-overflow-scrolling:touch;padding:18px max(14px,3vw);display:flex;flex-direction:column;gap:2px}.empty{margin:auto;color:#666;text-align:center}
.msg{position:relative;display:flex;flex-shrink:0;gap:12px;padding:7px 8px;border-radius:6px;min-width:0;touch-action:pan-y}.msg:hover{background:#171717}.avatar{width:36px;height:36px;flex:0 0 36px;border-radius:50%;object-fit:cover;background:#292929}.msg-body{min-width:0;flex:1}.msg-meta{display:flex;align-items:baseline;gap:9px;flex-wrap:wrap}.msg-meta b{font-weight:600}.time{font-size:10px;color:#777}.msg-text{white-space:pre-wrap;overflow-wrap:anywhere;line-height:1.45;color:#ddd}.msg-actions{position:absolute;right:8px;top:-12px;display:none;background:#222;border:1px solid #333;border-radius:7px;padding:3px;z-index:2}.msg:hover .msg-actions{display:flex}.msg-actions button{padding:4px 7px;border:0;background:transparent}
.reply-preview{border-left:2px solid #888;padding:4px 8px;color:#888;font-size:12px;margin-bottom:5px}
.composer-wrap{min-width:0;padding:10px 18px 16px;border-top:1px solid #222;background:#111}.replying{font-size:12px;color:#aaa;padding:0 4px 8px}.composer{display:flex;align-items:end;gap:8px;background:#1b1b1b;border:1px solid #303030;border-radius:9px;padding:7px}.composer textarea{resize:none;max-height:140px;min-height:38px;flex:1;background:transparent;border:0;color:#fff;outline:none;padding:9px;font:inherit}
.statusbar{display:flex;align-items:center;justify-content:space-between;padding:0 12px;background:#0b0b0b;border-top:1px solid #222;color:#777;font-size:10px;letter-spacing:.05em}
#confirm{position:fixed;inset:0;background:#000b;z-index:20;display:grid;place-items:center;padding:20px}.modal{width:min(440px,100%);background:#151515;border:1px solid #444;border-radius:12px;padding:22px}.modal-actions{display:flex;justify-content:flex-end;gap:8px;margin-top:20px}
#notice{position:fixed;right:18px;top:58px;bottom:auto;z-index:15;width:min(360px,calc(100vw - 30px));max-height:min(42dvh,360px);overflow-y:auto;display:grid;align-content:start;gap:8px;pointer-events:none}#notice .toast{pointer-events:auto}.toast{background:#1b1b1b;border:1px solid #444;border-radius:9px;padding:12px;box-shadow:0 10px 40px #000}.toast[role=button]{cursor:pointer}
.panel{position:fixed;z-index:25;right:18px;top:58px;width:min(420px,calc(100vw - 28px));max-height:calc(100dvh - 90px);overflow:auto;background:#151515;border:1px solid #444;border-radius:11px;padding:16px;box-shadow:0 18px 60px #000}.panel h3{margin:4px 0 14px;font-weight:550}.switchrow{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:12px 2px;border-top:1px solid #292929}.switchrow small{display:block;color:#777;margin-top:3px}.readouts{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}.readout{background:#0b0b0b;border:1px solid #292929;border-radius:7px;padding:12px}.readout b{display:block;font-size:22px;font-variant-numeric:tabular-nums}.context{position:fixed;z-index:30;background:#181818;border:1px solid #444;border-radius:8px;padding:5px;min-width:150px;box-shadow:0 12px 35px #000}.context button{display:block;width:100%;text-align:left;border:0;background:transparent}
@media(max-width:700px){
 body{height:100dvh;overflow:hidden}
 #app{height:100dvh;min-height:0;grid-template-rows:48px minmax(0,1fr) 20px;padding-bottom:env(safe-area-inset-bottom)}
 .layout{grid-template-columns:48px minmax(0,1fr);min-height:0}
 .side{display:none}.side.mobile-open{display:block;position:absolute;z-index:8;left:48px;top:48px;bottom:20px;width:min(290px,82vw);max-height:calc(100dvh - 68px);overflow-y:auto;overscroll-behavior:contain;box-shadow:10px 0 30px #000}
 .servers{padding:8px 4px}.server{width:40px;height:40px}
 .chat{height:100%;min-height:0;grid-template-rows:48px minmax(0,1fr) auto}
 .chat-head{padding:0 9px;gap:7px}.chat-head strong{font-size:14px;flex:1}
 .messages{min-height:0;padding:9px 6px 12px;gap:1px}
 .msg{gap:9px;padding:8px 6px}.avatar{width:32px;height:32px;flex-basis:32px}
 .msg-actions{display:flex;opacity:0}.msg:active .msg-actions{opacity:1}
 .composer-wrap{padding:7px 8px max(8px,env(safe-area-inset-bottom))}
 .composer{gap:5px;padding:5px}.composer textarea{min-height:40px;max-height:100px;padding:9px 7px;font-size:16px}
 .composer button{padding:9px 10px}
 .statusbar{font-size:9px;padding:0 8px}
 .top{padding:0 8px}.brand{font-size:12px}.top-right{gap:5px}.top-right .tiny{display:none}.top-right .wide{display:none}
 #mobile-systems{display:inline-flex}
 #mobile-enter{display:inline-flex;padding:6px 9px;font-size:11px}
 #chat-sub{font-size:10px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:34vw}
 .panel{right:8px;top:54px;width:calc(100vw - 16px);max-height:calc(100dvh - 66px);padding:14px}
 #notice{right:8px;top:54px;bottom:auto;width:calc(100vw - 16px);max-height:34dvh}
}
</style>
</head>
<body>
<section id="login"><form class="login-card" id="login-form"><div class="tiny">YUKI / SECURE SYSTEM</div><h1>Control Pilot</h1><p class="muted">Enter the same password used for the API keys page.</p><input id="password" type="password" autocomplete="current-password" placeholder="pilot password" required><button>authenticate</button><p id="login-error" class="muted"></p></form></section>
<section id="app" class="hidden">
<header class="top"><div class="brand">YUKI <span>/ CONTROL PILOT</span></div><div class="top-right"><span class="tiny"><i id="pilot-pip" class="pip"></i><span id="pilot-state">AUTOMATION NORMAL</span></span><button id="systems" class="wide">flight systems</button><button id="diagnostics" class="wide">diagnostics</button><button id="enter" class="wide">enter pilot mode</button><button id="exit" class="hidden">exit pilot</button><button id="mobile-enter" class="hidden">pilot</button><button id="logout">lock</button></div></header>
<div class="layout"><nav id="servers" class="servers"></nav><aside id="side" class="side"><div id="side-head" class="side-head">Select a server</div><div id="channels"></div></aside><main class="chat"><header class="chat-head"><button id="mobile-menu" class="hidden">☰</button><button id="mobile-systems" class="hidden" title="Flight systems">⚙</button><span class="muted">#</span><strong id="chat-title">Select a conversation</strong><span class="muted" id="chat-sub"></span></header><section id="messages" class="messages"><div class="empty">Select a server, channel or DM</div></section><footer class="composer-wrap"><div id="replying" class="replying hidden"></div><form id="composer" class="composer"><textarea id="message-input" placeholder="Enter Pilot mode to send as Yuki" rows="1" disabled></textarea><button type="submit" disabled>send</button></form></footer></main></div>
<footer class="statusbar"><span id="status-left">SYSTEM READY</span><span>CONTROL LINK / ENCRYPTED SESSION</span></footer></section>
<div id="confirm" class="hidden"><div class="modal"><div class="tiny">MANUAL OVERRIDE / CONFIRMATION</div><h2>Enter Yuki Pilot?</h2><p>Yuki will stop all automatic conversational replies across servers, channels, DMs and slash commands. Incoming messages will appear here for you to handle.</p><p class="muted">Closing this page or losing its heartbeat restores normal automation.</p><div class="modal-actions"><button id="cancel-enter">cancel</button><button id="confirm-enter">yes, take control</button></div></div></div>
<div id="notice"></div><section id="profile-modal" class="profile-backdrop hidden" role="dialog" aria-modal="true" aria-label="Discord profile"><div class="profile-card" id="profile-card"></div></section><section id="control-panel" class="panel hidden"><div class="tiny">SYSTEMS / RUNTIME OVERRIDES</div><h3 id="panel-title">Flight systems</h3><div id="panel-content"></div><button id="panel-close" style="margin-top:12px">close panel</button></section><div id="context" class="context hidden"></div>
<script>
const $=id=>document.getElementById(id);let csrf="",activeChannel=null,replyTo=null,afterNotice="",heartbeat=null,noticeTimer=null,typingPoll=null,lastTypingPing=0,typingTimer=null,messagePoll=null,lastMessageId=null,messagePollBusy=false;
async function api(path,opts={}){const headers={"content-type":"application/json",...(opts.method&&opts.method!=="GET"?{"X-Pilot-CSRF":csrf}:{}),...(opts.headers||{})};const r=await fetch("/pilot/api/"+path,{...opts,headers,credentials:"same-origin",cache:"no-store"});const d=await r.json().catch(()=>({}));if(!r.ok)throw Error(d.error||"request failed ("+r.status+")");return d}
function showApp(){ $("login").classList.add("hidden");$("app").classList.remove("hidden");loadGuilds();loadDms();syncStatus(); }
$("login-form").onsubmit=async e=>{e.preventDefault();try{const r=await fetch("/pilot/api/login",{method:"POST",headers:{"content-type":"application/json"},credentials:"same-origin",body:JSON.stringify({password:$("password").value})});const d=await r.json();if(!r.ok)throw Error(d.error);csrf=d.csrf;$("password").value="";showApp()}catch(e){$("login-error").textContent=e.message}};
async function syncStatus(){try{const s=await api("status");paintStatus(s.active,s.owned)}catch(e){lockOut()}}
const featureLabels={reactions:["Random reactions","Allow occasional emoji reactions to chat"],rival_roasts:["Rival banter","Allow the configured playful rival interruptions"],slang_learning:["Slang learning","Allow Yuki to occasionally ask about unfamiliar slang"],ai_reactions:["AI-picked reactions","Use a small model call to choose reaction emojis"]};
async function openSystems(){try{const [d,ind]=await Promise.all([api("features"),api("indicators")]);$("panel-title").textContent="Flight systems";const box=$("panel-content");box.replaceChildren();const indicatorTitle=document.createElement("div");indicatorTitle.className="tiny";indicatorTitle.textContent="MESSAGE INDICATORS";box.append(indicatorTitle);const indicatorLabels={thinking:["Thinking GIF","Show the temporary thinking animation while Yuki prepares a reply"],searching_web:["Searching the web GIF","Swap to the web-search animation during web searches"]};for(const [key,on] of Object.entries(ind.indicators)){const row=document.createElement("div");row.className="switchrow";const label=document.createElement("div");label.innerHTML="<strong></strong><small></small>";label.querySelector("strong").textContent=indicatorLabels[key][0];label.querySelector("small").textContent=indicatorLabels[key][1];const btn=document.createElement("button");btn.textContent=on?"ENABLED":"DISABLED";btn.onclick=async()=>{try{await api("indicator",{method:"POST",body:JSON.stringify({key,enabled:!on})});openSystems()}catch(e){toast(e.message)}};row.append(label,btn);box.append(row)}const featureTitle=document.createElement("div");featureTitle.className="tiny";featureTitle.style.marginTop="16px";featureTitle.textContent="BOT BEHAVIOR";box.append(featureTitle);for(const [key,on] of Object.entries(d.features)){const row=document.createElement("div");row.className="switchrow";const label=document.createElement("div");label.innerHTML="<strong></strong><small></small>";label.querySelector("strong").textContent=featureLabels[key][0];label.querySelector("small").textContent=featureLabels[key][1];const btn=document.createElement("button");btn.textContent=on?"ENABLED":"DISABLED";btn.onclick=async()=>{try{await api("feature",{method:"POST",body:JSON.stringify({key,enabled:!on})});openSystems()}catch(e){toast(e.message)}};row.append(label,btn);box.append(row)}$("control-panel").classList.remove("hidden")}catch(e){toast(e.message)}}
async function openDiagnostics(){try{const d=await api("diagnostics");$("panel-title").textContent="Live diagnostics";const box=$("panel-content");box.replaceChildren();const grid=document.createElement("div");grid.className="readouts";for(const [label,value] of [["Gateway",d.ready?"ONLINE":"OFFLINE"],["Latency",d.latency_ms==null?"—":d.latency_ms+" ms"],["Servers",d.guilds],["Cached DMs",d.cached_private_channels],["Replies",d.replies],["Errors",d.errors],["Timeouts",d.timeouts],["In flight",d.inflight],["Uptime",Math.floor(d.uptime_s/3600)+"h "+Math.floor(d.uptime_s%3600/60)+"m"],["Last reply",d.last_reply_s_ago==null?"Never":d.last_reply_s_ago+"s ago"],["Pilot sessions",d.sessions],["Notifications",d.pending_notifications]]){const cell=document.createElement("div");cell.className="readout";const small=document.createElement("div");small.className="tiny";small.textContent=label;const strong=document.createElement("b");strong.textContent=value;cell.append(small,strong);grid.append(cell)}box.append(grid);$("control-panel").classList.remove("hidden")}catch(e){toast(e.message)}}
function paintStatus(on,owned=on){$("pilot-pip").classList.toggle("live",on&&owned);$("pilot-state").textContent=on?(owned?"MANUAL PILOT ACTIVE":"PILOT ACTIVE ELSEWHERE"):"AUTOMATION NORMAL";$("enter").classList.toggle("hidden",on);$("mobile-enter").classList.toggle("hidden",on);$("exit").classList.toggle("hidden",!owned);$("message-input").disabled=!owned;$("composer").querySelector("button").disabled=!owned;$("message-input").placeholder=owned?"Message as Yuki...":"Enter Pilot mode to send as Yuki"}
async function loadGuilds(){const d=await api("guilds");$("servers").replaceChildren();const home=document.createElement("button");home.className="server";home.textContent="DM";home.title="Direct messages";home.onclick=loadDms;$("servers").append(home);for(const g of d.guilds){const b=document.createElement("button");b.className="server";b.title=g.name;if(g.icon){const im=document.createElement("img");im.src=g.icon;im.alt="";b.append(im)}else b.textContent=g.name.slice(0,2).toUpperCase();b.onclick=()=>loadChannels(g);$("servers").append(b)}$("status-left").textContent=d.guilds.length+" SERVERS / "+(d.bot_ready?"BOT ONLINE":"BOT CONNECTING")}
async function loadChannels(g){$("side-head").textContent=g.name;$("channels").replaceChildren();const d=await api("guilds/"+g.id+"/channels");const buckets=new Map();for(const c of d.channels){const key=c.category_id||"__uncategorized";if(!buckets.has(key))buckets.set(key,[]);buckets.get(key).push(c)}const addChannel=c=>{const b=document.createElement("button");b.className="channel";const mark=document.createElement("span");mark.className="hash";mark.textContent=c.type==="thread"?"↳":"#";const label=document.createElement("span");label.textContent=c.name;b.append(mark,label);b.onclick=()=>openChannel(c.id,c.name);$("channels").append(b)};const addGroup=(name,items)=>{const head=document.createElement("button");head.className="channel-category";head.textContent="⌄  "+name;head.style.cssText="width:100%;text-align:left;background:transparent;border:0;color:#888;padding:12px 8px 5px;font-size:10px;letter-spacing:.1em;text-transform:uppercase";const group=document.createElement("div");for(const c of items)addChannel(c);const nodes=[...$("channels").children].slice(-items.length);nodes.forEach(n=>group.append(n));head.onclick=()=>{const hidden=group.classList.toggle("hidden");head.textContent=(hidden?"›  ":"⌄  ")+name};$("channels").append(head,group)};for(const cat of (d.categories||[]).sort((a,b)=>a.position-b.position)){const items=buckets.get(cat.id)||[];if(items.length)addGroup(cat.name,items);buckets.delete(cat.id)}const loose=buckets.get("__uncategorized")||[];if(loose.length)addGroup("Text channels",loose);if(innerWidth<=700)$("side").classList.add("mobile-open")}
async function loadDms(){const d=await api("dms");$("side-head").textContent="Direct Messages";const box=$("channels");box.replaceChildren();const recent=document.createElement("div");recent.className="section-title";recent.textContent="RECENT CONVERSATIONS";box.append(recent);for(const x of d.dms){const b=document.createElement("button");b.className="channel";b.textContent="●  "+x.name;b.onclick=()=>openChannel(x.id,x.name);box.append(b)}const peopleTitle=document.createElement("div");peopleTitle.className="section-title";peopleTitle.textContent="SERVER MEMBERS";box.append(peopleTitle);const search=document.createElement("input");search.id="people-search";search.placeholder="Search people…";search.setAttribute("aria-label","Search server members");search.style.cssText="width:calc(100% - 16px);margin:4px 8px 8px;padding:9px";box.append(search);const list=document.createElement("div");list.id="people-list";box.append(list);let timer=null;search.oninput=()=>{clearTimeout(timer);timer=setTimeout(()=>loadPeople(search.value),220)};loadPeople("")}
async function loadPeople(query){const list=$("people-list");if(!list)return;try{const d=await api("people"+(query?"?q="+encodeURIComponent(query):""));list.replaceChildren();for(const p of d.people){const row=document.createElement("div");row.className="channel people-row";const avatar=document.createElement("button");avatar.className="people-avatar";avatar.type="button";avatar.title="View "+p.name+"'s profile";const img=document.createElement("img");img.src=p.avatar||"";img.alt="";img.onerror=()=>{img.removeAttribute("src")};avatar.append(img);avatar.onclick=e=>{e.stopPropagation();showProfile(p)};const name=document.createElement("button");name.type="button";name.className="people-name";name.style.cssText="background:transparent;border:0;padding:7px 0;text-align:left";name.textContent=p.name+(p.guilds?.length?" · "+p.guilds[0]:"");name.title="@"+p.username+" · "+(p.guilds||[]).join(", ");name.onclick=()=>openDm(p.id,p.name);row.append(avatar,name);list.append(row)}if(!d.people.length){const empty=document.createElement("div");empty.className="muted";empty.style.cssText="padding:8px 12px;font-size:12px";empty.textContent=query?"No matching members":"No members returned. If Yuki is in servers, check Server Members Intent in the Discord Developer Portal.";list.append(empty)}}catch(e){list.replaceChildren();const empty=document.createElement("div");empty.className="muted";empty.style.cssText="padding:8px 12px;font-size:12px";empty.textContent=e.message;list.append(empty)}}
function showProfile(p){const card=$("profile-card");card.replaceChildren();const img=document.createElement("img");img.className="profile-avatar";img.src=p.avatar||"";img.alt="";const title=document.createElement("h3");title.textContent=p.name;const user=document.createElement("div");user.className="muted";user.textContent="@"+p.username;const meta=document.createElement("div");meta.className="profile-meta";meta.textContent="Shared servers: "+((p.guilds||[]).join(", ")||"Unknown");const actions=document.createElement("div");actions.className="profile-actions";const message=document.createElement("button");message.textContent="Message";message.onclick=()=>{$("profile-modal").classList.add("hidden");openDm(p.id,p.name)};const close=document.createElement("button");close.textContent="Close";close.onclick=()=>$("profile-modal").classList.add("hidden");actions.append(message,close);card.append(img,title,user,meta,actions);$("profile-modal").classList.remove("hidden")}
$("profile-modal").onclick=e=>{if(e.target===$("profile-modal"))$("profile-modal").classList.add("hidden")};
async function openDm(userId,name){try{const d=await api("dms/open",{method:"POST",body:JSON.stringify({user_id:userId})});await openChannel(d.id,d.name||name);loadDms()}catch(e){toast(e.message)}}
async function openChannel(id,name){activeChannel=String(id);const selected=activeChannel;stopTypingPoll();stopMessagePoll();lastMessageId=null;replyTo=null;$("replying").classList.add("hidden");$("chat-title").textContent=name;$("chat-sub").textContent="";$("messages").replaceChildren();if(innerWidth<=700)$("side").classList.remove("mobile-open");try{const d=await api("channels/"+selected+"/messages?limit=60");if(selected!==activeChannel)return;for(const m of d.messages){renderMessage(m);lastMessageId=m.id}requestAnimationFrame(scrollMessagesToBottom);startTypingPoll(selected);startMessagePoll(selected)}catch(e){if(selected===activeChannel)toast("Couldn't load Discord history: "+e.message)}}
function stopMessagePoll(){if(messagePoll)clearInterval(messagePoll);messagePoll=null;messagePollBusy=false}
function startMessagePoll(channelId){stopMessagePoll();const poll=async()=>{if(activeChannel!==channelId||messagePollBusy)return;messagePollBusy=true;try{const query=lastMessageId?"&after="+encodeURIComponent(lastMessageId):"";const d=await api("channels/"+channelId+"/messages?limit=100"+query);if(activeChannel!==channelId)return;for(const m of d.messages){if(m.id===lastMessageId)continue;if($("messages").querySelector('[data-id="'+CSS.escape(m.id)+'"]'))continue;renderMessage(m);lastMessageId=m.id}}catch(e){console.warn("Pilot live feed:",e)}finally{messagePollBusy=false}};messagePoll=setInterval(poll,2200)}
function scrollMessagesToBottom(){const box=$("messages");box.scrollTop=box.scrollHeight}
function startTypingPoll(channelId){stopTypingPoll();const poll=async()=>{if(activeChannel!==channelId)return;try{const d=await api("typing?channel_id="+encodeURIComponent(channelId));const names=d.users.map(x=>x.name);$("chat-sub").textContent=names.length?names.join(", ")+(names.length===1?" is typing…":" are typing…"):""}catch{} };poll();typingPoll=setInterval(poll,1800)}
function stopTypingPoll(){if(typingPoll)clearInterval(typingPoll);typingPoll=null;$("chat-sub").textContent=""}
function renderMessage(m){
 const el=document.createElement("article");el.className="msg";el.dataset.id=m.id;
 const av=document.createElement("img");av.className="avatar";av.src=m.author.avatar||"";av.alt="";av.onerror=()=>{av.removeAttribute("src");av.style.background="#343434"};
 const body=document.createElement("div");body.className="msg-body";
 if(m.reply_to){const rp=document.createElement("div");rp.className="reply-preview";rp.textContent="↪ reply to message "+m.reply_to;body.append(rp)}
 const meta=document.createElement("div");meta.className="msg-meta";
 const name=document.createElement("b");name.textContent=m.author.name;
 const time=document.createElement("span");time.className="time";time.textContent=new Date(m.created_at).toLocaleString();meta.append(name,time);
 const txt=document.createElement("div");txt.className="msg-text";txt.textContent=m.content||"";body.append(meta,txt);
 for(const a of (m.attachments||[])){const mediaType=a.content_type||"";if(mediaType.startsWith("image/")){const image=document.createElement("img");image.src=a.url;image.alt=a.name;image.loading="lazy";image.style.cssText="display:block;max-width:min(100%,420px);max-height:320px;object-fit:contain;border-radius:7px;margin-top:8px";image.onclick=()=>window.open(a.url,"_blank","noopener");body.append(image)}else if(mediaType.startsWith("video/")){const video=document.createElement("video");video.src=a.url;video.controls=true;video.style.cssText="display:block;max-width:min(100%,420px);max-height:320px;margin-top:8px";body.append(video)}else{const link=document.createElement("a");link.href=a.url;link.target="_blank";link.rel="noopener noreferrer";link.textContent="📎 "+a.name;link.style.cssText="display:block;color:#aaa;margin-top:5px";body.append(link)}}
 for(const e of (m.embeds||[])){const card=document.createElement("div");card.style.cssText="border-left:3px solid #666;background:#191919;padding:10px 12px;margin-top:8px;max-width:520px;border-radius:4px";if(e.title){const t=document.createElement("strong");t.textContent=e.title;card.append(t)}if(e.description){const d=document.createElement("div");d.textContent=e.description;d.style.marginTop="5px";card.append(d)}const imageUrl=e.image||e.thumbnail;if(imageUrl){const im=document.createElement("img");im.src=imageUrl;im.alt="";im.loading="lazy";im.style.cssText="display:block;max-width:100%;max-height:260px;object-fit:contain;margin-top:8px";card.append(im)}if(safeHttp(e.url)){const l=document.createElement("a");l.href=safeHttp(e.url);l.target="_blank";l.rel="noopener noreferrer";l.textContent="Open link";l.style.cssText="display:block;color:#aaa;margin-top:6px";card.append(l)}body.append(card)}
 if((m.reactions||[]).length){const reacts=document.createElement("div");reacts.style.marginTop="7px";for(const r of m.reactions){const b=document.createElement("button");b.textContent=r.emoji+" "+r.count;b.style.padding="3px 7px";b.onclick=()=>runMessageAction(m,"react",null,r.emoji);reacts.append(b)}body.append(reacts)}
 el.append(av,body);
 const actions=document.createElement("div");actions.className="msg-actions";
 for(const [label,fn] of [["↩",()=>setReply(m.id,m.author.name,m.content)],["⋯",()=>showContext(el,m)]]){const b=document.createElement("button");b.textContent=label;b.onclick=fn;actions.append(b)}
 el.append(actions);
 let sx=0,sy=0,longPress=null,didLong=false;
 el.addEventListener("touchstart",e=>{sx=e.touches[0].clientX;sy=e.touches[0].clientY;didLong=false;longPress=setTimeout(()=>{didLong=true;showContext(el,m)},550)},{passive:true});
 el.addEventListener("touchmove",e=>{if(Math.abs(e.touches[0].clientX-sx)>12||Math.abs(e.touches[0].clientY-sy)>12)clearTimeout(longPress)},{passive:true});
 el.addEventListener("touchend",e=>{clearTimeout(longPress);const dx=e.changedTouches[0].clientX-sx,dy=e.changedTouches[0].clientY-sy;if(!didLong&&dx< -65&&Math.abs(dy)<45)setReply(m.id,m.author.name,m.content)});
 el.addEventListener("contextmenu",e=>{e.preventDefault();showContext(el,m)});
 $("messages").append(el);
 const nearBottom=$("messages").scrollHeight-$("messages").scrollTop-$("messages").clientHeight<180;
 if(nearBottom)requestAnimationFrame(scrollMessagesToBottom);
}
function safeHttp(url){try{const parsed=new URL(url,location.origin);return parsed.protocol==="https:"||parsed.protocol==="http:"?parsed.href:null}catch{return null}}
async function runMessageAction(m,action,content,emoji){try{await api("message-action",{method:"POST",body:JSON.stringify({channel_id:activeChannel,message_id:m.id,action,content,emoji})});await openChannel(activeChannel,$("chat-title").textContent)}catch(e){toast(e.message)}}

function setReply(id,name,content){replyTo=id;$("replying").textContent="Replying to "+name+": "+(content||"").slice(0,100)+"  ×";$("replying").classList.remove("hidden");$("replying").onclick=()=>{replyTo=null;$("replying").classList.add("hidden")};$("message-input").focus()}
let contextOpenedAt=0;
function showContext(el,m){
 contextOpenedAt=Date.now();const c=$("context");c.replaceChildren();
 const actions=[["Reply",()=>setReply(m.id,m.author.name,m.content)],["Add reaction · 💀",()=>runMessageAction(m,"react",null,"💀")],["Add reaction · 😂",()=>runMessageAction(m,"react",null,"😂")],["Add reaction · 👍",()=>runMessageAction(m,"react",null,"👍")],["Copy text",()=>navigator.clipboard.writeText(m.content||"")],["Exit Yuki Pilot",()=>stopPilot()]];
 if(m.author.is_yuki){actions.splice(4,0,["Edit message",async()=>{const value=prompt("Edit Yuki's message",m.content||"");if(value!==null)await runMessageAction(m,"edit",value)}],["Delete message",()=>{if(window.confirm("Delete this Yuki message?"))runMessageAction(m,"delete")}])}
 actions.push(["Close",()=>c.classList.add("hidden")]);
 for(const [label,fn] of actions){const b=document.createElement("button");b.textContent=label;b.onclick=()=>{fn();c.classList.add("hidden")};c.append(b)}
 const r=el.getBoundingClientRect();c.style.left=Math.min(r.left,innerWidth-175)+"px";c.style.top=Math.min(r.bottom,innerHeight-220)+"px";c.classList.remove("hidden")
}
document.addEventListener("click",e=>{if(Date.now()-contextOpenedAt<700)return;if(!$("context").contains(e.target))$("context").classList.add("hidden")});
$("composer").onsubmit=async e=>{e.preventDefault();if(!activeChannel)return;const input=$("message-input"),content=input.value.trim();if(!content)return;input.value="";try{await api("send",{method:"POST",body:JSON.stringify({channel_id:activeChannel,content,reply_to:replyTo})});replyTo=null;$("replying").classList.add("hidden");await openChannel(activeChannel,$("chat-title").textContent)}catch(e){toast(e.message)}};
$("message-input").addEventListener("input",()=>{if(!activeChannel||$("message-input").disabled)return;clearTimeout(typingTimer);typingTimer=setTimeout(async()=>{const now=Date.now();if(now-lastTypingPing<6500)return;lastTypingPing=now;try{await api("typing/start",{method:"POST",body:JSON.stringify({channel_id:activeChannel})})}catch{}},350)});
$("message-input").addEventListener("keydown",e=>{if(e.key==="Enter"&&!e.shiftKey){e.preventDefault();$("composer").requestSubmit()}});
$("systems").onclick=openSystems;$("diagnostics").onclick=openDiagnostics;$("panel-close").onclick=()=>$("control-panel").classList.add("hidden");$("enter").onclick=()=>$("confirm").classList.remove("hidden");$("mobile-enter").onclick=()=>$("confirm").classList.remove("hidden");$("cancel-enter").onclick=()=>$("confirm").classList.add("hidden");
$("confirm-enter").onclick=async()=>{try{await api("start",{method:"POST",body:"{}"});$("confirm").classList.add("hidden");paintStatus(true,true);heartbeat=setInterval(async()=>{try{await api("heartbeat",{method:"POST",body:"{}"});await pollNotices()}catch(e){stopHeartbeat();paintStatus(false);toast("Pilot lease ended; automation restored")}},5000);await pollNotices()}catch(e){toast(e.message)}};
async function stopPilot(){stopHeartbeat();try{await api("stop",{method:"POST",body:"{}"})}catch(e){}paintStatus(false)}
function stopHeartbeat(){if(heartbeat)clearInterval(heartbeat);heartbeat=null}
$("exit").onclick=stopPilot;window.addEventListener("pagehide",()=>{if(heartbeat){fetch("/pilot/api/stop",{method:"POST",headers:{"content-type":"application/json","X-Pilot-CSRF":csrf},body:"{}",credentials:"same-origin",keepalive:true})}});
async function pollNotices(){const d=await api("notifications"+(afterNotice?"?after="+encodeURIComponent(afterNotice):""));for(const n of d.notifications){afterNotice=n.id;toast(n.author.name+" · "+n.guild+" / #"+n.channel+": "+n.content.slice(0,130),()=>openChannel(n.channel_id,n.channel))}}
function toast(text,action){const n=document.createElement("div");n.className="toast";n.textContent=text;if(action){n.setAttribute("role","button");n.tabIndex=0;n.onclick=action;n.onkeydown=e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();action()}}}$("notice").prepend(n);setTimeout(()=>n.remove(),9000)}
function lockOut(){$("app").classList.add("hidden");$("login").classList.remove("hidden");stopHeartbeat()}
$("logout").onclick=async()=>{try{await api("logout",{method:"POST",body:"{}"})}catch(e){}lockOut()};
$("mobile-menu").onclick=()=>$("side").classList.toggle("mobile-open");
$("mobile-systems").onclick=openSystems;
window.addEventListener("resize",()=>{$("mobile-menu").classList.toggle("hidden",innerWidth>700);$("mobile-systems").classList.toggle("hidden",innerWidth>700)});
$("mobile-menu").classList.toggle("hidden",innerWidth>700);$("mobile-systems").classList.toggle("hidden",innerWidth>700);
</script></body></html>"""
