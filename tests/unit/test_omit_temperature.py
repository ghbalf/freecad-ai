"""A temperature row of ``none`` or an empty value leaves the parameter out (#199).

Mistral's reasoning models answer any temperature other than 1.0 with a 400
("temperature is controlled by reasoning_effort for this model; omit it or
use 1.0"). The client sends a temperature by default, so a profile needs a
way to say "send none at all" -- for any provider, not a Mistral rule.
"""

import pytest

from freecad_ai.llm.client import LLMClient

OMIT = ["none", "None", "NONE", "", "  ", " none "]


def _client(provider, model, params, thinking="off"):
    return LLMClient(provider_name=provider, base_url="https://example.invalid",
                     api_key="k", model=model, max_tokens=2048, temperature=0.3,
                     thinking=thinking, model_params=params)


@pytest.mark.parametrize("value", OMIT)
@pytest.mark.parametrize("stream", [False, True])
def test_openai_style_body_leaves_temperature_out(value, stream):
    params = {"temperature": value, "top_p": 0.9}
    body = _client("mistral", "mistral-5-0-nano", params)._openai_body(
        [], "sys", stream)
    assert "temperature" not in body
    assert body["top_p"] == 0.9
    assert params == {"temperature": value, "top_p": 0.9}  # not mutated


def test_openai_style_body_still_sends_a_number():
    body = _client("mistral", "m", {"temperature": 1.0})._openai_body([], "", False)
    assert body["temperature"] == 1.0


def test_openai_style_body_without_a_row_keeps_the_default():
    body = _client("mistral", "m", {})._openai_body([], "", False)
    assert body["temperature"] == 0.3


@pytest.mark.parametrize("value", ["none", ""])
@pytest.mark.parametrize("model", ["claude-sonnet-4-6", "claude-sonnet-5"])
def test_anthropic_body_leaves_temperature_out(value, model):
    body = _client("anthropic", model, {"temperature": value})._anthropic_body(
        [], "sys", stream=True)
    assert "temperature" not in body


def test_anthropic_budget_thinking_keeps_the_required_temperature():
    # `thinking.type: enabled` requires temperature=1; the API demands it.
    body = _client("anthropic", "claude-sonnet-4-6", {"temperature": "none"},
                   thinking="on")._anthropic_body([], "sys", stream=True)
    assert body["temperature"] == 1
