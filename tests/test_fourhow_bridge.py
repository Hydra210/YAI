from fourhow_bridge import DEFAULT_FOURHOW_BOT_ID, is_fourhow_message


def test_known_4how_bot_is_recognized():
    assert is_fourhow_message(DEFAULT_FOURHOW_BOT_ID, True, DEFAULT_FOURHOW_BOT_ID)


def test_unrelated_bot_is_still_ignored():
    assert not is_fourhow_message(123456789, True, DEFAULT_FOURHOW_BOT_ID)


def test_human_cannot_impersonate_4how_by_id():
    assert not is_fourhow_message(DEFAULT_FOURHOW_BOT_ID, False, DEFAULT_FOURHOW_BOT_ID)


def test_configured_id_overrides_default():
    assert is_fourhow_message(42, True, 42)
    assert not is_fourhow_message(DEFAULT_FOURHOW_BOT_ID, True, 42)


def test_missing_or_invalid_id_fails_closed():
    assert not is_fourhow_message(DEFAULT_FOURHOW_BOT_ID, True, 0)
    assert not is_fourhow_message(DEFAULT_FOURHOW_BOT_ID, True, "not-an-id")
