from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping
from typing import Any


def build_chat_messages(
    system_prompt: str,
    recent: Iterable[Mapping[str, Any]],
    bot_user_id: int | str | None,
    author_name: str,
    user_text: str,
    context: str = "",
    *,
    clean_line: Callable[[str, int], str],
    history_limit: int = 20,
    message_limit: int = 1500,
) -> list[dict[str, str]]:
    messages: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
    rows = list(recent or [])[-max(0, history_limit):] if history_limit else []
    bot_id = str(bot_user_id) if bot_user_id is not None else None

    for row in rows:
        content = clean_line(str(row.get("content") or ""), message_limit)
        if not content:
            continue
        is_yuki = bot_id is not None and str(row.get("user_id")) == bot_id
        if is_yuki:
            messages.append({"role": "assistant", "content": content})
        else:
            author = clean_line(str(row.get("author") or "someone"), 40) or "someone"
            messages.append({"role": "user", "content": f"{author}: {content}"})

    author = clean_line(str(author_name or "someone"), 40) or "someone"
    current = clean_line(str(user_text or ""), message_limit)
    current_content = f"{author}: {current}" if current else f"{author}:"
    if context:
        # Background from the bot's code belongs in the system prompt. Glued onto
        # the message, it made Yuki answer a block of instructions, not a person.
        head, marker, final_rules = system_prompt.partition("\n\nFINAL RULES")
        messages[0]["content"] = f"{head}\n\n{context}{marker}{final_rules}"
    messages.append({"role": "user", "content": current_content})
    return messages


# code, links, quoted text and list/quote lines are left exactly as written
_KEEP = re.compile(r'(```.*?```|`[^`\n]*`|https?://\S+|"[^"\n]*"|^[ \t]*(?:[-*>]|\d+[.)])[ \t][^\n]*)', re.S | re.M)
_YOU = re.compile(r"\b(?:you(?:['\u2019]?(?:re|ve|ll|d))?|yours?|yourself|yourselves)\b", re.I)


def _short_you(match: re.Match) -> str:
    word = match.group(0).lower().replace("'", "").replace("\u2019", "")
    return "ur" if word in ("your", "youre") else "u" + word[3:]


def textify(reply: str) -> str:
    """Swap "you" for "u" even when the model forgets."""
    parts = _KEEP.split(reply or "")
    return "".join(part if i % 2 else _YOU.sub(_short_you, part) for i, part in enumerate(parts))
