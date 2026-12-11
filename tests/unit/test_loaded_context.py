"""The context a local server actually loaded (#158 part 1).

Responses are trimmed copies of what the real servers returned on
2026-12-09 (see docs/superpowers/specs/2026-12-09-loaded-context-design.md).
"""

import urllib.error

import pytest

from freecad_ai.core.context_budget import loaded_context_warning
from freecad_ai.llm.client import LLMClient

OLLAMA_PS = {"models": [
    {"name": "qwen3.8:latest", "model": "qwen3.8:latest", "context_length": 262144},
    {"name": "qwen3:8b", "model": "qwen3:8b", "context_length": 1024},
]}
LLAMACPP_MODELS = {"object": "list", "data": [{
    "id": "/models/qwen2.5-0.5b-instruct-q4_k_m.gguf", "object": "model",
    "owned_by": "llamacpp",
    "meta": {"n_ctx": 4096, "n_ctx_train": 32768}}]}
LMSTUDIO_V1 = {"object": "list", "data": [
    {"id": "qwen2.5-0.5b-instruct", "object": "model"},
    {"id": "text-embedding-nomic-embed-text-v1.5", "object": "model"}]}
LMSTUDIO_V0 = {"object": "list", "data": [
    {"id": "qwen2.5-0.5b-instruct", "type": "llm", "state": "loaded",
     "max_context_length": 32768, "loaded_context_length": 4096},
    {"id": "text-embedding-nomic-embed-text-v1.5", "type": "embeddings",
     "state": "not-loaded", "max_context_length": 2048}]}
LMSTUDIO_PS = {"error": "Unexpected endpoint or method. (GET /api/ps)"}
VLLM_MODELS = {"object": "list", "data": [
    {"id": "HuggingFaceTB/SmolLM2-135M-Instruct", "object": "model",
     "max_model_len": 2048}]}


def _client(answers, provider="custom", model="m",
            base="http://host:1234/v1", key=""):
    """A client whose GETs come from ``answers`` (url → dict or exception)."""
    c = LLMClient(provider, base, key, model)
    c.gets = []

    def get(url, headers):
        c.gets.append((url, headers))
        answer = answers.get(url, urllib.error.HTTPError(url, 404, "nf", {}, None))
        if isinstance(answer, Exception):
            raise answer
        return answer
    c._http_get_json = get
    return c


def test_ollama_reports_the_loaded_context():
    c = _client({"http://host:11434/api/ps": OLLAMA_PS}, provider="ollama",
                model="qwen3:8b", base="http://host:11434/v1")
    assert c.loaded_context() == 1024


def test_ollama_name_without_tag_means_latest():
    c = _client({"http://host:11434/api/ps": OLLAMA_PS}, provider="ollama",
                model="qwen3.8", base="http://host:11434/v1")
    assert c.loaded_context() == 262144


def test_a_model_ollama_has_not_loaded_gives_none():
    c = _client({"http://host:11434/api/ps": OLLAMA_PS}, provider="ollama",
                model="llama3:8b", base="http://host:11434/v1")
    assert c.loaded_context() is None


def test_ollama_asks_only_api_ps():
    c = _client({}, provider="ollama", model="x", base="http://host:11434/v1")
    c.loaded_context()
    assert [u for u, _ in c.gets] == ["http://host:11434/api/ps"]


def test_llamacpp_reports_n_ctx_not_the_training_size():
    c = _client({"http://host:18080/v1/models": LLAMACPP_MODELS},
                model="whatever-the-user-typed", base="http://host:18080/v1")
    assert c.loaded_context() == 4096


def test_lmstudio_reports_the_loaded_not_the_max_context():
    c = _client({"http://host:1234/v1/models": LMSTUDIO_V1,
                 "http://host:1234/api/v0/models": LMSTUDIO_V0,
                 "http://host:1234/api/ps": LMSTUDIO_PS},
                model="qwen2.5-0.5b-instruct")
    assert c.loaded_context() == 4096


def test_lmstudio_model_not_loaded_gives_none():
    c = _client({"http://host:1234/v1/models": LMSTUDIO_V1,
                 "http://host:1234/api/v0/models": LMSTUDIO_V0,
                 "http://host:1234/api/ps": LMSTUDIO_PS},
                model="text-embedding-nomic-embed-text-v1.5")
    assert c.loaded_context() is None


def test_vllm_reports_max_model_len():
    c = _client({"http://host:8000/v1/models": VLLM_MODELS},
                model="HuggingFaceTB/SmolLM2-135M-Instruct",
                base="http://host:8000/v1")
    assert c.loaded_context() == 2048


def test_ollama_behind_custom_is_found_last():
    c = _client({"http://host:11434/v1/models": {"object": "list", "data": [
                    {"id": "qwen3:8b", "object": "model"}]},
                 "http://host:11434/api/ps": OLLAMA_PS},
                model="qwen3:8b", base="http://host:11434/v1")
    assert c.loaded_context() == 1024


def test_several_models_need_a_matching_id():
    data = {"data": [{"id": "a", "max_model_len": 100},
                     {"id": "b", "max_model_len": 200}]}
    c = _client({"http://host:1234/v1/models": data}, model="b")
    assert c.loaded_context() == 200
    c = _client({"http://host:1234/v1/models": data}, model="c")
    assert c.loaded_context() is None


@pytest.mark.parametrize("provider", ["openai", "anthropic", "openrouter", "gemini"])
def test_cloud_providers_are_never_asked(provider):
    c = _client({}, provider=provider)
    assert c.loaded_context() is None and c.gets == []


def test_failures_are_silent():
    c = _client({"http://host:1234/v1/models": OSError("refused"),
                 "http://host:1234/api/v0/models": ValueError("not json"),
                 "http://host:1234/api/ps": ["not", "a", "dict"]})
    assert c.loaded_context() is None


def test_a_found_value_is_cached_but_none_is_not():
    answers = {"http://host:11434/api/ps": {"models": []}}
    c = _client(answers, provider="ollama", model="qwen3:8b",
                base="http://host:11434/v1")
    assert c.loaded_context() is None
    answers["http://host:11434/api/ps"] = OLLAMA_PS
    assert c.loaded_context() == 1024
    n = len(c.gets)
    assert c.loaded_context() == 1024 and len(c.gets) == n


def test_the_api_key_is_sent():
    c = _client({}, key="sk-local")
    c.loaded_context()
    assert all(h.get("Authorization") == "Bearer sk-local" for _, h in c.gets)


def test_a_root_base_url_works_too():
    c = _client({"http://host:1234/api/ps": OLLAMA_PS},
                model="qwen3:8b", base="http://host:1234")
    assert c.loaded_context() == 1024
    assert [u for u, _ in c.gets] == ["http://host:1234/models",
                                      "http://host:1234/api/v0/models",
                                      "http://host:1234/api/ps"]


# --- the warning ----------------------------------------------------------

def test_no_warning_when_the_loaded_context_is_big_enough():
    assert loaded_context_warning("x" * 400, None, 1000, 4096) is None


def test_no_warning_without_a_loaded_context():
    assert loaded_context_warning("x" * 40000, None, 64000, None) is None


def test_warns_when_prompt_and_tools_do_not_fit():
    msg = loaded_context_warning("x" * 8000, [{"d": "y" * 20000}], 1000, 1024)
    for part in ("1024", "~7002", "OLLAMA_CONTEXT_LENGTH", "-c",
                 "--max-model-len", "LM Studio"):
        assert part in msg
    assert "Compact above" not in msg


def test_warns_when_compact_above_is_larger_than_loaded():
    msg = loaded_context_warning("x" * 400, None, 64000, 4096)
    assert "4096" in msg and "64000" in msg and "Compact above" in msg


# --- review fixes -----------------------------------------------------------

@pytest.fixture(autouse=True)
def _fresh_probe_memory():
    from freecad_ai.llm import client as client_mod
    client_mod._NOT_THIS_SERVER.clear()
    yield
    client_mod._NOT_THIS_SERVER.clear()


OPENROUTER_MODELS = {"data": [{"id": "openai/gpt-5", "context_length": 400000},
                              {"id": "anthropic/claude", "context_length": 200000}]}


def test_a_server_that_reports_nothing_is_asked_once_per_session():
    """Custom pointed at a cloud gateway: three GETs once, then never again."""
    answers = {"https://gw.example/v1/models": OPENROUTER_MODELS}
    c = _client(answers, model="openai/gpt-5", base="https://gw.example/v1")
    assert c.loaded_context() is None
    assert len(c.gets) == 3
    assert c.loaded_context() is None
    c2 = _client(answers, model="openai/gpt-5", base="https://gw.example/v1")
    assert c2.loaded_context() is None
    assert len(c.gets) == 3 and c2.gets == []


def test_a_model_not_loaded_yet_is_asked_again():
    """Only the source that answered in the right shape is asked again."""
    answers = {"http://host:1234/v1/models": LMSTUDIO_V1,
               "http://host:1234/api/v0/models": LMSTUDIO_V0,
               "http://host:1234/api/ps": LMSTUDIO_PS}
    c = _client(answers, model="text-embedding-nomic-embed-text-v1.5")
    assert c.loaded_context() is None
    c.gets.clear()
    assert c.loaded_context() is None
    assert [u for u, _ in c.gets] == ["http://host:1234/api/v0/models"]


def test_an_unreachable_server_stops_the_round_but_is_not_forgotten():
    answers = {"http://host:1234/v1/models": urllib.error.URLError("refused")}
    c = _client(answers, model="m")
    assert c.loaded_context() is None
    assert len(c.gets) == 1
    answers["http://host:1234/v1/models"] = VLLM_MODELS
    assert c.loaded_context() == 2048


@pytest.mark.parametrize("bad", ["4096", True, 4096.5, -1, 0, None, [4096]])
def test_only_a_positive_int_counts(bad):
    data = {"data": [{"id": "m", "max_model_len": bad}]}
    c = _client({"http://host:1234/v1/models": data}, model="m")
    assert c.loaded_context() is None
