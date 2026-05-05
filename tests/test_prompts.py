from agents.shared.prompts import load_maintainer_system_prompt


def test_loads_and_inlines_style_guide():
    prompt = load_maintainer_system_prompt()
    assert "Maintainer" in prompt
    # The style guide is inlined so the model sees the rules.
    assert "action verb + scope + measurable impact" in prompt
    # The diff-gate rule is explicit.
    assert "diff" in prompt.lower()
