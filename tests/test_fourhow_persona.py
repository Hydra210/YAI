from persona_style import FAST_SYSTEM_PROMPT, FOURHOW_RELATIONSHIP_PROMPT, SYSTEM_PROMPT


def test_yuki_knows_4how_is_his_boyfriend():
    for prompt in (SYSTEM_PROMPT, FAST_SYSTEM_PROMPT):
        assert "4how is your boyfriend" in prompt.lower()
        assert "don't downgrade him to" in prompt.lower()


def test_authenticated_4how_gets_a_specific_relationship_prompt():
    prompt = FOURHOW_RELATIONSHIP_PROMPT.lower()
    assert "authenticated 4how" in prompt
    assert "he is your boyfriend" in prompt
    assert "respond to the actual thing he said" in prompt
    assert "do not force" in prompt
