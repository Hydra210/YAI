"""Small, testable routing helpers for Yuki's private 4how bridge."""

import image_sources  # noqa: F401 - plugs in reply and link images; bot.py imports this file after skills

DEFAULT_FOURHOW_BOT_ID = 1452297031052955708


def is_fourhow_message(author_id: int, author_is_bot: bool, configured_bot_id: int) -> bool:
    """Trust only the configured 4how bot account, never arbitrary bot accounts."""
    try:
        expected_id = int(configured_bot_id)
        actual_id = int(author_id)
    except (TypeError, ValueError):
        return False
    return bool(author_is_bot and expected_id > 0 and actual_id == expected_id)


def is_fourhow_message_addressed(content: str, mentions_yuki: bool, replied_to_yuki: bool) -> bool:
    """Only engage 4how when he pings Yuki or says his name first.

    A reply with the ping on already counts as a mention. A reply without
    a ping does not.
    """
    import re

    starts_with_yuki = bool(re.match(r"^\s*yuki\b", str(content or ""), re.IGNORECASE))
    return bool(mentions_yuki or starts_with_yuki)
