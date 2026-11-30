"""Safe prompt compaction for requests constrained by a single Groq organization's TPM."""

from __future__ import annotations

import json


def _metrics(value):
    if isinstance(value, dict):
        if value.get("type") == "image_url":
            return 0, 1
        chars = images = 0
        for key, item in value.items():
            chars += len(str(key))
            if key == "url" and isinstance(item, str) and item.startswith("data:image/"):
                images += 1
                continue
            child_chars, child_images = _metrics(item)
            chars += child_chars
            images += child_images
        return chars, images
    if isinstance(value, (list, tuple)):
        parts = [_metrics(item) for item in value]
        return sum(x[0] for x in parts), sum(x[1] for x in parts)
    if isinstance(value, str):
        return (0, 1) if value.startswith("data:image/") else (len(value), 0)
    return len(str(value)), 0


def estimate_tokens(messages, tools=None, output_tokens=0):
    chars, images = _metrics({"messages": messages, "tools": tools or []})
    return max(1, int(chars / 3.2) + images * 1200 + max(0, int(output_tokens)))


def _copy_messages(messages):
    return [json.loads(json.dumps(message, ensure_ascii=False, default=str)) for message in messages]


def _drop_oldest_unit(items, system_index, protected_start):
    """Drop an old message and its tool results, never crossing the latest user turn."""
    start = system_index + 1
    if start >= protected_start:
        return protected_start, False
    first = items[start]
    role = first.get("role")
    if role == "tool":
        while start < protected_start and items[start].get("role") == "tool":
            items.pop(start)
            protected_start -= 1
        return protected_start, True
    has_tool_calls = bool(first.get("tool_calls"))
    items.pop(start)
    protected_start -= 1
    if has_tool_calls:
        while start < protected_start and items[start].get("role") == "tool":
            items.pop(start)
            protected_start -= 1
    return protected_start, True


def _shorten_tool_results(items, target_chars=1800):
    changed = False
    for message in items:
        if message.get("role") != "tool":
            continue
        content = message.get("content")
        if isinstance(content, str) and len(content) > target_chars * 2:
            half = target_chars // 2
            message["content"] = (
                content[:half]
                + "\n[tool output compacted; middle omitted]\n"
                + content[-half:]
            )
            changed = True
    return changed


def compact_messages(messages, tools=None, output_tokens=0, budget=6500):
    """Return (compacted_messages, estimate); never truncate the newest user message or tool schema."""
    items = _copy_messages(messages)
    budget = max(1, int(budget))
    if estimate_tokens(items, tools, output_tokens) <= budget:
        return items, estimate_tokens(items, tools, output_tokens)

    system_index = 0 if items and items[0].get("role") == "system" else -1
    latest_user = max((i for i, message in enumerate(items) if message.get("role") == "user"), default=len(items) - 1)
    protected_start = min(latest_user, max(system_index + 1, len(items) - 6))
    # Never begin the retained window halfway through a multi-tool response.
    while protected_start > system_index + 1 and items[protected_start].get("role") == "tool":
        protected_start -= 1
    while estimate_tokens(items, tools, output_tokens) > budget:
        protected_start, dropped = _drop_oldest_unit(items, system_index, protected_start)
        if not dropped:
            break

    if estimate_tokens(items, tools, output_tokens) > budget:
        _shorten_tool_results(items)
    if estimate_tokens(items, tools, output_tokens) > budget:
        # Preserve system instructions' opening and closing sections; drop only the middle.
        if system_index == 0:
            content = items[0].get("content")
            if isinstance(content, str) and len(content) > 3000:
                items[0]["content"] = content[:1800] + "\n[nonessential middle system-prompt detail omitted]\n" + content[-1000:]
    if estimate_tokens(items, tools, output_tokens) > budget:
        # Large historical assistant/user payloads may be summarized structurally, but
        # the newest message and all tool definitions remain untouched.
        for message in items[1:-1]:
            if message.get("role") == "tool":
                continue
            content = message.get("content")
            if isinstance(content, str) and len(content) > 2400:
                message["content"] = content[:1000] + "\n[older context compacted]\n" + content[-1000:]
            if estimate_tokens(items, tools, output_tokens) <= budget:
                break

    return items, estimate_tokens(items, tools, output_tokens)
