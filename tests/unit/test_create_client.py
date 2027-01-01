"""One resolver builds every LLM client.

Each call site names a utility; an unmapped utility inherits the active
profile, which is what every call site did before profiles existed.
"""

import logging

import pytest

from freecad_ai.config import AppConfig, ProviderConfig
from freecad_ai.llm.client import (
    create_client,
    create_client_from_config,
    resolve_profile,
    take_max_tokens_row,
)


def _cfg():
    cfg = AppConfig()
    cfg.profiles = {
        "cloud": ProviderConfig(name="anthropic", api_key="sk-cloud",
                                base_url="https://api.anthropic.com",
                                model="claude-sonnet-4-6"),
        "local": ProviderConfig(name="ollama", api_key="",
                                base_url="http://localhost:11434/v1",
                                model="qwen3:8b", params={"top_k": 40}),
    }
    cfg.active_profile = "cloud"
    return cfg


class TestUtilityRouting:
    def test_no_utility_uses_the_active_profile(self):
        assert create_client(_cfg()).model == "claude-sonnet-4-6"

    def test_unmapped_utility_inherits_the_active_profile(self):
        assert create_client(_cfg(), "compaction").model == "claude-sonnet-4-6"

    def test_mapped_utility_uses_its_own_profile(self):
        cfg = _cfg()
        cfg.utility_profiles["compaction"] = "local"
        client = create_client(cfg, "compaction")
        assert client.model == "qwen3:8b"
        assert client.base_url == "http://localhost:11434/v1"

    def test_one_utility_override_does_not_move_the_others(self):
        cfg = _cfg()
        cfg.utility_profiles["compaction"] = "local"
        assert create_client(cfg, "rerank").model == "claude-sonnet-4-6"

    def test_empty_mapping_means_inherit(self):
        cfg = _cfg()
        cfg.utility_profiles["rerank"] = ""
        assert create_client(cfg, "rerank").model == "claude-sonnet-4-6"

    def test_dangling_profile_name_falls_back_to_active(self):
        """Never leave the user unable to chat because a profile was
        deleted while a utility still pointed at it."""
        cfg = _cfg()
        cfg.utility_profiles["rerank"] = "deleted-profile"
        assert create_client(cfg, "rerank").model == "claude-sonnet-4-6"

    def test_same_provider_different_model_is_expressible(self):
        """The original request: cheap model for compaction, same vendor."""
        cfg = _cfg()
        cfg.profiles["cheap"] = ProviderConfig(
            name="anthropic", api_key="sk-cloud",
            base_url="https://api.anthropic.com", model="claude-haiku-4-5")
        cfg.utility_profiles["compaction"] = "cheap"
        chat = create_client(cfg)
        compact = create_client(cfg, "compaction")
        assert chat.provider_name == compact.provider_name == "anthropic"
        assert chat.model == "claude-sonnet-4-6"
        assert compact.model == "claude-haiku-4-5"


class TestApiKeyFallback:
    def test_profile_key_wins(self):
        cfg = _cfg()
        cfg.provider_keys["anthropic"] = "sk-vendor"
        assert create_client(cfg).api_key == "sk-cloud"

    def test_empty_profile_key_falls_through_to_the_vendor_default(self):
        cfg = _cfg()
        cfg.active_profile = "local"
        cfg.provider_keys["ollama"] = "sk-gateway"
        assert create_client(cfg).api_key == "sk-gateway"

    def test_perplexity_is_registered(self):
        from freecad_ai.llm.providers import get_provider_names, get_api_style
        assert "perplexity" in get_provider_names()
        assert get_api_style("perplexity") == "openai"

    def test_demonroute_is_registered(self):
        from freecad_ai.llm.providers import get_provider_names, get_api_style
        assert "demonroute" in get_provider_names()
        assert get_api_style("demonroute") == "openai"

    def test_runcrate_is_registered(self):
        from freecad_ai.llm.providers import (
            PROVIDERS, get_api_style, get_provider_names, supports_tools)
        assert "runcrate" in get_provider_names()
        assert get_api_style("runcrate") == "openai"
        assert supports_tools("runcrate") is True
        assert PROVIDERS["runcrate"]["base_url"] == "https://api.runcrate.ai/v1"

    def test_synap_is_registered(self):
        from freecad_ai.llm.providers import (
            PROVIDERS, get_api_style, get_provider_names, supports_tools)
        assert "synap" in get_provider_names()
        assert get_api_style("synap") == "openai"
        assert supports_tools("synap") is True
        assert PROVIDERS["synap"]["base_url"] == "https://synap402.com/v1"

    def test_atlara_is_registered(self):
        from freecad_ai.llm.providers import (
            PROVIDERS, get_api_style, get_provider_names, supports_tools)
        assert "atlara" in get_provider_names()
        assert get_api_style("atlara") == "openai"
        assert supports_tools("atlara") is True
        assert PROVIDERS["atlara"]["base_url"] == "https://api.atlara.ai/v1"

    def test_trustedrouter_is_registered(self):
        from freecad_ai.llm.providers import (
            PROVIDERS, get_api_style, get_provider_names, supports_tools)
        assert "trustedrouter" in get_provider_names()
        assert get_api_style("trustedrouter") == "openai"
        assert supports_tools("trustedrouter") is True
        assert (PROVIDERS["trustedrouter"]["base_url"]
                == "https://api.trustedrouter.com/v1")

    def test_infron_uses_its_own_key_and_qualified_model(self):
        from freecad_ai.llm.providers import (
            PROVIDERS, get_provider_names, supports_tools)
        assert "infron" in get_provider_names()
        assert supports_tools("infron") is True
        preset = PROVIDERS["infron"]
        cfg = _cfg()
        cfg.profiles["gateway"] = ProviderConfig(
            name="infron", base_url=preset["base_url"],
            model=preset["default_model"], api_key="")
        cfg.provider_keys["openai"] = "other-key"
        assert create_client(cfg, profile="gateway").api_key == ""

        cfg.provider_keys["infron"] = "gateway-key"
        client = create_client(cfg, profile="gateway")
        assert client.api_key == "gateway-key"
        assert client.api_style == "openai"
        assert client.base_url == "https://llm.onerouter.pro/v1"
        assert client.model == "openai/gpt-4o-mini"

    def test_both_empty_yields_empty(self):
        cfg = _cfg()
        cfg.active_profile = "local"
        assert create_client(cfg).api_key == ""

    def test_two_profiles_on_one_vendor_can_hold_different_keys(self):
        """Why keys live in the profile: ollama-local needs none while
        ollama-remote sits behind an authenticating gateway."""
        cfg = _cfg()
        cfg.profiles["remote"] = ProviderConfig(
            name="ollama", api_key="sk-remote",
            base_url="https://gpu.example.net/v1", model="qwen3:32b")
        cfg.active_profile = "local"
        assert create_client(cfg).api_key == ""
        cfg.active_profile = "remote"
        assert create_client(cfg).api_key == "sk-remote"


class TestParamLayering:
    """``profile.params`` is the only source of sampling parameters.

    ``cfg.model_params`` used to be underlaid beneath it. Nothing in the
    dialog could write that dict (it was read-only from there), so a
    parameter deleted in the Model Parameters table came straight back
    from the underlay on the next resolve, and two profiles naming the
    same model could not disagree about it. It is legacy now: still
    written to config.json, never read.
    """

    def test_profile_params_apply(self):
        cfg = _cfg()
        cfg.profiles["cloud"].params = {"temperature": 0.7}
        assert create_client(cfg).model_params["temperature"] == 0.7

    def test_legacy_model_params_are_not_read(self):
        cfg = _cfg()
        cfg.model_params = {"claude-sonnet-4-6": {"temperature": 0.7}}
        assert create_client(cfg).model_params == {}

    def test_a_key_removed_from_the_profile_stays_removed(self):
        """The reported defect. Migration copies model_params[model] into
        the profile, so for every upgraded user the same key sat in both
        stores; Remove deleted it from the profile only."""
        cfg = _cfg()
        cfg.active_profile = "local"
        cfg.model_params = {"qwen3:8b": {"top_k": 40, "top_p": 0.9}}
        cfg.profiles["local"].params = {"top_k": 40}  # top_p removed
        params = create_client(cfg).model_params
        assert "top_p" not in params
        assert params == {"top_k": 40}

    def test_two_profiles_on_one_model_keep_separate_params(self):
        """No shared namespace to reach — the structural claim profiles
        are for, which the underlay quietly falsified."""
        cfg = _cfg()
        cfg.profiles["a"] = ProviderConfig(
            name="ollama", base_url="http://localhost:11434/v1",
            model="qwen3:8b", params={"temperature": 0.1})
        cfg.profiles["b"] = ProviderConfig(
            name="ollama", base_url="http://localhost:11434/v1",
            model="qwen3:8b", params={"top_k": 5})
        cfg.utility_profiles["compaction"] = "a"
        cfg.utility_profiles["rerank"] = "b"
        assert create_client(cfg, "compaction").model_params == {
            "temperature": 0.1}
        assert create_client(cfg, "rerank").model_params == {"top_k": 5}

    def test_one_profile_params_never_leak_into_another(self):
        """Issue #30, now structural."""
        cfg = _cfg()
        cfg.utility_profiles["rerank"] = "local"
        assert create_client(cfg, "rerank").model_params["top_k"] == 40
        assert "top_k" not in create_client(cfg).model_params


class TestCallSiteOverrides:
    def test_defaults_come_from_config(self):
        cfg = _cfg()
        cfg.max_tokens = 8192
        cfg.temperature = 0.3
        client = create_client(cfg)
        assert client.max_tokens == 8192
        assert client.temperature == 0.3

    def test_overrides_win(self):
        """Job properties, not connection properties: the reranker wants
        1024 tokens and no thinking regardless of which profile it uses."""
        cfg = _cfg()
        cfg.max_tokens = 8192
        cfg.thinking = "extended"
        client = create_client(cfg, "rerank", max_tokens=1024,
                               temperature=0.0, thinking="off")
        assert client.max_tokens == 1024
        assert client.temperature == 0.0
        assert client.thinking == "off"


class TestCreateClientFromConfigIsUnchanged:
    """create_client_from_config() is now create_client() under the hood.
    Every existing call site still uses it until Tasks 5-6 convert them, so
    its observable output must match what the old hand-rolled version
    produced: provider/base_url/api_key/model straight from cfg.provider,
    max_tokens/temperature/thinking straight from cfg, and model_params
    from the active profile's own params."""

    def test_matches_the_pre_refactor_construction(self, monkeypatch):
        cfg = _cfg()
        cfg.max_tokens = 4096
        cfg.temperature = 0.5
        cfg.thinking = "on"
        cfg.provider.params = {"top_p": 0.8}
        monkeypatch.setattr("freecad_ai.config.get_config", lambda: cfg)

        client = create_client_from_config()

        assert client.provider_name == cfg.provider.name
        assert client.base_url == cfg.provider.base_url.rstrip("/")
        assert client.api_key == cfg.provider.api_key
        assert client.model == cfg.provider.model
        assert client.max_tokens == cfg.max_tokens
        assert client.temperature == cfg.temperature
        assert client.thinking == cfg.thinking
        assert client.model_params == cfg.provider.params


class TestResolveProfile:
    def test_returns_the_profile_object_itself(self):
        cfg = _cfg()
        assert resolve_profile(cfg) is cfg.profiles["cloud"]

    def test_named_utility_resolves_to_its_profile(self):
        cfg = _cfg()
        cfg.utility_profiles["skill_eval"] = "local"
        assert resolve_profile(cfg, "skill_eval") is cfg.profiles["local"]


class TestRerankerJobSettings:
    def test_reranker_settings_survive_the_move(self):
        """The old builder pinned max_tokens=1024, thinking off, and
        temperature from params defaulting to 0.0. Reranking is a
        classification job; those must not drift to the chat values."""
        cfg = _cfg()
        cfg.max_tokens = 8192
        cfg.thinking = "extended"
        cfg.utility_profiles["rerank"] = "local"
        cfg.profiles["local"].params = {"temperature": 0.1, "top_k": 20}
        params = dict(cfg.profiles["local"].params)
        client = create_client(cfg, "rerank", max_tokens=1024,
                               temperature=params.get("temperature", 0.0),
                               thinking="off")
        assert client.max_tokens == 1024
        assert client.thinking == "off"
        assert client.temperature == 0.1
        assert client.model_params == {"temperature": 0.1, "top_k": 20}


class TestResolveParams:
    def test_returns_a_fresh_dict_not_an_alias(self):
        from freecad_ai.llm.client import resolve_params
        cfg = _cfg()
        profile = cfg.profiles["local"]
        result = resolve_params(cfg, profile)
        result["top_k"] = 999
        result["new_key"] = "poison"
        assert profile.params == {"top_k": 40}

    def test_ignores_the_legacy_model_params_dict(self):
        from freecad_ai.llm.client import resolve_params
        cfg = _cfg()
        cfg.model_params = {"qwen3:8b": {"temperature": 0.5}}
        assert resolve_params(cfg, cfg.profiles["local"]) == {"top_k": 40}


class TestOutputCapResolution:
    """#103: call site > profile max_tokens row > cfg.max_tokens."""

    def _cfg(self, row):
        cfg = _cfg()
        cfg.max_tokens = 4096
        cfg.profiles["local"].params = {"top_k": 40, "max_tokens": row}
        cfg.active_profile = "local"
        return cfg

    def test_the_row_beats_the_global(self):
        assert create_client(self._cfg(16000)).max_tokens == 16000

    def test_the_call_site_beats_the_row(self):
        """The reranker's 1024 must survive a max_tokens: 32000 row."""
        client = create_client(self._cfg(32000), "rerank", max_tokens=1024)
        assert client.max_tokens == 1024

    def test_no_row_uses_the_global(self):
        assert create_client(_cfg()).max_tokens == AppConfig().max_tokens

    def test_the_row_is_not_sent_as_a_param(self):
        client = create_client(self._cfg(16000))
        assert client.model_params == {"top_k": 40}

    def test_the_profile_keeps_its_row(self):
        cfg = self._cfg(16000)
        create_client(cfg)
        assert cfg.profiles["local"].params["max_tokens"] == 16000

    def test_an_integral_float_is_accepted(self):
        client = create_client(self._cfg(8192.0))
        assert client.max_tokens == 8192
        assert isinstance(client.max_tokens, int)

    @pytest.mark.parametrize("bad", ["abc", 0, -5, True, 8192.5])
    def test_bad_rows_fall_back_with_a_warning(self, bad, caplog):
        caplog.set_level(logging.WARNING)
        client = create_client(self._cfg(bad))
        assert client.max_tokens == 4096
        assert "max_tokens" not in client.model_params
        assert 'in profile "local" ignored — not a positive integer' in caplog.text

    def test_the_warning_quotes_a_string_value(self, caplog):
        caplog.set_level(logging.WARNING)
        take_max_tokens_row({"max_tokens": "abc"}, "local")
        assert ('max_tokens row "abc" in profile "local" ignored'
                ' — not a positive integer') in caplog.text

    def test_the_utility_profile_row_applies_to_that_utility(self):
        cfg = _cfg()
        cfg.profiles["local"].params = {"max_tokens": 2000}
        cfg.utility_profiles["compaction"] = "local"
        assert create_client(cfg, "compaction").max_tokens == 2000
        assert create_client(cfg).max_tokens == cfg.max_tokens


class TestCreateClientForAProfile:
    """#104: the fallback walker asks for a profile by label."""

    def _cfg(self):
        from freecad_ai.config import AppConfig, ProviderConfig
        c = AppConfig()
        c.profiles = {
            "chat": ProviderConfig(name="anthropic", model="m-chat",
                                   base_url="https://api.anthropic.com"),
            "backup": ProviderConfig(name="ollama", model="m-backup",
                                     base_url="http://localhost:11434/v1",
                                     params={"max_tokens": 1234}),
        }
        c.active_profile = "chat"
        return c

    def test_profile_builds_that_profile(self):
        from freecad_ai.llm.client import create_client
        client = create_client(self._cfg(), profile="backup",
                               cache_key="conv_1")
        assert (client.provider_name, client.model) == ("ollama", "m-backup")
        assert client.max_tokens == 1234
        assert client.cache_key == "conv_1"

    def test_no_profile_is_todays_chat_client(self):
        from freecad_ai.llm.client import create_client
        assert create_client(self._cfg()).model == "m-chat"

    def test_an_unknown_profile_falls_back_to_the_active_one(self):
        from freecad_ai.llm.client import create_client
        assert create_client(self._cfg(), profile="gone").model == "m-chat"
