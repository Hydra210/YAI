from __future__ import annotations


    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    if isinstance(value, str):
        value = value.strip()
        if value.isdecimal():
            try:
                ident = int(value)
            except (TypeError, ValueError, OverflowError):
                return None
            return ident if ident > 0 else None
    return None


    found: set[int] = set()

    if guild is None:
        return True
    guild_id = _snowflake(_get(guild, "id")) or _snowflake(guild)
    if guild_id is None or mem is None:
        return True
    try:
        getter = _get(mem, "fast_get")
        if not callable(getter):
            return True
        selected = getter(guild_id, "yuki_talk_channels")
    except Exception:
        # Storage/cache failures must not unexpectedly silence an established bot.
        return True

    if selected is None or selected == [] or selected == () or selected == "":
        return True
    if not isinstance(selected, (list, tuple, set, frozenset)):
        return True
    selected_ids = {ident for value in selected if (ident := _snowflake(value)) is not None}
    if not selected_ids:
        return True
    if channel is None:
        return True
    try:
        return not bool(selected_ids & _channel_ids(guild, channel))
    except Exception:
        # Only known exclusions should suppress conversation.
        return True
