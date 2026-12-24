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


from fourhow_bridge import is_fourhow_message_addressed


def test_4how_can_address_yuki_by_first_word():
    assert is_fourhow_message_addressed("Yuki, look at this", False, False)
    assert is_fourhow_message_addressed("  yuki are you there?", False, False)


def test_4how_can_address_yuki_by_ping():
    assert is_fourhow_message_addressed("look at this", True, False)


def test_reply_without_a_ping_does_not_trigger_yuki():
    assert not is_fourhow_message_addressed("look at this", False, True)


def test_unaddressed_4how_message_does_not_trigger_yuki():
    assert not is_fourhow_message_addressed("hey everyone", False, False)
    assert not is_fourhow_message_addressed("I was talking to someone about Yuki", False, False)
    assert not is_fourhow_message_addressed("yukiko said hi", False, False)
