"""Tests for configuration system."""

import json
import os
import sys

import pytest

import freecad_ai.config as config_mod
from freecad_ai.config import (
    PROVIDER_PRESETS,
    AppConfig,
    ProviderConfig,
    get_config,
    load_config,
    reload_config,
    save_config,
    save_current_config,
)


class TestProviderConfig:
    def test_defaults(self):
        p = ProviderConfig()
        assert p.name == "anthropic"
        assert p.api_key == ""
        assert "anthropic" in p.base_url
        assert "claude" in p.model

    def test_apply_preset_ollama(self):
        p = ProviderConfig()
        p.apply_preset("ollama")
        assert p.name == "ollama"
        assert "localhost" in p.base_url
        assert p.model == "llama3"

    def test_apply_preset_openai(self):
        p = ProviderConfig()
        p.apply_preset("openai")
        assert p.name == "openai"
        assert "openai.com" in p.base_url

    def test_apply_preset_custom(self):
        p = ProviderConfig()
        p.apply_preset("custom")
        assert p.name == "custom"
        assert p.base_url == ""

    def test_apply_unknown_preset_keeps_existing(self):
        p = ProviderConfig(base_url="http://example.com", model="my-model")
        p.apply_preset("nonexistent")
        assert p.base_url == "http://example.com"
        assert p.model == "my-model"


class TestAppConfig:
    def test_defaults(self):
        c = AppConfig()
        assert c.mode == "plan"
        assert c.max_tokens == 4096
        assert c.temperature == 0.3
        assert c.auto_execute is False
        assert c.enable_tools is True
        assert c.thinking == "off"
        assert c.mcp_servers == []

    def test_to_dict_roundtrip(self):
        c = AppConfig()
        c.provider.apply_preset("ollama")
        c.max_tokens = 8192
        c.mcp_servers = [{"name": "test", "command": "echo"}]
        d = c.to_dict()
        c2 = AppConfig.from_dict(d)
        assert c2.provider.name == "ollama"
        assert c2.max_tokens == 8192
        assert len(c2.mcp_servers) == 1

    def test_from_dict_ignores_unknown_keys(self):
        d = {
            "provider": {"name": "anthropic", "api_key": "", "base_url": "", "model": ""},
            "unknown_field": "should be ignored",
            "mode": "act",
        }
        c = AppConfig.from_dict(d)
        assert c.mode == "act"
        assert not hasattr(c, "unknown_field")

    def test_from_dict_handles_empty_provider(self):
        d = {"mode": "plan"}
        c = AppConfig.from_dict(d)
        assert c.provider.name == "anthropic"  # default

    def test_from_dict_preserves_all_fields(self):
        original = AppConfig()
        original.mode = "act"
        original.temperature = 0.7
        original.thinking = "on"
        d = original.to_dict()
        restored = AppConfig.from_dict(d)
        assert restored.mode == "act"
        assert restored.temperature == 0.7
        assert restored.thinking == "on"

    def test_execution_timeout_default(self):
        # Issue #14: the execution timeout was hardcoded with no override. It is
        # now a configurable field (kept at the long-standing 30s default; the
        # real #14 fix was the sandbox no longer hanging — raising the budget
        # only helps genuinely-slow ops on large models).
        c = AppConfig()
        assert c.execution_timeout == 30

    def test_execution_timeout_roundtrip(self):
        c = AppConfig()
        c.execution_timeout = 180
        c2 = AppConfig.from_dict(c.to_dict())
        assert c2.execution_timeout == 180

    def test_chat_dock_state_defaults(self):
        c = AppConfig()
        assert c.chat_dock_floating is False
        assert c.chat_dock_area == "right"
        assert c.chat_dock_geometry == []
        assert c.chat_dock_tabified_with == []
        assert c.chat_dock_mw_state == ""

    def test_chat_dock_state_roundtrip(self):
        c = AppConfig()
        c.chat_dock_floating = True
        c.chat_dock_area = "left"
        c.chat_dock_geometry = [100, 200, 400, 600]
        c.chat_dock_tabified_with = ["Tasks", "ModelView"]
        c.chat_dock_mw_state = "aGVsbG8gd29ybGQ="  # base64 placeholder
        d = c.to_dict()
        c2 = AppConfig.from_dict(d)
        assert c2.chat_dock_floating is True
        assert c2.chat_dock_area == "left"
        assert c2.chat_dock_geometry == [100, 200, 400, 600]
        assert c2.chat_dock_tabified_with == ["Tasks", "ModelView"]
        assert c2.chat_dock_mw_state == "aGVsbG8gd29ybGQ="

    def test_keep_dock_on_workbench_switch_default(self):
        """Opt-in feature (#34): the dock hides on workbench switch by default."""
        assert AppConfig().keep_dock_on_workbench_switch is False

    def test_keep_dock_on_workbench_switch_roundtrip(self):
        """The keep-dock flag survives a JSON round-trip (#34/PR #35).

        A brand-new defaulted bool needs no migration seeding: from_dict
        falls back to the dataclass default when an older config JSON omits
        the key, and preserves it when present.
        """
        c = AppConfig()
        c.keep_dock_on_workbench_switch = True
        c2 = AppConfig.from_dict(c.to_dict())
        assert c2.keep_dock_on_workbench_switch is True
        # An older config missing the key deserializes to the default.
        legacy = AppConfig.from_dict({})
        assert legacy.keep_dock_on_workbench_switch is False

    def test_rerank_params_default_empty(self):
        """The reranker has its own param namespace, empty by default."""
        c = AppConfig()
        assert c.rerank_params == {}

    def test_rerank_params_roundtrip(self):
        """rerank_params survives a JSON round-trip independently of
        model_params — it must never collide with the main model's slot
        (issue #30: reranker save clobbered the main model's temperature)."""
        c = AppConfig()
        c.provider.model = "main-model"
        c.model_params = {"main-model": {"temperature": 0.8}}
        c.rerank_params = {"temperature": 0.0, "top_k": 20}
        c2 = AppConfig.from_dict(c.to_dict())
        assert c2.rerank_params == {"temperature": 0.0, "top_k": 20}
        # The main model's params are untouched by the reranker namespace.
        assert c2.model_params == {"main-model": {"temperature": 0.8}}


class TestProviderPresets:
    def test_all_presets_have_required_keys(self):
        for name, preset in PROVIDER_PRESETS.items():
            assert "base_url" in preset, f"{name} missing base_url"
            assert "default_model" in preset, f"{name} missing default_model"

    def test_known_presets_exist(self):
        from freecad_ai.llm.providers import PROVIDERS
        # PROVIDER_PRESETS should have exactly the same keys as PROVIDERS
        assert set(PROVIDER_PRESETS.keys()) == set(PROVIDERS.keys())

    def test_cloudflare_preset_defaults_to_a_tool_tested_model(self):
        """PR #74: the default must be a model tool calling was verified on.

        ``supports_tools`` is the sole source of truth for every non-Ollama
        provider — there is no runtime capability probe — so a default model
        that rejects the ``tools`` parameter makes Act mode fail with a 400
        instead of degrading. The contributor exercised the kimi model; the
        llama one it originally shipped was untested.
        """
        from freecad_ai.llm.providers import PROVIDERS
        assert (PROVIDER_PRESETS["cloudflare-workers-ai"]["default_model"]
                == "@cf/moonshotai/kimi-k2.7-code")
        # supports_tools lives only on the canonical dict: PROVIDER_PRESETS
        # is a four-field projection for the dialog's auto-fill.
        assert PROVIDERS["cloudflare-workers-ai"]["supports_tools"] is True

    def test_requesty_preset(self):
        """OpenAI-compatible gateway. Not in _LEGACY_PARAM_PROVIDERS: that
        tuple is the frozen pre-#99 index order, and no stored index can
        name a provider added after it."""
        from freecad_ai.config import _LEGACY_PARAM_PROVIDERS
        from freecad_ai.llm.providers import PROVIDERS
        assert (PROVIDER_PRESETS["requesty"]["base_url"]
                == "https://router.requesty.ai/v1")
        assert PROVIDERS["requesty"]["api_style"] == "openai"
        assert PROVIDERS["requesty"]["supports_tools"] is True
        assert "requesty" not in _LEGACY_PARAM_PROVIDERS

    def test_opper_preset(self):
        """OpenAI-compatible gateway. Not in _LEGACY_PARAM_PROVIDERS: that
        tuple is the frozen pre-#99 index order, and no stored index can
        name a provider added after it."""
        from freecad_ai.config import _LEGACY_PARAM_PROVIDERS
        from freecad_ai.llm.providers import PROVIDERS
        assert (PROVIDER_PRESETS["opper"]["base_url"]
                == "https://api.opper.ai/v3/compat")
        assert PROVIDERS["opper"]["api_style"] == "openai"
        assert PROVIDERS["opper"]["supports_tools"] is True
        # Opper's model ids are provider-prefixed; a bare name is not in
        # its catalogue (GET https://api.opper.ai/v3/models).
        assert (PROVIDERS["opper"]["default_model"]
                == "anthropic/claude-sonnet-5-5")
        assert "opper" not in _LEGACY_PARAM_PROVIDERS

    def test_anubis_router_preset(self):
        """OpenAI-compatible gateway. Not in _LEGACY_PARAM_PROVIDERS: that
        tuple is the frozen pre-#99 index order, and no stored index can
        name a provider added after it."""
        from freecad_ai.config import _LEGACY_PARAM_PROVIDERS
        from freecad_ai.llm.providers import PROVIDERS
        assert (PROVIDER_PRESETS["anubis-router"]["base_url"]
                == "https://api.anubisrouter.com/v1")
        assert PROVIDERS["anubis-router"]["api_style"] == "openai"
        assert PROVIDERS["anubis-router"]["supports_tools"] is True
        # Model ids are provider-prefixed; a bare name is not in the catalogue.
        assert (PROVIDERS["anubis-router"]["default_model"]
                == "anthropic/claude-sonnet-5.5")
        assert "anubis-router" not in _LEGACY_PARAM_PROVIDERS

    def test_github_preset_recommends_reranker(self):
        """Issue #10: GitHub Models has a small per-request input cap.

        The keyword reranker @ top_n=8 keeps Act-mode tool-call requests
        under that cap. The Settings dialog applies this on provider
        switch only when the reranker UI is still at factory defaults
        (so an explicit user choice is never overwritten).
        """
        gh = PROVIDER_PRESETS["github"]
        assert gh["default_rerank"] == {"method": "keyword", "top_n": 8}

    def test_default_rerank_is_empty_for_other_providers(self):
        """Only the github preset ships a reranker recommendation today.

        Other providers either have generous per-request limits (anthropic,
        openai-direct) or the right top_n is workload-dependent. Adding a
        recommendation elsewhere is intentional, not boilerplate.
        """
        for name, preset in PROVIDER_PRESETS.items():
            if name == "github":
                continue
            assert preset["default_rerank"] == {}, (
                f"{name} unexpectedly carries default_rerank — "
                f"add a justifying test or remove the preset entry."
            )


class TestSaveLoad:
    def test_save_and_load(self, tmp_config_dir):
        c = AppConfig()
        c.provider.apply_preset("ollama")
        c.max_tokens = 2048
        save_config(c)

        loaded = load_config()
        assert loaded.provider.name == "ollama"
        assert loaded.max_tokens == 2048

    @pytest.mark.skipif(os.name != "posix", reason="POSIX file modes")
    def test_config_file_is_private_to_its_owner(self, tmp_config_dir):
        """config.json can hold API keys and the MCP token; a umask of 002
        used to leave it 664, readable by every local user (#140)."""
        old = os.umask(0o002)
        try:
            save_config(AppConfig())
        finally:
            os.umask(old)
        assert os.stat(config_mod.CONFIG_FILE).st_mode & 0o777 == 0o600

    @pytest.mark.skipif(os.name != "posix", reason="POSIX file modes")
    def test_saving_tightens_an_existing_world_readable_file(self, tmp_config_dir):
        save_config(AppConfig())
        os.chmod(config_mod.CONFIG_FILE, 0o664)
        save_config(AppConfig())
        assert os.stat(config_mod.CONFIG_FILE).st_mode & 0o777 == 0o600

    def test_load_returns_defaults_when_no_file(self, tmp_config_dir):
        c = load_config()
        assert c.mode == "plan"
        assert c.provider.name == "anthropic"

    def test_new_install_compacts_above_64k(self, tmp_config_dir):
        """Tool schemas + system prompt alone are ~16.5k tokens, so the old
        20k default compacted after a few turns. New installs get 64k."""
        assert AppConfig().context_window == 64000
        assert load_config().context_window == 64000

    def test_existing_config_keeps_its_saved_threshold(self, tmp_config_dir):
        """The 64k default only applies to new installs: a config.json that
        already stores context_window keeps its value."""
        import freecad_ai.config as config_mod
        os.makedirs(os.path.dirname(config_mod.CONFIG_FILE), exist_ok=True)
        with open(config_mod.CONFIG_FILE, "w") as f:
            json.dump({"context_window": 20000}, f)
        assert load_config().context_window == 20000

    def test_load_seeds_rerank_params_from_legacy_override_slot(self, tmp_config_dir):
        """Migration: pre-namespace configs stored the reranker override
        model's params inside the shared model_params dict. Those params must
        still reach the reranker so override users don't silently lose them
        (issue #30 follow-up). They now land on the "rerank" profile, which is
        what create_client reads; the rerank_params field itself is legacy."""
        import freecad_ai.config as config_mod
        os.makedirs(os.path.dirname(config_mod.CONFIG_FILE), exist_ok=True)
        with open(config_mod.CONFIG_FILE, "w") as f:
            json.dump({
                "provider": {"name": "ollama", "model": "main-model"},
                "rerank_llm_model": "rr-model",
                "model_params": {"rr-model": {"temperature": 0.0, "top_k": 20}},
            }, f)
        c = load_config()
        assert c.profiles["rerank"].params == {"temperature": 0.0, "top_k": 20}
        assert c.utility_profiles["rerank"] == "rerank"

    def test_load_does_not_seed_rerank_params_in_inherit_mode(self, tmp_config_dir):
        """No reranker override model → nothing to migrate; rerank_params
        stays empty (inherit mode reads the main model's params at runtime)."""
        import freecad_ai.config as config_mod
        os.makedirs(os.path.dirname(config_mod.CONFIG_FILE), exist_ok=True)
        with open(config_mod.CONFIG_FILE, "w") as f:
            json.dump({
                "provider": {"name": "ollama", "model": "main-model"},
                "rerank_llm_model": "",
                "model_params": {"main-model": {"temperature": 0.7}},
            }, f)
        c = load_config()
        assert c.rerank_params == {}

    def test_load_keeps_existing_rerank_params_over_legacy_seed(self, tmp_config_dir):
        """Idempotent: a config already carrying rerank_params is not
        overwritten by the legacy model_params slot."""
        import freecad_ai.config as config_mod
        os.makedirs(os.path.dirname(config_mod.CONFIG_FILE), exist_ok=True)
        with open(config_mod.CONFIG_FILE, "w") as f:
            json.dump({
                "provider": {"name": "ollama", "model": "main-model"},
                "rerank_llm_model": "rr-model",
                "rerank_params": {"temperature": 0.2},
                "model_params": {"rr-model": {"temperature": 0.0, "top_k": 20}},
            }, f)
        c = load_config()
        assert c.rerank_params == {"temperature": 0.2}

    def test_load_returns_defaults_on_corrupt_json(self, tmp_config_dir):
        import freecad_ai.config as config_mod
        config_file = config_mod.CONFIG_FILE
        os.makedirs(os.path.dirname(config_file), exist_ok=True)
        with open(config_file, "w") as f:
            f.write("not valid json {{{")

        c = load_config()
        assert c.mode == "plan"  # defaults

    def test_load_returns_defaults_on_bad_types(self, tmp_config_dir):
        import freecad_ai.config as config_mod
        config_file = config_mod.CONFIG_FILE
        os.makedirs(os.path.dirname(config_file), exist_ok=True)
        with open(config_file, "w") as f:
            json.dump({"provider": "not a dict"}, f)

        c = load_config()
        assert isinstance(c, AppConfig)


class TestSingleton:
    def test_get_config_returns_same_instance(self, tmp_config_dir):
        c1 = get_config()
        c2 = get_config()
        assert c1 is c2

    def test_reload_config_creates_new_instance(self, tmp_config_dir):
        c1 = get_config()
        reload_config()
        c2 = get_config()
        assert c1 is not c2

    def test_save_current_config_writes_singleton(self, tmp_config_dir):
        c = get_config()
        c.mode = "act"
        save_current_config()

        loaded = load_config()
        assert loaded.mode == "act"

    def test_save_current_config_noop_when_no_singleton(self, tmp_config_dir):
        import freecad_ai.config as config_mod
        config_mod._config = None
        save_current_config()  # Should not raise


class TestParamStoreMigration:
    """#99: the preferences page writes config.json itself. A value changed
    there under an old version, and not yet mirrored, is applied once; the
    group is then removed, and its absence is the marker."""

    def _fake_param_group(self, ints=None, strings=None, bools=None):
        """Mimic the relevant parts of a FreeCAD ParamGet group object."""
        ints = dict(ints or {})
        strings = dict(strings or {})
        bools = dict(bools or {})

        class _FakeGroup:
            def GetInts(_self):  # noqa: N802 — mimicking FreeCAD camelCase
                return list(ints.keys())
            def GetStrings(_self):
                return list(strings.keys())
            def GetBools(_self):
                return list(bools.keys())
            def GetInt(_self, key, default=0):
                return ints.get(key, default)
            def GetString(_self, key, default=""):
                return strings.get(key, default)
            def GetBool(_self, key, default=False):
                return bools.get(key, default)
            def SetInt(_self, key, value):
                ints[key] = value
            def SetString(_self, key, value):
                strings[key] = value
            def SetBool(_self, key, value):
                bools[key] = value
            def RemInt(_self, key):
                ints.pop(key, None)
            def RemString(_self, key):
                strings.pop(key, None)
            def RemBool(_self, key):
                bools.pop(key, None)

        return _FakeGroup(), ints, strings, bools

    def _run(self, monkeypatch, group):
        removed = []

        def remove():
            removed.append(True)
            for store in self._stores:
                store.clear()

        monkeypatch.setattr(config_mod, "_get_param_group", lambda: group)
        monkeypatch.setattr(config_mod, "_remove_param_group", remove)
        return removed

    def _group(self, **kw):
        group, ints, strings, bools = self._fake_param_group(**kw)
        self._stores = (ints, strings, bools)
        return group

    def test_every_field_is_applied_saved_and_the_group_removed(
            self, tmp_config_dir, monkeypatch):
        group = self._group(
            ints={"ProviderIndex": 2, "ModeIndex": 1, "ThinkingIndex": 1,
                  "MaxTokens": 9000},
            strings={"Model": "qwen3:8b", "BaseUrl": "http://h:11434/v1",
                     "ApiKey": "sk-x"},
            bools={"EnableTools": False})
        removed = self._run(monkeypatch, group)
        cfg = config_mod.load_config()
        assert (cfg.provider.name, cfg.provider.model) == ("ollama", "qwen3:8b")
        assert cfg.provider.base_url == "http://h:11434/v1"
        assert cfg.provider.api_key == "sk-x"
        assert (cfg.mode, cfg.thinking) == ("act", "on")
        assert (cfg.max_tokens, cfg.enable_tools) == (9000, False)
        with open(config_mod.CONFIG_FILE) as f:
            assert "qwen3:8b" in f.read()
        assert removed == [True]

    def test_an_empty_group_is_a_no_op(self, tmp_config_dir, monkeypatch):
        removed = self._run(monkeypatch, self._group())
        config_mod.load_config()
        assert not os.path.exists(config_mod.CONFIG_FILE)
        assert removed == []

    def test_the_second_load_is_a_no_op(self, tmp_config_dir, monkeypatch):
        removed = self._run(monkeypatch, self._group(strings={"Model": "m"}))
        config_mod.load_config()
        mtime = os.path.getmtime(config_mod.CONFIG_FILE)
        config_mod.load_config()
        assert removed == [True]
        assert os.path.getmtime(config_mod.CONFIG_FILE) == mtime

    def test_no_provider_index_leaves_the_provider_alone(
            self, tmp_config_dir, monkeypatch):
        """#12: a missing key is not index 0."""
        self._run(monkeypatch, self._group(strings={"Model": "m"}))
        assert config_mod.load_config().provider.name == "anthropic"

    def test_out_of_range_indices_are_ignored(self, tmp_config_dir, monkeypatch):
        self._run(monkeypatch, self._group(
            ints={"ProviderIndex": 99, "ModeIndex": 99, "ThinkingIndex": 99}))
        cfg = config_mod.load_config()
        assert cfg.provider.name == "anthropic"
        assert cfg.mode == config_mod.AppConfig().mode
        assert cfg.thinking == config_mod.AppConfig().thinking

    def test_the_legacy_order_is_frozen(self, tmp_config_dir, monkeypatch):
        """Stored indices are positional: 11 was cloudflare before #97, 21
        is custom since #97. Reordering the registry must not move them."""
        self._run(monkeypatch, self._group(ints={"ProviderIndex": 21}))
        assert config_mod.load_config().provider.name == "custom"
        assert config_mod._LEGACY_PARAM_PROVIDERS[11] == "cloudflare-workers-ai"
        assert len(config_mod._LEGACY_PARAM_PROVIDERS) == 22

    def test_a_failed_save_keeps_the_group_for_next_time(
            self, tmp_config_dir, monkeypatch, caplog):
        """Review Focus 5: startup must not fail, and nothing is lost."""
        removed = self._run(monkeypatch, self._group(strings={"Model": "m"}))

        def disk_full(_cfg):
            raise OSError("No space left on device")

        monkeypatch.setattr(config_mod, "save_config", disk_full)
        cfg = config_mod.load_config()
        assert cfg.provider.model == "m"
        assert removed == []
        assert "No space left" in caplog.text

    def test_an_unparseable_config_file_is_left_untouched(
            self, tmp_config_dir, monkeypatch):
        """The migration must not replace a broken-but-repairable
        config.json with defaults -- skip it, and keep the group so it
        retries once the file is fixed."""
        with open(config_mod.CONFIG_FILE, "w") as f:
            f.write('{"mode": "act", "max_tokens": 16000,,}')
        before = open(config_mod.CONFIG_FILE, "rb").read()
        removed = self._run(monkeypatch, self._group(strings={"Model": "m"}))
        config_mod.load_config()
        with open(config_mod.CONFIG_FILE, "rb") as f:
            assert f.read() == before
        assert removed == []

    def test_outside_freecad_nothing_happens(self, tmp_config_dir):
        config_mod.load_config()          # _get_param_group() returns None
        assert not os.path.exists(config_mod.CONFIG_FILE)

    def test_saving_no_longer_touches_the_param_store(
            self, tmp_config_dir, monkeypatch):
        group = self._group()
        monkeypatch.setattr(config_mod, "_get_param_group", lambda: group)
        config_mod.save_config(config_mod.AppConfig())
        assert self._stores == ({}, {}, {})

    def test_remove_param_group_persists_user_cfg(self, monkeypatch):
        """RemGroup only edits the in-memory tree; without saveParameter
        the removed key -- the API key with it -- stays on disk until
        FreeCAD's next clean exit."""
        calls = []

        class _FakeModGroup:
            def RemGroup(_self, name):
                calls.append(("RemGroup", name))

        class _FakeFreeCAD:
            def ParamGet(_self, path):
                return _FakeModGroup()

            def saveParameter(_self):
                calls.append(("saveParameter",))

        monkeypatch.setitem(sys.modules, "FreeCAD", _FakeFreeCAD())
        config_mod._remove_param_group()
        assert calls == [("RemGroup", "FreeCADAI"), ("saveParameter",)]

    def test_group_handle_is_released_before_removal(
            self, tmp_config_dir, monkeypatch):
        """FreeCAD's RemGroup only detaches a group a Python handle still
        holds; the next save writes it back (found by the live probe)."""
        import gc
        import weakref
        refs = []

        def fresh_group():
            group = self._group(strings={"Model": "m"})
            refs.append(weakref.ref(group))
            return group

        alive_at_removal = []
        monkeypatch.setattr(config_mod, "_get_param_group", fresh_group)
        monkeypatch.setattr(
            config_mod, "_remove_param_group",
            lambda: (gc.collect(), alive_at_removal.append(refs[0]() is not None)))
        config_mod.load_config()
        assert alive_at_removal == [False]

    def test_missing_group_is_not_recreated(self, monkeypatch):
        """ParamGet creates a missing group, and FreeCAD writes it back to
        user.cfg at exit -- so every start would resurrect the retired
        store as an empty stub (found by the live probe on 1.1.1)."""
        paths = []

        class _FakeModGroup:
            def HasGroup(_self, name):
                return False

        class _FakeFreeCAD:
            def ParamGet(_self, path):
                paths.append(path)
                return _FakeModGroup()

        monkeypatch.setitem(sys.modules, "FreeCAD", _FakeFreeCAD())
        assert config_mod._get_param_group() is None
        assert paths == ["User parameter:BaseApp/Preferences/Mod"]


class TestConfigDirResolution:
    """Migration of config dir for issue #9.

    Pre-v0.13: workbench hardcoded ``~/.config/FreeCAD/FreeCADAI/``. v0.13.0+
    moves user data to ``<FreeCAD user config dir>/FreeCADAI/`` (on FreeCAD
    1.1+ Linux: ``~/.config/FreeCAD/v1-1/FreeCADAI/``) so the workbench
    config lives in the right XDG namespace (XDG_CONFIG_HOME) and follows
    FreeCAD's version-scoping convention.

    Migration is a one-shot rename-then-move: source candidate(s) → new
    target. A marker file blocks re-runs. A sweep on every launch renames
    any historical candidate that still has data to ``.duplicate-cleanup-<ts>/``
    to recover from an aborted/buggy prior migration.
    """

    @staticmethod
    def _stage_config_dir(tmp_path):
        """Set up a fake FreeCAD user config dir under tmp_path."""
        cfg = tmp_path / "config" / "FreeCAD" / "v1-1"
        cfg.mkdir(parents=True)
        return cfg

    @staticmethod
    def _stage_uad(tmp_path):
        """Set up a fake FreeCAD user app data dir under tmp_path (XDG_DATA_HOME)."""
        uad = tmp_path / "data" / "FreeCAD" / "v1-1"
        uad.mkdir(parents=True)
        return uad

    def test_legacy_config_dir_path(self):
        from freecad_ai.config import _legacy_config_dir
        assert _legacy_config_dir() == os.path.join(
            os.path.expanduser("~"), ".config", "FreeCAD", "FreeCADAI"
        )

    def test_get_freecad_user_app_data_dir_returns_none_outside_freecad(self):
        """Pytest can't import FreeCAD — function should return None, not raise."""
        from freecad_ai.config import _get_freecad_user_app_data_dir
        assert _get_freecad_user_app_data_dir() is None

    def test_new_target_dir_is_user_config_slash_freecadai(self, tmp_path):
        """Target sits at ``<user config dir>/FreeCADAI/`` — under
        XDG_CONFIG_HOME (where settings belong), version-scoped, top-level
        in the FreeCAD config dir alongside FreeCAD's own ``FreeCAD.conf``."""
        from freecad_ai.config import _new_target_dir
        from unittest.mock import patch

        cfg = self._stage_config_dir(tmp_path)
        with patch(
            "freecad_ai.config._get_freecad_user_config_dir",
            return_value=str(cfg),
        ):
            assert _new_target_dir() == str(cfg / "FreeCADAI")

    def test_new_target_dir_returns_none_when_freecad_unavailable(self):
        from freecad_ai.config import _new_target_dir
        from unittest.mock import patch

        with patch(
            "freecad_ai.config._get_freecad_user_config_dir",
            return_value=None,
        ):
            assert _new_target_dir() is None

    def test_get_freecad_user_config_dir_falls_back_to_version_derivation(
        self, tmp_path, monkeypatch
    ):
        """When FreeCAD.getUserConfigDir() doesn't exist (e.g. older FreeCAD
        APIs), derive ``$XDG_CONFIG_HOME/FreeCAD/v<M>-<m>/`` from
        FreeCAD.Version()."""
        from freecad_ai.config import _get_freecad_user_config_dir

        fake_xdg = tmp_path / "xdg-config"
        fake_xdg.mkdir()
        monkeypatch.setenv("XDG_CONFIG_HOME", str(fake_xdg))

        class _FakeFreeCAD:
            @staticmethod
            def Version():
                return ["1", "1", "1", "20260414", "Unknown", "...", "...", "..."]
            # Note: no getUserConfigDir — forces fallback path

        monkeypatch.setitem(__import__("sys").modules, "FreeCAD", _FakeFreeCAD)
        result = _get_freecad_user_config_dir()
        assert result == str(fake_xdg / "FreeCAD" / "v1-1")

    def test_historical_candidate_paths_orders_pre_release_before_legacy(
        self, tmp_path
    ):
        """v0.13.0-alpha pre-release wrote to ``<UAD>/FreeCADAI/`` (under
        XDG_DATA_HOME, the wrong namespace) only on the maintainer's machine.
        Listed first so its data wins over the legacy unversioned ~/.config
        path if both exist (the pre-release write is more recent)."""
        from freecad_ai.config import _historical_candidate_paths
        from unittest.mock import patch

        uad = self._stage_uad(tmp_path)
        with patch(
            "freecad_ai.config._get_freecad_user_app_data_dir",
            return_value=str(uad),
        ):
            paths = _historical_candidate_paths()
        assert paths[0] == str(uad / "FreeCADAI")  # pre-release intermediate
        assert paths[-1] == os.path.join(
            os.path.expanduser("~"), ".config", "FreeCAD", "FreeCADAI"
        )  # legacy unversioned

    def test_resolve_config_dir_honors_env_var(self, tmp_path, monkeypatch):
        from freecad_ai.config import _resolve_config_dir
        custom = tmp_path / "custom-config"
        monkeypatch.setenv("FREECAD_AI_CONFIG_DIR", str(custom))
        result = _resolve_config_dir()
        assert result == str(custom)
        assert os.path.isdir(result)

    def test_resolve_config_dir_falls_back_to_legacy_outside_freecad(
        self, tmp_path, monkeypatch
    ):
        """When FreeCAD isn't importable (pytest), use the legacy unversioned
        path with no migration. Tests must not touch the real legacy dir."""
        from freecad_ai.config import _resolve_config_dir
        from unittest.mock import patch

        monkeypatch.delenv("FREECAD_AI_CONFIG_DIR", raising=False)
        with patch(
            "freecad_ai.config._get_freecad_user_config_dir",
            return_value=None,
        ):
            result = _resolve_config_dir()
        assert result == os.path.join(
            os.path.expanduser("~"), ".config", "FreeCAD", "FreeCADAI"
        )

    def test_migrate_fresh_install_creates_target_and_marker(self, tmp_path):
        """No data anywhere — create empty target with marker."""
        from freecad_ai.config import _ACTIVE_MARKER_FILE, _migrate_to_target

        target = tmp_path / "Mod" / "FreeCADAI"
        # Candidates that don't exist
        legacy = tmp_path / "legacy" / "FreeCADAI"
        prerelease = tmp_path / "uad" / "FreeCADAI"

        _migrate_to_target([str(prerelease), str(legacy)], str(target))

        assert target.is_dir()
        assert (target / _ACTIVE_MARKER_FILE).exists()
        assert not legacy.exists()
        assert not prerelease.exists()

    def test_migrate_legacy_only_moves_to_target(self, tmp_path):
        """Standard pre-v0.13 user: only the legacy unversioned dir has data.
        Move it to the new target. Legacy ceases to exist."""
        from freecad_ai.config import _ACTIVE_MARKER_FILE, _migrate_to_target

        legacy = tmp_path / "config" / "FreeCAD" / "FreeCADAI"
        legacy.mkdir(parents=True)
        (legacy / "config.json").write_text('{"mode": "act"}')
        (legacy / "conversations").mkdir()
        (legacy / "conversations" / "abc123.json").write_text("[]")

        prerelease = tmp_path / "uad" / "FreeCADAI"  # doesn't exist
        target = tmp_path / "uad" / "Mod" / "FreeCADAI"

        _migrate_to_target([str(prerelease), str(legacy)], str(target))

        assert target.is_dir()
        assert (target / "config.json").read_text() == '{"mode": "act"}'
        assert (target / "conversations" / "abc123.json").exists()
        assert (target / _ACTIVE_MARKER_FILE).exists()
        assert not legacy.exists()
        assert not prerelease.exists()

    def test_migrate_picks_first_candidate_with_content_and_sweeps_others(
        self, tmp_path
    ):
        """Maintainer's recovery case: both ``<UAD>/FreeCADAI/`` (from buggy
        v0.13.0-alpha pre-release) and ``~/.config/FreeCAD/FreeCADAI/`` (legacy)
        have content. The pre-release path wins as source (priority order);
        the legacy path is renamed to ``.duplicate-cleanup``."""
        from freecad_ai.config import (
            _ACTIVE_MARKER_FILE,
            _DUPLICATE_CLEANUP_SUFFIX,
            _migrate_to_target,
        )

        prerelease = tmp_path / "uad" / "FreeCADAI"
        prerelease.mkdir(parents=True)
        (prerelease / "config.json").write_text('{"src": "prerelease"}')

        legacy = tmp_path / "config" / "FreeCAD" / "FreeCADAI"
        legacy.mkdir(parents=True)
        (legacy / "config.json").write_text('{"src": "legacy"}')

        target = tmp_path / "uad" / "Mod" / "FreeCADAI"
        _migrate_to_target([str(prerelease), str(legacy)], str(target))

        # Source moved to target
        assert (target / "config.json").read_text() == '{"src": "prerelease"}'
        assert (target / _ACTIVE_MARKER_FILE).exists()
        assert not prerelease.exists()
        # Legacy renamed as duplicate-cleanup backup
        assert not legacy.exists()
        legacy_backup = legacy.parent / f"FreeCADAI{_DUPLICATE_CLEANUP_SUFFIX}"
        assert legacy_backup.is_dir()
        assert (legacy_backup / "config.json").read_text() == '{"src": "legacy"}'

    def test_migrate_renames_existing_target_without_marker(self, tmp_path):
        """Edge case: something exists at target without our marker (manual
        placement, weird setup). Rename to .pre-v0.13-snapshot before moving."""
        from freecad_ai.config import (
            _ACTIVE_MARKER_FILE,
            _SNAPSHOT_BACKUP_SUFFIX,
            _migrate_to_target,
        )

        legacy = tmp_path / "config" / "FreeCADAI"
        legacy.mkdir(parents=True)
        (legacy / "config.json").write_text('{"src": "legacy"}')

        target = tmp_path / "uad" / "Mod" / "FreeCADAI"
        target.mkdir(parents=True)
        (target / "config.json").write_text('{"unexpected": true}')

        _migrate_to_target([str(legacy)], str(target))

        # Pre-existing target preserved with snapshot suffix
        snapshot = target.parent / f"FreeCADAI{_SNAPSHOT_BACKUP_SUFFIX}"
        assert snapshot.is_dir()
        assert (snapshot / "config.json").read_text() == '{"unexpected": true}'
        # Legacy data is now at target
        assert (target / "config.json").read_text() == '{"src": "legacy"}'
        assert (target / _ACTIVE_MARKER_FILE).exists()

    def test_migrate_collision_safe_with_timestamp_suffix(self, tmp_path):
        """Pre-existing .pre-v0.13-snapshot AND .duplicate-cleanup dirs (from
        a prior aborted migration) get a timestamp suffix appended on rerun
        so no data is overwritten."""
        from freecad_ai.config import (
            _DUPLICATE_CLEANUP_SUFFIX,
            _SNAPSHOT_BACKUP_SUFFIX,
            _migrate_to_target,
        )

        # Set up: legacy, prerelease both have content; target has stale data.
        legacy = tmp_path / "config" / "FreeCADAI"
        legacy.mkdir(parents=True)
        (legacy / "marker.txt").write_text("legacy v2")
        prerelease = tmp_path / "uad" / "FreeCADAI"
        prerelease.mkdir(parents=True)
        (prerelease / "marker.txt").write_text("prerelease v2")

        target = tmp_path / "uad" / "Mod" / "FreeCADAI"
        target.mkdir(parents=True)
        (target / "marker.txt").write_text("stale v2")

        # Stale prior backups
        prior_snapshot = target.parent / f"FreeCADAI{_SNAPSHOT_BACKUP_SUFFIX}"
        prior_snapshot.mkdir()
        (prior_snapshot / "marker.txt").write_text("prior snapshot v1")
        prior_dup = legacy.parent / f"FreeCADAI{_DUPLICATE_CLEANUP_SUFFIX}"
        prior_dup.mkdir()
        (prior_dup / "marker.txt").write_text("prior dup v1")

        _migrate_to_target([str(prerelease), str(legacy)], str(target))

        # Prior backups preserved untouched
        assert (prior_snapshot / "marker.txt").read_text() == "prior snapshot v1"
        assert (prior_dup / "marker.txt").read_text() == "prior dup v1"
        # New backups created with timestamp suffix — both prior + new coexist
        snapshot_siblings = [
            p.name for p in target.parent.iterdir()
            if p.name.startswith(f"FreeCADAI{_SNAPSHOT_BACKUP_SUFFIX}")
        ]
        dup_siblings = [
            p.name for p in legacy.parent.iterdir()
            if p.name.startswith(f"FreeCADAI{_DUPLICATE_CLEANUP_SUFFIX}")
        ]
        assert len(snapshot_siblings) == 2
        assert len(dup_siblings) == 2

    def test_migrate_skips_marker_only_dir_as_source(self, tmp_path):
        """A candidate that only contains the marker file (and nothing else)
        is NOT a real source — skip and try next candidate. Avoids picking
        up an empty placeholder dir that a prior bad migration left behind."""
        from freecad_ai.config import _ACTIVE_MARKER_FILE, _migrate_to_target

        # Pre-release path: only contains a stale marker, no real data
        prerelease = tmp_path / "uad" / "FreeCADAI"
        prerelease.mkdir(parents=True)
        (prerelease / _ACTIVE_MARKER_FILE).write_text("stale marker")

        # Legacy path: real data
        legacy = tmp_path / "config" / "FreeCADAI"
        legacy.mkdir(parents=True)
        (legacy / "config.json").write_text('{"src": "legacy"}')

        target = tmp_path / "uad" / "Mod" / "FreeCADAI"
        _migrate_to_target([str(prerelease), str(legacy)], str(target))

        # Legacy was moved (not the marker-only prerelease)
        assert (target / "config.json").read_text() == '{"src": "legacy"}'
        assert not legacy.exists()

    def test_resolve_skips_migration_when_marker_exists_but_still_sweeps(
        self, tmp_path, monkeypatch
    ):
        """When marker exists at target, no full migration runs — but the
        sweep still fires on every launch and renames any historical
        candidate that still has content. Recovers from a buggy prior
        migration that left duplicates."""
        from freecad_ai.config import (
            _ACTIVE_MARKER_FILE,
            _DUPLICATE_CLEANUP_SUFFIX,
            _resolve_config_dir,
        )
        from unittest.mock import patch

        monkeypatch.delenv("FREECAD_AI_CONFIG_DIR", raising=False)
        cfg = self._stage_config_dir(tmp_path)
        uad = self._stage_uad(tmp_path)
        target = cfg / "FreeCADAI"
        target.mkdir()
        (target / _ACTIVE_MARKER_FILE).write_text("already migrated")
        (target / "config.json").write_text('{"src": "target"}')

        # Stale duplicate at the legacy unversioned location (from a buggy
        # copy-based migration in the v0.13.0-alpha pre-release)
        fake_legacy = tmp_path / "fake-home" / ".config" / "FreeCAD" / "FreeCADAI"
        fake_legacy.mkdir(parents=True)
        (fake_legacy / "config.json").write_text("stale duplicate from copy migration")

        with patch(
            "freecad_ai.config._get_freecad_user_config_dir",
            return_value=str(cfg),
        ), patch(
            "freecad_ai.config._get_freecad_user_app_data_dir",
            return_value=str(uad),
        ), patch(
            "freecad_ai.config._legacy_config_dir",
            return_value=str(fake_legacy),
        ):
            result = _resolve_config_dir()

        assert result == str(target)
        # Target untouched
        assert (target / "config.json").read_text() == '{"src": "target"}'
        # Stale duplicate renamed out of the way
        assert not fake_legacy.exists()
        legacy_backup = fake_legacy.parent / f"FreeCADAI{_DUPLICATE_CLEANUP_SUFFIX}"
        assert legacy_backup.is_dir()
        assert (legacy_backup / "config.json").read_text() == "stale duplicate from copy migration"

    def test_resolve_leaves_another_versions_active_dir_alone(
        self, tmp_path, monkeypatch
    ):
        """#191: on FreeCAD 1.0.x the legacy unversioned path IS the active
        config dir (1.0 has no version folders), and it carries the marker.
        A 1.1+ start must not sweep it, or 1.0.x loses its settings at every
        1.1+ start. An unmarked legacy dir is still swept (previous test)."""
        from freecad_ai.config import _ACTIVE_MARKER_FILE, _resolve_config_dir
        from unittest.mock import patch

        monkeypatch.delenv("FREECAD_AI_CONFIG_DIR", raising=False)
        cfg = self._stage_config_dir(tmp_path)
        uad = self._stage_uad(tmp_path)
        target = cfg / "FreeCADAI"
        target.mkdir()
        (target / _ACTIVE_MARKER_FILE).write_text("1.1 active")

        v10_dir = tmp_path / "fake-home" / ".config" / "FreeCAD" / "FreeCADAI"
        v10_dir.mkdir(parents=True)
        (v10_dir / _ACTIVE_MARKER_FILE).write_text("1.0 active")
        (v10_dir / "config.json").write_text('{"src": "1.0"}')

        with patch(
            "freecad_ai.config._get_freecad_user_config_dir",
            return_value=str(cfg),
        ), patch(
            "freecad_ai.config._get_freecad_user_app_data_dir",
            return_value=str(uad),
        ), patch(
            "freecad_ai.config._legacy_config_dir",
            return_value=str(v10_dir),
        ):
            result = _resolve_config_dir()

        assert result == str(target)
        assert (v10_dir / "config.json").read_text() == '{"src": "1.0"}'
        assert not list(v10_dir.parent.glob("FreeCADAI.duplicate-cleanup*"))

    def test_migrate_copies_another_versions_active_dir(self, tmp_path):
        """#191: a first 1.1+ start takes its settings from 1.0.x's active
        (marked) dir, but must copy them: moving would leave 1.0.x empty."""
        from freecad_ai.config import _ACTIVE_MARKER_FILE, _migrate_to_target

        v10_dir = tmp_path / "config" / "FreeCAD" / "FreeCADAI"
        v10_dir.mkdir(parents=True)
        (v10_dir / _ACTIVE_MARKER_FILE).write_text("1.0 active")
        (v10_dir / "config.json").write_text('{"src": "1.0"}')
        target = tmp_path / "config" / "FreeCAD" / "v1-1" / "FreeCADAI"

        _migrate_to_target([str(tmp_path / "uad" / "FreeCADAI"), str(v10_dir)], str(target))

        assert (target / "config.json").read_text() == '{"src": "1.0"}'
        assert (target / _ACTIVE_MARKER_FILE).exists()
        assert (v10_dir / "config.json").read_text() == '{"src": "1.0"}'
        assert (v10_dir / _ACTIVE_MARKER_FILE).exists()

    def test_resolve_no_op_when_marker_present_and_no_stale_legacy(
        self, tmp_path, monkeypatch
    ):
        """Steady state: marker present, no leftover candidates. Resolution
        returns target without touching the filesystem at all."""
        from freecad_ai.config import _ACTIVE_MARKER_FILE, _resolve_config_dir
        from unittest.mock import patch

        monkeypatch.delenv("FREECAD_AI_CONFIG_DIR", raising=False)
        cfg = self._stage_config_dir(tmp_path)
        uad = self._stage_uad(tmp_path)
        target = cfg / "FreeCADAI"
        target.mkdir()
        (target / _ACTIVE_MARKER_FILE).write_text("already migrated")
        (target / "config.json").write_text('{"mode": "act"}')

        # Legacy points somewhere that doesn't exist
        fake_legacy = tmp_path / "doesnt-exist" / "FreeCADAI"

        with patch(
            "freecad_ai.config._get_freecad_user_config_dir",
            return_value=str(cfg),
        ), patch(
            "freecad_ai.config._get_freecad_user_app_data_dir",
            return_value=str(uad),
        ), patch(
            "freecad_ai.config._legacy_config_dir",
            return_value=str(fake_legacy),
        ):
            marker_mtime_before = (target / _ACTIVE_MARKER_FILE).stat().st_mtime
            result = _resolve_config_dir()
            marker_mtime_after = (target / _ACTIVE_MARKER_FILE).stat().st_mtime

        assert result == str(target)
        assert marker_mtime_before == marker_mtime_after  # marker not rewritten

    def test_resolve_runs_full_migration_then_marker_blocks_rerun(
        self, tmp_path, monkeypatch
    ):
        """End-to-end: first call moves first-priority candidate → target,
        sweeps remaining candidates, drops marker. Second call is a no-op
        (no candidates left, marker present)."""
        from freecad_ai.config import (
            _ACTIVE_MARKER_FILE,
            _DUPLICATE_CLEANUP_SUFFIX,
            _resolve_config_dir,
        )
        from unittest.mock import patch

        monkeypatch.delenv("FREECAD_AI_CONFIG_DIR", raising=False)

        # Maintainer-recovery scenario: data at both the v0.13.0-alpha
        # pre-release path (UAD/FreeCADAI) AND the legacy unversioned path.
        # Pre-release wins as migration source.
        cfg = self._stage_config_dir(tmp_path)
        uad = self._stage_uad(tmp_path)
        prerelease = uad / "FreeCADAI"
        prerelease.mkdir()
        (prerelease / "config.json").write_text('{"src": "prerelease"}')

        fake_legacy = tmp_path / "fake-home" / ".config" / "FreeCAD" / "FreeCADAI"
        fake_legacy.mkdir(parents=True)
        (fake_legacy / "config.json").write_text('{"src": "legacy"}')

        target = cfg / "FreeCADAI"

        with patch(
            "freecad_ai.config._get_freecad_user_config_dir",
            return_value=str(cfg),
        ), patch(
            "freecad_ai.config._get_freecad_user_app_data_dir",
            return_value=str(uad),
        ), patch(
            "freecad_ai.config._legacy_config_dir",
            return_value=str(fake_legacy),
        ):
            first = _resolve_config_dir()
            assert first == str(target)
            assert (target / _ACTIVE_MARKER_FILE).exists()
            assert (target / "config.json").read_text() == '{"src": "prerelease"}'
            assert not prerelease.exists()
            assert not fake_legacy.exists()
            # Legacy was swept (not deleted, not pure-moved — renamed for safety)
            legacy_backup = fake_legacy.parent / f"FreeCADAI{_DUPLICATE_CLEANUP_SUFFIX}"
            assert legacy_backup.is_dir()
            assert (legacy_backup / "config.json").read_text() == '{"src": "legacy"}'

            marker_mtime = (target / _ACTIVE_MARKER_FILE).stat().st_mtime
            second = _resolve_config_dir()
            assert second == str(target)
            assert (target / _ACTIVE_MARKER_FILE).stat().st_mtime == marker_mtime


class TestPruneOldestFiles:
    def test_prunes_oldest_by_mtime(self, tmp_path):
        from freecad_ai.config import prune_oldest_files

        for i in range(5):
            p = tmp_path / f"f{i}.json"
            p.write_text("{}")
            os.utime(p, (1000.0 + i, 1000.0 + i))
        # Mtime order f0 < f1 < f2 < f3 < f4 (newest)

        deleted = prune_oldest_files(str(tmp_path), lambda n: n.endswith(".json"), keep=2)
        assert deleted == 3

        remaining = sorted(p.name for p in tmp_path.iterdir())
        assert remaining == ["f3.json", "f4.json"]

    def test_pattern_filter(self, tmp_path):
        from freecad_ai.config import prune_oldest_files

        for i in range(3):
            (tmp_path / f"keep-{i}.txt").write_text("x")
            (tmp_path / f"prune-{i}.json").write_text("{}")

        prune_oldest_files(str(tmp_path), lambda n: n.endswith(".json"), keep=1)

        remaining = sorted(p.name for p in tmp_path.iterdir())
        # All 3 .txt kept, only newest .json kept.
        assert "keep-0.txt" in remaining
        assert "keep-1.txt" in remaining
        assert "keep-2.txt" in remaining
        assert sum(1 for n in remaining if n.endswith(".json")) == 1

    def test_below_cap_short_circuits(self, tmp_path):
        from freecad_ai.config import prune_oldest_files

        for i in range(3):
            (tmp_path / f"f{i}.json").write_text("{}")
        deleted = prune_oldest_files(str(tmp_path), lambda n: n.endswith(".json"), keep=10)
        assert deleted == 0
        assert len(list(tmp_path.iterdir())) == 3

    def test_missing_directory_is_noop(self, tmp_path):
        from freecad_ai.config import prune_oldest_files
        deleted = prune_oldest_files(str(tmp_path / "does-not-exist"), lambda n: True, keep=0)
        assert deleted == 0

    def test_age_cap_deletes_files_older_than_threshold(self, tmp_path):
        import time as _time

        from freecad_ai.config import prune_oldest_files

        now = _time.time()
        # 3 old files (~10 days), 2 recent (~1 day).
        for i in range(3):
            p = tmp_path / f"old-{i}.json"
            p.write_text("{}")
            old = now - (10 * 86400)
            os.utime(p, (old, old))
        for i in range(2):
            p = tmp_path / f"new-{i}.json"
            p.write_text("{}")
            recent = now - (1 * 86400)
            os.utime(p, (recent, recent))

        # keep=0 disables count cap; only age cap fires.
        deleted = prune_oldest_files(
            str(tmp_path), lambda n: n.endswith(".json"), keep=0, max_age_days=7
        )
        assert deleted == 3
        remaining = sorted(p.name for p in tmp_path.iterdir())
        assert remaining == ["new-0.json", "new-1.json"]

    def test_count_and_age_caps_combine(self, tmp_path):
        import time as _time

        from freecad_ai.config import prune_oldest_files

        now = _time.time()
        # 5 files: 2 within both caps, 1 over count, 2 over age.
        # mtime order (newest → oldest): a, b, c, d, e
        for name, age_days in [
            ("a", 0.5),
            ("b", 1.0),
            ("c", 2.0),
            ("d", 10.0),  # over age
            ("e", 20.0),  # over age
        ]:
            p = tmp_path / f"{name}.json"
            p.write_text("{}")
            mtime = now - (age_days * 86400)
            os.utime(p, (mtime, mtime))

        # keep=2 → c, d, e are over count. age=7 → d, e are over age.
        # Union deleted: c, d, e. Survivors: a, b.
        deleted = prune_oldest_files(
            str(tmp_path), lambda n: n.endswith(".json"), keep=2, max_age_days=7
        )
        assert deleted == 3
        remaining = sorted(p.name for p in tmp_path.iterdir())
        assert remaining == ["a.json", "b.json"]

    def test_zero_caps_disable_pruning(self, tmp_path):
        from freecad_ai.config import prune_oldest_files

        for i in range(5):
            (tmp_path / f"f{i}.json").write_text("{}")
        deleted = prune_oldest_files(
            str(tmp_path), lambda n: n.endswith(".json"), keep=0, max_age_days=0
        )
        assert deleted == 0
        assert len(list(tmp_path.iterdir())) == 5


class TestLogsDir:
    def test_logs_dir_lives_under_config_dir(self):
        """Regression: session logs must follow CONFIG_DIR migrations.

        v0.13.0-alpha shipped with hardcoded ~/.config/FreeCAD/FreeCADAI/logs
        in chat_widget.py — the migration moved the rest of the workbench
        config but session logs continued writing to the legacy path. Asserting
        the constant relationship here ensures any future config-dir change
        carries logs along automatically.
        """
        from freecad_ai import config

        assert config.LOGS_DIR == os.path.join(config.CONFIG_DIR, "logs")

    def test_ensure_dirs_creates_logs_dir(self, tmp_config_dir):
        """_ensure_dirs() must create LOGS_DIR alongside the others."""
        from freecad_ai import config
        config._ensure_dirs()
        assert os.path.isdir(config.LOGS_DIR)


def test_max_tool_turns_default():
    from freecad_ai.config import AppConfig
    assert AppConfig().max_tool_turns == 30


def test_dangerous_skip_safety_default():
    from freecad_ai.config import AppConfig
    assert AppConfig().dangerous_skip_safety is False


def test_new_fields_roundtrip():
    from freecad_ai.config import AppConfig
    cfg = AppConfig(max_tool_turns=0, dangerous_skip_safety=True)
    restored = AppConfig.from_dict(cfg.to_dict())
    assert restored.max_tool_turns == 0
    assert restored.dangerous_skip_safety is True


def test_mcp_server_address_defaults():
    from freecad_ai.config import AppConfig
    cfg = AppConfig()
    assert cfg.mcp_server_host == "127.0.0.1"
    assert cfg.mcp_server_port == 3000


def test_mcp_server_address_roundtrip():
    from freecad_ai.config import AppConfig
    cfg = AppConfig(mcp_server_host="0.0.0.0", mcp_server_port=8080)
    restored = AppConfig.from_dict(cfg.to_dict())
    assert restored.mcp_server_host == "0.0.0.0"
    assert restored.mcp_server_port == 8080


def test_mcp_server_allowed_hosts_defaults_to_empty():
    """Empty means "let the transport pick", which is today's behaviour.

    A non-empty default would be handed to SSEServerTransport as an explicit
    allowlist, skipping the branch that rejects a wildcard bind (#60/#66).
    """
    from freecad_ai.config import AppConfig
    assert AppConfig().mcp_server_allowed_hosts == []


def test_mcp_server_auth_token_defaults_to_empty():
    """Empty means "no token configured", which leaves the server exactly as
    unauthenticated as before this field existed (#59): opt-in, not on by
    default.
    """
    from freecad_ai.config import AppConfig
    assert AppConfig().mcp_server_auth_token == ""


def test_mcp_server_auth_token_roundtrip():
    from freecad_ai.config import AppConfig
    cfg = AppConfig(mcp_server_auth_token="s3cr3t")
    restored = AppConfig.from_dict(cfg.to_dict())
    assert restored.mcp_server_auth_token == "s3cr3t"


class TestConfigListeners:
    """#99: one refresh path after the dialog or the preferences page saves."""

    def test_a_listener_is_called(self):
        from freecad_ai.config import add_config_listener, notify_config_changed
        calls = []
        add_config_listener(lambda: calls.append(1))
        notify_config_changed()
        assert calls == [1]

    def test_a_removed_listener_is_not_called(self):
        from freecad_ai.config import (
            add_config_listener, notify_config_changed, remove_config_listener)
        calls = []
        fn = lambda: calls.append(1)  # noqa: E731
        add_config_listener(fn)
        remove_config_listener(fn)
        notify_config_changed()
        assert calls == []

    def test_removing_an_unknown_listener_is_harmless(self):
        from freecad_ai.config import remove_config_listener
        remove_config_listener(lambda: None)

    def test_adding_twice_calls_once(self):
        from freecad_ai.config import add_config_listener, notify_config_changed
        calls = []
        fn = lambda: calls.append(1)  # noqa: E731
        add_config_listener(fn)
        add_config_listener(fn)
        notify_config_changed()
        assert calls == [1]

    def test_a_raising_listener_does_not_block_the_others(self, caplog):
        from freecad_ai.config import add_config_listener, notify_config_changed
        calls = []

        def boom():
            raise RuntimeError("deleted Qt object")

        add_config_listener(boom)
        add_config_listener(lambda: calls.append(1))
        notify_config_changed()
        assert calls == [1]
        assert "deleted Qt object" in caplog.text

    def test_a_listener_may_remove_itself_while_being_notified(self):
        from freecad_ai.config import (
            add_config_listener, notify_config_changed, remove_config_listener)
        calls = []

        def once():
            calls.append("once")
            remove_config_listener(once)

        add_config_listener(once)
        add_config_listener(lambda: calls.append("other"))
        notify_config_changed()
        notify_config_changed()
        assert calls == ["once", "other", "other"]


class TestProfileContextWindow:
    """#103: a profile may carry its own compaction threshold."""

    def test_defaults_to_none(self):
        assert ProviderConfig().context_window is None

    def test_an_old_profile_without_the_key_loads_none(self):
        from freecad_ai.config import _profile_from_dict
        assert _profile_from_dict({"name": "ollama"}).context_window is None

    def test_a_small_hand_edit_is_kept(self):
        from freecad_ai.config import _profile_from_dict
        assert _profile_from_dict({"context_window": 3000}).context_window == 3000

    @pytest.mark.parametrize("bad", ["x", 0, -1, True, 2.5])
    def test_bad_values_load_as_none_with_a_warning(self, bad, caplog):
        from freecad_ai.config import _profile_from_dict
        assert _profile_from_dict({"context_window": bad}).context_window is None
        assert "context_window" in caplog.text

    def test_null_and_3000_survive_a_save(self, tmp_config_dir):
        c = AppConfig()
        c.profiles = {"a": ProviderConfig(context_window=None),
                      "b": ProviderConfig(context_window=3000)}
        c.active_profile = "a"
        save_config(c)
        with open(config_mod.CONFIG_FILE) as f:
            raw = json.load(f)
        assert raw["profiles"]["a"]["context_window"] is None
        loaded = load_config()
        assert loaded.profiles["a"].context_window is None
        assert loaded.profiles["b"].context_window == 3000


class TestCompactionThreshold:
    def _cfg(self):
        c = AppConfig()
        c.context_window = 20000
        c.profiles = {"chat": ProviderConfig(context_window=150000),
                      "cheap": ProviderConfig(context_window=8000)}
        c.active_profile = "chat"
        c.utility_profiles = {"compaction": "cheap"}
        return c

    def test_comes_from_the_active_profile_not_the_compaction_one(self):
        from freecad_ai.config import compaction_threshold
        assert compaction_threshold(self._cfg()) == 150000

    def test_none_falls_back_to_the_global_value(self):
        from freecad_ai.config import compaction_threshold
        c = self._cfg()
        c.profiles["chat"].context_window = None
        assert compaction_threshold(c) == 20000


class TestFallbackProfiles:
    """#104: one global ordered list of profiles to try."""

    def _data(self, fallback):
        return {
            "profiles": {"chat": {"name": "anthropic"},
                         "local": {"name": "ollama"},
                         "cloud": {"name": "openai"}},
            "active_profile": "chat",
            "fallback_profiles": fallback,
        }

    def test_defaults_to_empty(self):
        assert AppConfig().fallback_profiles == []

    def test_order_survives_a_save(self, tmp_config_dir):
        c = AppConfig.from_dict(self._data(["cloud", "local"]))
        save_config(c)
        assert load_config().fallback_profiles == ["cloud", "local"]

    def test_unknown_labels_are_dropped_with_a_warning(self, caplog):
        c = AppConfig.from_dict(self._data(["gone", "local"]))
        assert c.fallback_profiles == ["local"]
        assert 'fallback profile "gone" dropped — no such profile' in caplog.text

    def test_duplicates_keep_the_first(self):
        c = AppConfig.from_dict(self._data(["local", "cloud", "local"]))
        assert c.fallback_profiles == ["local", "cloud"]

    def test_the_active_profile_is_kept(self):
        c = AppConfig.from_dict(self._data(["chat", "local"]))
        assert c.fallback_profiles == ["chat", "local"]

    @pytest.mark.parametrize("bad", ["local", None, {"a": 1}, [["x"]]])
    def test_a_malformed_value_loads_as_empty_or_filtered(self, bad):
        assert AppConfig.from_dict(self._data(bad)).fallback_profiles == []


class TestProfileCapabilities:
    def test_vision_override_beats_detection(self):
        from freecad_ai.config import profile_supports_vision
        p = ProviderConfig(name="ollama", vision_detected=True,
                           vision_override=False)
        assert profile_supports_vision(p) is False

    def test_tools_detection_beats_the_provider_flag(self):
        from freecad_ai.config import profile_supports_tools
        p = ProviderConfig(name="anthropic", tools_detected=False)
        assert profile_supports_tools(p) is False

    def test_the_properties_still_read_the_active_profile(self):
        c = AppConfig()
        c.profiles = {"a": ProviderConfig(name="ollama", vision_override=True)}
        c.active_profile = "a"
        assert c.supports_vision is True
