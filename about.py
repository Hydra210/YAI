
from __future__ import annotations

VERSION = "1.25.7"
VERSION_DATE = "2027-01-01"
VERSION_NOTE = "instant CATAAS cat replies with animated GIFs"

CHANGELOG = [
    {"version": "1.25.7", "date": "2027-01-02", "title": "animated cat GIFs",
     "changes": [
         "ordinary cat requests now have a 45% chance of returning an animated CATAAS GIF.",
         "explicit requests for a cat GIF always use CATAAS /cat/gif, while regular cat requests use /cat.",
         "both image and GIF URLs receive a unique cache-busting value."
     ]},
    {"version": "1.25.6", "date": "2027-01-01", "title": "faster cat image replies",
     "changes": [
         "cat and kitten image requests now bypass memory gathering, model reasoning, and tool orchestration, returning the CATAAS image URL directly.",
         "each CATAAS URL includes a unique cache-busting value so Discord is less likely to reuse an earlier cat preview."
     ]},
    {"version": "1.25.5", "date": "2027-01-01", "title": "image links and CATAAS cats",
     "changes": [
         "when someone asks Yuki to send or show an image, he uses a dedicated image-search tool that returns a verified direct image URL instead of guessing or posting a webpage link.",
         "image search uses safe-search settings where supported, rejects disallowed sexual or graphic-gore requests, and checks that the selected URL is reachable and serves an image.",
         "all cat and kitten image requests use https://cataas.com/cat, which returns a random cat image."
     ]},
    {"version": "1.25.4", "date": "2026-12-12", "title": "automatic outage detection",
     "changes": [
         "three consecutive full conversational reply failures automatically put Yuki into Do Not Disturb with a visible maintenance status.",
         "people who DM him or use /yuki while he is down receive a clear maintenance notice instead of a failed or silent response.",
         "a lightweight provider health check runs periodically and restores his normal presence after the reply service recovers; isolated errors do not trigger outage mode."
     ]},
    {"version": "1.25.3", "date": "2026-12-12", "title": "resilient Discord startup",
     "changes": [
         "the health server and dashboard now start before Discord authentication, so a temporary Discord or Cloudflare restriction no longer makes Render report the web service as down.",
         "Discord startup retries use the server-provided Retry-After delay when available and conservative exponential backoff otherwise; the bot does not repeatedly hammer Discord during a cooldown.",
         "invalid-token and application-access failures are surfaced as blocked startup state while the health/dashboard service stays online; /diagnostics.json reports attempts, last failure and next retry."
     ]},
    {"version": "1.25.2", "date": "2026-12-12", "title": "centralized runtime diagnostics",
     "changes": [
         "centralized diagnostics now capture Discord REST failures, status codes, route buckets, rate-limit scope and retry headers, Cloudflare Ray IDs, response type and request latency.",
         "a rolling ten-minute counter tracks likely invalid-request responses, excluding shared-scope 429s; the report explains that counts cover this Render process, not every service sharing its egress IP.",
         "gateway reconnects, background task failures, dashboard OAuth API failures and upstream transport errors are tracked in one private diagnostics report at /diagnostics.json, protected by the existing keys-page access token.",
         "diagnostics never collect message contents, prompts, bot tokens, OAuth credentials or authorization headers."
     ]},
    {"version": "1.25.1", "date": "2026-12-12", "title": "Discord API request throttling",
     "changes": [
         "dashboard server discovery and bot-wide statistics are cached for 15 minutes, reducing repeated per-server REST requests on dashboard reloads.",
         "dashboard OAuth requests respect Discord retry-after values and global cooldowns, retrying at most once for short rate limits.",
         "message fallback sends no longer issue a second request after non-404 Discord HTTP failures such as rate limits or permission errors."
     ]},
    {"version": "1.25.0", "date": "2026-11-30", "title": "distributed task orchestration",
     "changes": [
         "Yuki can reserve one or two Groq organizations for task planning and final response synthesis.",
         "Large, decomposable, tool-free text requests can be split into independent subtasks and processed concurrently by the worker pool.",
         "The coordinator combines worker results, preserves Yuki's conversation/persona instructions, and falls back to normal inference if planning or synthesis fails."
     ]},
    {"version": "1.24.0", "date": "2026-11-30", "title": "native tool runtime",
     "changes": [
         "Yuki now uses one native tool entry point to run multiple supported operations in order, reducing repeated tool-schema overhead.",
         "Batched operations are validated before execution, with existing skill permissions and timeouts preserved.",
         "Tool results are collected into one response so multi-step requests can complete more efficiently."
     ]},
    {"version": "1.23.1", "date": "2026-11-29", "title": "Live Ops privacy and quota-label clarification",
     "changes": [
         "Live Ops now displays only Groq keys added through the dashboard; environment-variable keys and their activity are excluded.",
         "daily API request quota meters explicitly show requests remaining and the provider's daily limit, so the limit is not mistaken for requests already used."
     ]},
    {"version": "1.23", "date": "2026-11-29", "title": "multi-account Groq scaling and adaptive key capacity",
     "changes": [
         "each independent Groq account now has its own TPM and daily-request quota monitor, so separate accounts can contribute separate capacity without incorrectly sharing one pool.",
         "Yuki automatically adapts its key-attempt ceiling to the number of healthy keys; rate-limited, invalid, and restricted keys are skipped, and recovered keys become eligible again.",
         "quota reservations are tracked per account and concurrent response snapshots are handled conservatively; logs identify keys by number only, never by key fragments."
     ]},
    {"version": "1.22", "date": "2026-11-29", "title": "live Groq quota monitoring and smarter throttling",
     "changes": [
         "Yuki now reads Groq rate-limit headers and actual token usage, tracks quota telemetry per API key, and delays requests predicted to exceed the available budget.",
         "Render logs now include structured rate-limit diagnostics, request estimates, actual usage, throttle waits, and provider errors without exposing API keys.",
         "RPM is only enforced when explicitly configured; provider requests-per-day headers are kept separate from RPM estimates."
     ]},
    {"version": "1.21", "date": "2026-11-29", "title": "faster conversations and improved reliability",
     "changes": [
         "ordinary conversation and simple questions now take a faster path, while requests that need tools keep their full capabilities.",
         "AI request pacing now adapts to request size to reduce shared rate-limit pressure.",
         "major reliability improvements for oversized AI requests and image-based requests."
     ]},
    {"version": "1.19.11", "date": "2026-11-13", "title": "file tools, media processing and improved reliability",
     "changes": [
         "new media tool: create downloadable text files in formats like TXT, Markdown, JSON, CSV, HTML, CSS and Python.",
         "new media tool: edit an uploaded text file by replacing its contents or changing an exact section, then get the edited copy back.",
         "new media tool: process uploaded audio or extract audio from video with FFmpeg, changing playback speed and pitch independently.",
         "new media tool: edit uploaded still images with ImageMagick presets like grayscale, blur, sharpen, rotate, flip and negate.",
         "improved audio/video attachment recognition and attachment awareness, plus general AI, key-management and research reliability fixes."
     ]},
    {"version": "1.18.7.0", "date": "2026-11-10", "title": "dashboard polish and persistent sign-in",
     "changes": ["dashboard sign-in now keeps the session cookie for up to 30 days and refreshes Discord access tokens when a refresh token is available. a Render restart or redeploy can still end the in-memory session, so you may need to sign in again.",
                 "added a one-time cookie notice explaining the essential sign-in and security cookies; accepting it is remembered in the browser.",
                 "the server rules editor now keeps all rules inside one scrollable list, with a layout sized for desktop and mobile.",
                 "fixed the selected-server background so the artwork fills the whole workspace without black borders, on desktop and mobile."]},
    {"version": "1.18.6.0", "date": "2026-11-05", "title": "server setup moves to the dashboard",
     "changes": ["the Discord-login dashboard now handles server setup, including moderation, word filters, access, slang learning, ping policy and server Yuki bans.",
                 "removed duplicate configuration slash commands. `/mod status`, `/mod test`, `/mod refresh`, `/slang status`, `/slang list`, `/pingstatus` and `/yukiban list` remain for diagnostics.",
                 "per-server Yuki bans are managed in the dashboard; bot-owner-only global ban commands remain separate."]},
    {"version": "1.18.5.0", "date": "2026-11-05", "title": "server dashboard",
     "changes": ["added a Discord-login dashboard for managing Yuki's server settings from the web service.",
                 "the dashboard checks server membership and moderation permissions; administrator-only controls stay restricted."]},
    {"version": "1.18.4.0", "date": "2026-11-04", "title": "edit-trick protection",
     "changes": ["if someone gets him to say yes to something harmless and then edits their message into something bad, he now catches it: his answer is deleted right away and he replies to the edited message with a callout. works in servers and DMs.",
                 "he judges every real edit: plain code checks first (a new slur, swear, invite, link, email or phone number is deleted instantly), then he reads the original, his answer and the edit to decide if it's a trick. harmless edits like typo fixes or added detail get no reaction at all. if the check fails or someone edits the same message too many times, he treats it as a trick.",
                 "it also works if they edit while he's still thinking or waiting in line: he just doesn't answer. edits count for an hour after he answers, and he only calls out the first trick on a message."]},
    {"version": "1.18.3.0", "date": "2026-11-02", "title": "one conversation at a time per server",
     "changes": ["in a server he now talks to one person at a time. everyone else waits in line (up to 30), and anything past that is dropped. /yuki follows the same line.",
                 "the longer his reply is, the longer his typing bubble stays up (about 30 characters a second, never more than 8 seconds).",
                 "there is always a 2 second gap between the messages he sends in a server, including moderation reminders and slang questions."]},
    {"version": "1.18.2.0", "date": "2026-11-02", "title": "anti-spam and safety hardening",
     "changes": ["people who spam him get ignored for a bit (a short cooldown, a limit per minute, and a cap on how many replies can pile up in one server). /yuki follows the same limits.",
                 "everything he says now goes through a last code check: slurs, invite links, emails and phone numbers are blocked, repeated text is cut down, and he can only ping a few different people per reply, never the same one twice. replies are capped at 3 messages.",
                 "edited messages are checked by moderation too, and moderation now reads the whole message instead of just the first 1000 characters.",
                 "stricter persona checks, and chat lines can't pretend to be someone else anymore. rules are only read from messages by staff or bots in channels members can't write in.",
                 "in servers he won't post long walls of text, he just says to ask him in DMs (DMs have no such limit). after he gives someone a reply of 400-1000 characters, that person only gets replies under 400 characters for the next 30 seconds. opening links has a per-person limit now, and the /keys status page always needs KEYS_PAGE_TOKEN."]},
    {"version": "1.18.1.0", "date": "2026-10-30", "title": "shared personal memories for Yuki Cloud and Desktop",
     "changes": ["added /personal-memory to explicitly save, list, and remove personal notes shared with Yuki Desktop.",
                 "personal notes are only added to Yuki's private DM context, not public server replies, to avoid exposing personal information.",
                 "the existing /memory forget flow also deletes these notes and blocks new notes until /memory resume."]},
    {"version": "1.18.0.0", "date": "2026-10-27", "title": "persistent mood and deeper learning",
     "changes": ["added persistent, gently settling simulated moods stored in Postgres.",
                 "expanded background server learning to save niche-topic summaries alongside slang and inside jokes.",
                 "removed the persona store's SQLite/local-file fallback; all saved persona and memory data requires persistent Postgres."]},

    {"version": "1.17.0.0", "date": "2026-10-27", "title": "Yuki access bans",
     "changes": ["added /yukiban server with member selection and /yukiban server_unban for server staff.",
                 "added /yukiban global and /yukiban global_unban using Discord user IDs; only the configured bot owner can manage global bans.",
                 "added /yukiban list, persistent bans, and checks for slash commands and conversational replies. Moderation still operates on banned users."]},
    {"version": "1.16.2.0", "date": "2026-10-27", "title": "staff authority and ping safety",
     "changes": ["regular members cannot authorize rule-breaking or mass mentions; Yuki checks actual Discord permissions, not claims in chat.",
                 "added /pingcontrol for staff and /pingstatus for everyone. member mentions can be disabled; mass mentions default off and require a verified staff requester.",
                 "Discord allowed_mentions and output sanitization enforce the restrictions independently of AI instructions. Moderation alerts remain unchanged."]},
    {
        "version": "1.16.1.0",
        "date": "2026-10-26",
        "title": "add groq keys from a web page",
        "changes": [
            "the `/keys` page on his server can add and remove Groq keys now, no environment variables needed. a new key is tested first, then saved "
            "and used right away, and it survives restarts. keys from environment variables show as 'env' and can only be removed in Render.",
            "adding and removing needs `KEYS_PAGE_TOKEN` set (the page asks for it). without a token the page is read-only.",
        ],
    },
    {
        "version": "1.16.0.1",
        "date": "2026-10-26",
        "title": "restricted groq key fix",
        "changes": [
            "if Groq says one of his keys belongs to a restricted organization, he now skips it and tries the next key instead of "
            "giving up with the 'model is gone' message. if every key is restricted he still can't answer, that has to be fixed with Groq.",
            "the logs now say which key (its number in GROQ_API_KEYS and its last 4 characters) hit a Groq error, and list all keys at startup.",
            "there's a `/keys` web page on his server that lists every Groq key with a status (working, rate limited, invalid, restricted) and how many work out of how many.",
        ],
    },
    {
        "version": "1.16.0.0",
        "date": "2026-10-26",
        "title": "he learns slang",
        "changes": [
            "now and then, when someone's message has slang he doesn't get and can't work out from the chat, he asks that person what it means. "
            "he does it on his own, nobody has to talk to him, and only sometimes (cooldowns and a daily limit), never about the same word twice.",
            "when someone explains it (by replying to his question, or just answering him), he saves it for that server and understands it from then on.",
            "staff can control it with `/slang`: `on`, `off`, `status`, `list` (what he learned), `forget <word>`, and `channels` "
            "(add, remove, list, clear) to pick channels or whole categories where he never asks. it's on by default.",
        ],
    },
    {
        "version": "1.15.2.0",
        "date": "2026-10-26",
        "title": "new default voice, smarter rule quoting, per-channel spam",
        "changes": [
            "his default voice is now super casual, like how patrick types, instead of the old lazy sarcastic act. "
            "personas people set with him still win for that person.",
            "he only quotes a rule when a rule is really about what happened. if nothing covers it (like a threat when there's no rule "
            "for it) he still steps in but doesn't quote some random rule. rules get re-read once so they're tagged stricter.",
            "spam is counted per channel now, so saying the same thing in different channels doesn't count as spam.",
        ],
    },
    {
        "version": "1.15.1.1",
        "date": "2026-10-25",
        "title": "version fix",
        "changes": [
            "he always knows his real version now, so he can't repeat an old number from earlier in the chat or guess one.",
        ],
    },
    {
        "version": "1.15.1.0",
        "date": "2026-10-25",
        "title": "emoji reactions switch",
        "changes": [
            "staff can turn his random emoji reactions off (or back on) for their server with `/mod setting` > reactions. "
            "his ⚠️ warning reaction on rule breaks is separate and stays.",
        ],
    },
    {
        "version": "1.15.0.1",
        "date": "2026-10-25",
        "title": "no more random rule quotes",
        "changes": [
            "when staff exempt a rule or a word (`/mod skiprules`, `/mod words`) he still steps in if it's aimed at a person, "
            "but he no longer quotes a rule for it. before, he'd grab whatever rule looked closest, which was often a random one.",
            "real rules are still quoted as normal when the server actually has a matching rule that isn't exempt.",
        ],
    },
    {
        "version": "1.15.0.0",
        "date": "2026-10-25",
        "title": "channel exceptions, statuses, search, update log",
        "changes": [
            "staff can pick channels (or whole categories) yuki never moderates with `/mod channels` (add, remove, list, clear). "
            "nothing posted there is checked and threads inside them count too. he still chats there.",
            "custom statuses are back to the lazy deadpan kind (like \"doomscrolling\"): they come from a big hand-written list, "
            "with the model only writing one now and then in the same style.",
            "web search no longer gives up when one source blocks him (the 403 thing): he tries several in a row (Google through Serper, Tavily, Brave, "
            "SearXNG if the owner set them up, then DuckDuckGo and Wikipedia).",
            "opening links is more reliable: he looks like a normal browser and retries when a site blocks him once. "
            "some sites still refuse bots completely.",
            "added this update log, a version number, and `/about` so anyone can see what's new and what he can do.",
        ],
    },
    {
        "version": "earlier",
        "date": "",
        "title": "everything before 1.15.0.0 and the update log",
        "changes": [
            "talks when mentioned, with `/yuki`, in DMs, or when a message starts with \"yuki\".",
            "remembers each server in a database: searches old messages, keeps notes on people and servers, learns how each person talks.",
            "reads the server rules and reminds people who break them (slurs, bullying, swearing, links, invites, personal info, spam, caps, mass pings), "
            "with `/mod` tools for staff.",
            "tools for rules, channels, roles, pinned messages, user info, images (convert, resize, memes, looking at pictures), time, math, web search and links.",
            "personas: tell him how to act with you and it only applies to you.",
            "random custom statuses, emoji reactions, and a running roast feud with one specific person.",
        ],
    },
]

ABOUT = {
    "overview": (
        "yuki is a super casual discord bot that uses ai for everything and talks like his creator. he reads a lot of what's said in a server, remembers it, "
        "and has real tools for looking stuff up. now and then he reacts to a message with an emoji (staff can turn that off in the dashboard). people can @mention him, use /yuki, dm him, or start a message with 'yuki'."
    ),
    "talk": (
        "ways to talk to him: @mention him in a server, `/yuki question: ...`, dm him (he answers every dm), or start a message with 'yuki'. "
        "`/memory` shows or wipes what he knows about you, `/personal-memory` saves, lists, or removes personal notes shared with Yuki Desktop, "
        "`/persona` shows or resets how he acts with you, `/meme` makes captioned images, and `/about` shows this info. staff configure servers in the Discord-login dashboard; `/mod` and `/slang` keep read-only status and diagnostic commands."
    ),
    "memory": (
        "memory: he keeps messages per server in a database, searches old ones (like 'what did bob say about valorant'), and writes short "
        "notes about each person and server so he picks up how everyone talks. `/memory show` lists what he knows about you, `/memory forget` "
        "wipes it and stops him remembering you, `/memory resume` turns it back on. `/personal-memory` saves, lists, or removes notes that sync "
        "with Yuki Desktop; those personal notes are used in your private DMs only, never server replies. messages older than 90 days are pruned and he doesn't "
        "keep sensitive stuff (health, religion, politics, money, personal info) in his learned notes."
    ),
    "moderation": (
        "moderation: he reads the server's rules himself and reminds people who break the ones code can check: slurs, bullying and insults "
        "aimed at people, swearing, links, invites, personal info (emails, phones, ips), mass pings, spam, all caps. he replies, quotes the exact rule "
        "and pings staff. he never deletes anything and skips staff. the checks are plain code, not ai. staff configure moderation in the Discord-login `/dashboard`; `/mod status`, `/mod test` and `/mod refresh` remain for diagnostics. "
        "it can't catch sarcasm, images or other languages."
    ),
    "skills": (
        "tools: read the server rules, pinned messages, channels, roles, user and server info, search old messages, recall what he knows about someone, "
        "look at images (rate, roast, describe), convert and resize images, make memes, tell the time, do math, search the web for news and current stuff, "
        "open links and read them. there's also a sandboxed python fallback if the owner turned it on. if he isn't sure he can do something he checks his tool list "
        "instead of guessing."
    ),
    "slang": (
        "slang: every now and then, if someone's message has a word he doesn't know and can't figure out from the chat, he asks that person what it means, "
        "even when nobody is talking to him. he only does it sometimes (a dice roll, cooldowns, a daily limit) and never asks about the same word twice. "
        "when someone explains it he saves it for that server. it is on by default. staff configure it and its excluded channels in the Discord-login dashboard; `/slang status` and `/slang list` are read-only. he skips people who used `/memory forget`."
    ),
    "personas": (
        "personas: tell him 'talk like a pirate', 'call me boss', 'keep it short', 'be nicer to me' and he saves it just for you. nobody else sees or gets it. "
        "`/persona` shows it or resets it."
    ),
    "privacy": (
        "privacy: memory is per server and dms are private to each person. tools only read channels the person asking can see. edited messages update and "
        "deleted ones are removed. if you edit a message after he answered it to change what it says, he deletes his answer and calls it out. `/memory forget` wipes your stuff. rule-break records only keep what and when, not the message text."
    ),
    "limits": (
        "limits: he can be wrong, his image vision is basic, his rule checks are heuristics, "
        "and web search depends on the sources the owner set up. if you send him too many messages too fast he ignores you for a minute, and he won't post slurs, invites or personal info even if you ask."
    ),
}

TOPICS = tuple(ABOUT)


def version_line() -> str:
    return f"v{VERSION} ({VERSION_DATE}): {VERSION_NOTE}"


def format_changelog(count: int = 1, limit: int = 2300) -> str:
    count = max(1, min(int(count or 1), len(CHANGELOG)))
    parts = [f"current version: {version_line()}"]
    for e in CHANGELOG[:count]:
        v = e["version"]
        head = (f"v{v}" if v[:1].isdigit() else v) + (f" ({e['date']})" if e.get("date") else "") + f": {e['title']}"
        parts.append(head + "\n" + "\n".join(f"- {c}" for c in e["changes"]))
    return "\n\n".join(parts)[:limit]

def about_text(topic: str | None = None, limit: int = 2300) -> str:
    t = (topic or "").strip().lower()
    if t in ABOUT:
        return f"{ABOUT[t]}\n\n(version {VERSION})"[:limit]
    if t == "version":
        return version_line()
    keys = ("overview", "talk", "memory", "moderation", "skills")
    return ("\n\n".join(ABOUT[k] for k in keys) + f"\n\n(version {VERSION}. other topics: " + ", ".join(k for k in TOPICS if k not in keys) + ")")[:limit]
