"""DeepSeek V4 (deepseek-flash) request shape.

The V4 lineup retired ``deepseek-chat`` / ``deepseek-reasoner`` (2026-07-24)
and enables thinking by default, so the provider default and the explicit
``thinking`` toggle both have to match the current API contract.
"""

import pytest

from freecad_ai.llm.client import LLMClient
from freecad_ai.llm.providers import PROVIDERS

TOOLS = [{"type": "function",
          "function": {"name": "make_box", "parameters": {"type": "object"}}}]


def _body(thinking, tools=TOOLS, provider="deepseek"):
    client = LLMClient(
        provider_name=provider,
        base_url=PROVIDERS[provider]["base_url"],
        api_key="k",
        model=PROVIDERS[provider]["default_model"],
        max_tokens=8000,
        temperature=0.3,
        thinking=thinking,
    )
    return client._openai_body(
        [{"role": "user", "content": "hi"}], "sys", stream=False, tools=tools)


def test_provider_points_at_deepseek_v4():
    assert PROVIDERS["deepseek"]["default_model"] == "deepseek-flash"
    assert PROVIDERS["deepseek"]["base_url"] == "https://api.deepseek.com"
    assert PROVIDERS["deepseek"]["supports_tools"] is True


def test_off_turns_thinking_off_explicitly():
    body = _body("off")
    assert body["thinking"] == {"type": "disabled"}
    assert "reasoning_effort" not in body


@pytest.mark.parametrize("setting, effort", [("on", "low"), ("extended", "high")])
def test_on_enables_thinking_with_an_effort(setting, effort):
    body = _body(setting)
    assert body["thinking"] == {"type": "enabled"}
    assert body["reasoning_effort"] == effort
    assert "temperature" not in body


def test_temperature_survives_for_the_non_thinking_loop():
    body = _body("off")
    assert body["temperature"] == 0.3


def test_other_providers_are_untouched():
    body = _body("off", provider="openai")
    assert "thinking" not in body
