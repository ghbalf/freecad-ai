"""Mistral reasoning models: chunked content in answers (#201) and reasoning
replayed as a thinking chunk instead of ``reasoning_content`` (#202).

Mistral's reasoning models send ``content`` as a list of chunks:
``{"type": "thinking", "thinking": [{"type": "text", ...}]}`` and
``{"type": "text", "text": ...}``. Its chat endpoint also refuses a
top-level ``reasoning_content`` on an assistant message (HTTP 422,
"extra_forbidden") and expects that reasoning back as a thinking chunk.
Based on the patches kalbfuss posted on both issues.
"""

from unittest.mock import patch

import pytest

from freecad_ai.llm.client import LLMClient, _split_openai_content


def _client(provider="mistral", base_url="https://api.mistral.ai/v1"):
    return LLMClient(provider_name=provider, base_url=base_url,
                     api_key="test-key", model="mistral-5-flash")


def _thinking(text):
    return {"type": "thinking", "thinking": [{"type": "text", "text": text}]}


# ── #201: reading chunked content ───────────────────────────


class TestSplitContent:

    def test_plain_string_and_none_are_unchanged(self):
        assert _split_openai_content("Hello") == ("Hello", "")
        assert _split_openai_content(None) == ("", "")
        assert _split_openai_content("") == ("", "")

    def test_mixed_chunks_split_answer_and_reasoning(self):
        content = [_thinking("Denke nach."), {"type": "text", "text": "Hallo"}]
        assert _split_openai_content(content) == ("Hallo", "Denke nach.")

    def test_thinking_as_a_string_and_several_text_chunks(self):
        content = [{"type": "thinking", "thinking": "Plan."},
                   {"type": "text", "text": "Hallo "},
                   {"type": "text", "text": "Welt"}]
        assert _split_openai_content(content) == ("Hallo Welt", "Plan.")

    def test_unknown_chunk_types_are_not_shown_as_the_answer(self):
        content = [{"type": "reference", "reference_ids": [1]},
                   {"type": "text", "text": "Antwort"}]
        assert _split_openai_content(content) == ("Antwort", "")


def _post(client, message, finish="stop"):
    data = {"choices": [{"message": message, "finish_reason": finish}]}
    return patch.object(client, "_http_post", return_value=data)


def test_test_connection_returns_only_the_answer():
    client = _client()
    with _post(client, {"content": [_thinking("Kurz."),
                                    {"type": "text", "text": "Hallo"}]}):
        assert client.test_connection() == "Hallo"


def test_a_tool_response_keeps_reasoning_and_tool_calls():
    client = _client()
    message = {
        "content": [_thinking("Ich prüfe das."),
                    {"type": "text", "text": "Fertig."}],
        "tool_calls": [{"id": "c1", "type": "function", "function": {
            "name": "make_box", "arguments": '{"size": 10}'}}],
    }
    with _post(client, message, finish="tool_calls"):
        response = client.send_with_tools([], tools=[])
    assert response.text == "Fertig."
    assert response.reasoning_content == "Ich prüfe das."
    assert response.tool_calls[0].name == "make_box"


def test_a_tool_response_keeps_top_level_reasoning_content():
    # DeepSeek-style: reasoning beside a string content.
    client = _client("deepseek", "https://api.deepseek.com")
    with _post(client, {"content": "Fertig.", "reasoning_content": "Plan."}):
        response = client.send_with_tools([], tools=[])
    assert (response.text, response.reasoning_content) == ("Fertig.", "Plan.")


def test_streaming_chunk_lists_and_strings():
    client = _client()
    chunks = [
        {"choices": [{"delta": {"content": [_thinking("Denke nach.")]},
                      "finish_reason": None}]},
        {"choices": [{"delta": {"content": [
            _thinking(" Weiter."), {"type": "text", "text": "Hallo"}]},
            "finish_reason": None}]},
        {"choices": [{"delta": {"content": " Welt"}, "finish_reason": "stop"}]},
    ]
    with patch.object(client, "_http_stream", return_value=iter(chunks)):
        events = list(client.stream_with_tools([], tools=[]))
    thinking = "".join(e.text for e in events if e.type == "thinking_delta")
    text = "".join(e.text for e in events if e.type == "text_delta")
    assert thinking == "Denke nach. Weiter."
    assert text == "Hallo Welt"
    assert all(isinstance(e.text, str) for e in events
               if e.type in ("text_delta", "thinking_delta"))
    assert events[-1].type == "done"


# ── #202: replaying reasoning ───────────────────────────────


HISTORY = [
    {"role": "user", "content": "Box?"},
    {"role": "assistant", "content": "Mache ich.", "reasoning_content": "Plan A."},
    {"role": "assistant", "content": None, "reasoning_content": "Plan B.",
     "tool_calls": [{"id": "c1", "type": "function",
                     "function": {"name": "make_box", "arguments": "{}"}}]},
    {"role": "tool", "tool_call_id": "c1", "content": "ok"},
]


def _assistants(body):
    return [m for m in body["messages"] if m["role"] == "assistant"]


@pytest.mark.parametrize("base_url", [
    "https://api.mistral.ai/v1", "https://api.mistral.ai/v1/",
    "https://proxy.example/mistral/v1",
])
def test_mistral_replays_reasoning_as_a_thinking_chunk(base_url):
    body = _client(base_url=base_url)._openai_body(HISTORY, "sys", False)
    text_msg, tool_msg = _assistants(body)
    assert "reasoning_content" not in text_msg
    assert "reasoning_content" not in tool_msg
    assert text_msg["content"] == [_thinking("Plan A."),
                                   {"type": "text", "text": "Mache ich."}]
    assert tool_msg["content"] == [_thinking("Plan B.")]
    assert tool_msg["tool_calls"][0]["function"]["name"] == "make_box"


def test_a_custom_profile_on_mistrals_endpoint_is_converted_too():
    body = _client("custom", "https://api.mistral.ai/v1")._openai_body(
        HISTORY, "", False)
    assert all("reasoning_content" not in m for m in _assistants(body))


def test_an_existing_thinking_chunk_is_not_duplicated():
    history = [{"role": "assistant", "reasoning_content": "Plan.",
                "content": [_thinking("Plan."), {"type": "text", "text": "x"}]}]
    body = _client()._openai_body(history, "", False)
    assert _assistants(body)[0]["content"] == [
        _thinking("Plan."), {"type": "text", "text": "x"}]


def test_the_stored_history_is_not_changed():
    history = [dict(m) for m in HISTORY]
    _client()._openai_body(history, "", False)
    assert history == HISTORY


@pytest.mark.parametrize("provider,base_url", [
    ("deepseek", "https://api.deepseek.com"),
    ("custom", "https://example.invalid/v1"),
    ("openrouter", "https://openrouter.ai/api/v1"),
])
def test_other_providers_still_get_reasoning_content(provider, base_url):
    body = _client(provider, base_url)._openai_body(HISTORY, "", False)
    text_msg, tool_msg = _assistants(body)
    assert text_msg == HISTORY[1]
    assert tool_msg["reasoning_content"] == "Plan B."


# ── the per-profile setting ─────────────────────────────────


def _with_setting(value, provider="mistral", base_url="https://api.mistral.ai/v1"):
    return LLMClient(provider_name=provider, base_url=base_url, api_key="k",
                     model="m", reasoning_history=value)


def test_content_sends_a_thinking_chunk_for_any_provider():
    body = _with_setting("content", "custom", "https://example.invalid/v1")\
        ._openai_body(HISTORY, "", False)
    assert all("reasoning_content" not in m for m in _assistants(body))
    assert _assistants(body)[0]["content"][0] == _thinking("Plan A.")


def test_field_keeps_reasoning_content_even_for_mistral():
    body = _with_setting("field")._openai_body(HISTORY, "", False)
    assert _assistants(body)[0] == HISTORY[1]


@pytest.mark.parametrize("value", [None, "auto", "bogus"])
def test_auto_and_unknown_values_follow_the_provider(value):
    mistral = _with_setting(value)._openai_body(HISTORY, "", False)
    other = _with_setting(value, "deepseek", "https://api.deepseek.com")\
        ._openai_body(HISTORY, "", False)
    assert "reasoning_content" not in _assistants(mistral)[0]
    assert _assistants(other)[0] == HISTORY[1]


def test_create_client_passes_the_profile_setting():
    from freecad_ai.config import AppConfig, ProviderConfig
    from freecad_ai.llm.client import create_client
    cfg = AppConfig()
    cfg.profiles = {"p": ProviderConfig(name="deepseek", model="m",
                                        base_url="https://api.deepseek.com",
                                        reasoning_history="content")}
    cfg.active_profile = "p"
    assert create_client(cfg).reasoning_history == "content"


@pytest.mark.parametrize("raw,kept", [
    ("content", "content"), ("field", "field"), (None, None),
    ("bogus", None), (3, None)])
def test_config_keeps_only_known_values(raw, kept):
    from freecad_ai.config import _profile_from_dict
    prof = _profile_from_dict({"name": "mistral", "reasoning_history": raw})
    assert prof.reasoning_history == kept
