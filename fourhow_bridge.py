"""Small, testable routing helpers for Yuki's private 4how bridge."""

DEFAULT_FOURHOW_BOT_ID = 1452297031052955708


def is_fourhow_message(author_id: int, author_is_bot: bool, configured_bot_id: int) -> bool:
    """Trust only the configured 4how bot account, never arbitrary bot accounts."""
    try:
        expected_id = int(configured_bot_id)
        actual_id = int(author_id)
    except (TypeError, ValueError):
        return False
    return bool(author_is_bot and expected_id > 0 and actual_id == expected_id)
