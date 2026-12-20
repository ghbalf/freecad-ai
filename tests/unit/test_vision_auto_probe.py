"""Vision capability is probed once on the first image-bearing send.

A model that supports vision but was never tested (``vision_detected`` is
None) used to have its attached images stripped at send time, because the
unprobed capability reads as "no vision". The send path now asks the model
once and persists the answer. A probe that fails must leave the capability
unknown rather than record a false negative.
"""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

try:
    import PySide6  # noqa: F401
except ImportError:
    try:
        import PySide2  # noqa: F401
    except ImportError:
        pytest.skip("PySide6/PySide2 not available", allow_module_level=True)

from freecad_ai.config import AppConfig  # noqa: E402
from freecad_ai.llm.client import LLMClient, LLMError  # noqa: E402
from freecad_ai.ui import chat_widget as cw  # noqa: E402

W = cw.ChatDockWidget


def _fake_dock():
    return SimpleNamespace(_refresh_image_controls=MagicMock())


class TestEnsureVisionCapability:
    def test_probes_and_persists_when_unknown(self, monkeypatch):
        cfg = AppConfig()
        cfg.provider.vision_detected = None
        cfg.provider.vision_override = None
        client = SimpleNamespace(vision_probe=MagicMock(return_value=True))
        monkeypatch.setattr(
            "freecad_ai.llm.client.create_client", lambda c: client)
        saved = MagicMock()
        monkeypatch.setattr(cw, "save_current_config", saved)
        dock = _fake_dock()

        W._ensure_vision_capability(dock, cfg)

        client.vision_probe.assert_called_once_with(
            raise_on_error=True, timeout=15)
        assert cfg.provider.vision_detected is True
        saved.assert_called_once()
        dock._refresh_image_controls.assert_called_once()

    def test_known_capability_does_not_probe(self, monkeypatch):
        cfg = AppConfig()
        cfg.provider.vision_detected = False
        created = MagicMock()
        monkeypatch.setattr(
            "freecad_ai.llm.client.create_client", created)
        dock = _fake_dock()

        W._ensure_vision_capability(dock, cfg)

        created.assert_not_called()
        dock._refresh_image_controls.assert_not_called()

    def test_override_wins_over_probe(self, monkeypatch):
        cfg = AppConfig()
        cfg.provider.vision_detected = None
        cfg.provider.vision_override = False
        created = MagicMock()
        monkeypatch.setattr(
            "freecad_ai.llm.client.create_client", created)
        dock = _fake_dock()

        W._ensure_vision_capability(dock, cfg)

        created.assert_not_called()

    def test_probe_error_leaves_capability_unknown(self, monkeypatch):
        cfg = AppConfig()
        cfg.provider.vision_detected = None
        cfg.provider.vision_override = None
        client = SimpleNamespace(
            vision_probe=MagicMock(side_effect=LLMError("network down")))
        monkeypatch.setattr(
            "freecad_ai.llm.client.create_client", lambda c: client)
        saved = MagicMock()
        monkeypatch.setattr(cw, "save_current_config", saved)
        dock = _fake_dock()

        W._ensure_vision_capability(dock, cfg)

        assert cfg.provider.vision_detected is None
        saved.assert_not_called()
        dock._refresh_image_controls.assert_not_called()


def _client():
    return LLMClient(provider_name="openai", base_url="http://example.invalid",
                     api_key="k", model="m")


class TestVisionProbeFlags:
    def test_probe_error_raises_when_asked(self, monkeypatch):
        client = _client()
        monkeypatch.setattr(
            client, "send", MagicMock(side_effect=LLMError("boom")))
        with pytest.raises(LLMError):
            client.vision_probe(raise_on_error=True)
        # Default swallows it and answers False, as Test Connection expects.
        assert client.vision_probe() is False

    def test_timeout_is_applied_and_restored(self, monkeypatch):
        client = _client()
        seen = {}

        def fake_send(messages, system=""):
            seen["timeout"] = client._request_timeout_override
            return "123"

        monkeypatch.setattr(client, "send", fake_send)

        client.vision_probe(timeout=7)

        assert seen["timeout"] == 7
        assert client._request_timeout_override is None

    def test_no_timeout_keeps_the_default(self, monkeypatch):
        client = _client()
        seen = {}

        def fake_send(messages, system=""):
            seen["timeout"] = client._request_timeout_override
            return "123"

        monkeypatch.setattr(client, "send", fake_send)

        client.vision_probe()

        assert seen["timeout"] is None
