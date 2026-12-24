from voice import build_chat_messages


def _clean(value, limit):
    return " ".join(str(value or "").split())[:limit]


def test_context_goes_in_system_prompt_not_on_the_message():
    messages = build_chat_messages(
        "voice\n\nFINAL RULES stay last", [], 99, "Patrick", "yo", "background", clean_line=_clean
    )
    assert messages[0]["content"] == "voice\n\nbackground\n\nFINAL RULES stay last"
    assert messages[-1]["content"] == "Patrick: yo"
