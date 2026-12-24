from voice import build_chat_messages, textify


def _clean(value, limit):
    return " ".join(str(value or "").split())[:limit]


def test_context_goes_in_system_prompt_not_on_the_message():
    messages = build_chat_messages(
        "voice\n\nFINAL RULES stay last", [], 99, "Patrick", "yo", "background", clean_line=_clean
    )
    assert messages[0]["content"] == "voice\n\nbackground\n\nFINAL RULES stay last"
    assert messages[-1]["content"] == "Patrick: yo"


def test_textify_shortens_you_but_leaves_code_links_and_quotes():
    assert textify("You know you're wrong about your code") == "u know ur wrong about ur code"
    assert textify("run `print(you)` at https://a.com/you") == "run `print(you)` at https://a.com/you"
    assert textify('rule says "you must be kind"') == 'rule says "you must be kind"'
    assert textify("youtube is young") == "youtube is young"
