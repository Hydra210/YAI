"""Role-aware Discord conversation formatting for Yuki."""

from __future__ import annotations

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
    """Build chat-completion messages with Yuki's prior replies as assistant turns.

    Only messages whose Discord author ID matches this bot become assistant messages.
    Other bots and all human users remain user messages, with a sanitized author label.
    """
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
        current_content += "\n\n" + context
    messages.append({"role": "user", "content": current_content})
    return messages
