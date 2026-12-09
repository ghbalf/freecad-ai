"""LLMClient.loaded_context() against the real servers (#158 part 1).

Each server runs the test model with a known context (see the probe
compose file): llama.cpp and LM Studio 4096, vLLM 2048. Ollama is the
host's own service: only its read-only /api/ps is used, never a model.
"""

import json
import urllib.request

import pytest

from freecad_ai.llm.client import LLMClient


@pytest.mark.spark_ollama
def test_ollama_reports_what_api_ps_says(host):
    with urllib.request.urlopen(f"http://{host}:11434/api/ps", timeout=5) as r:
        loaded = json.load(r)["models"]
    if not loaded:
        pytest.skip("Ollama has no model loaded right now")
    m = loaded[0]
    for provider in ("ollama", "custom"):
        c = LLMClient(provider, f"http://{host}:11434/v1", "", m["name"])
        assert c.loaded_context() == m["context_length"]


@pytest.mark.spark_ollama
def test_ollama_model_not_loaded_gives_none(host):
    c = LLMClient("ollama", f"http://{host}:11434/v1", "", "fcai-not-loaded:0b")
    assert c.loaded_context() is None


@pytest.mark.spark_llamacpp
def test_llamacpp_reports_n_ctx(host):
    c = LLMClient("custom", f"http://{host}:18080/v1", "", "any-name")
    assert c.loaded_context() == 4096


@pytest.mark.spark_lmstudio
def test_lmstudio_reports_the_loaded_context(host):
    c = LLMClient("custom", f"http://{host}:11234/v1", "", "qwen2.5-0.5b-instruct")
    assert c.loaded_context() == 4096


@pytest.mark.spark_lmstudio
def test_lmstudio_model_not_loaded_gives_none(host):
    c = LLMClient("custom", f"http://{host}:11234/v1", "",
                  "text-embedding-nomic-embed-text-v1.5")
    assert c.loaded_context() is None


@pytest.mark.spark_vllm
def test_vllm_reports_max_model_len(host):
    c = LLMClient("custom", f"http://{host}:18000/v1", "",
                  "HuggingFaceTB/SmolLM2-135M-Instruct")
    assert c.loaded_context() == 2048
