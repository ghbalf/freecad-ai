"""Auto-capture viewport feedback gating (needs FreeCAD's bundled PySide6)."""

from types import SimpleNamespace
from unittest.mock import MagicMock

from freecad_ai.ui import chat_widget as cw


def _worker(describe_fn=None, capture_result=None):
    capture = MagicMock(return_value=capture_result or {
        "success": True,
        "images": [{"mimeType": "image/png", "data": "ZmFrZQ=="}],
        "error": "",
    })
    worker = SimpleNamespace(
        describe_fn=describe_fn,
        _execute_tool_on_main_thread=capture,
    )
    return worker, capture


def test_vision_enabled_captures_after_change(monkeypatch):
    monkeypatch.setattr(cw, "get_config", lambda: SimpleNamespace(
        supports_vision=True, viewport_resolution="medium"))
    worker, capture = _worker()
    blocks = cw._LLMWorker._capture_viewport_after_change(worker)
    capture.assert_called_once()
    assert blocks == [{"type": "image", "media_type": "image/png",
                       "data": "ZmFrZQ=="}]


def test_no_vision_and_no_fallback_skips_capture(monkeypatch):
    monkeypatch.setattr(cw, "get_config", lambda: SimpleNamespace(
        supports_vision=False, viewport_resolution="medium"))
    worker, capture = _worker()
    assert cw._LLMWorker._capture_viewport_after_change(worker) == []
    capture.assert_not_called()


def test_vision_fallback_describe_fn_enables_capture(monkeypatch):
    monkeypatch.setattr(cw, "get_config", lambda: SimpleNamespace(
        supports_vision=False, viewport_resolution="medium"))
    worker, capture = _worker(describe_fn=lambda data_url: "a box")
    blocks = cw._LLMWorker._capture_viewport_after_change(worker)
    capture.assert_called_once()
    assert blocks and blocks[0]["type"] == "image"
