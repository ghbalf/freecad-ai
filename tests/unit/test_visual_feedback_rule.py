"""The visual-verification rule follows actual vision availability."""

from freecad_ai.core import system_prompt


class TestVisualFeedbackRule:
    def test_rule_is_present_by_default(self):
        prompt = system_prompt.build_system_prompt(
            mode="act", tools_enabled=True,
            include_document_context=False)
        assert "Verify visually" in prompt

    def test_rule_is_omitted_when_visual_feedback_is_unavailable(self):
        prompt = system_prompt.build_system_prompt(
            mode="act", tools_enabled=True,
            include_document_context=False, visual_feedback=False)
        assert "Verify visually" not in prompt
        # The rest of the tool guidance is untouched.
        assert "**Tool calling strategy:**" in prompt
