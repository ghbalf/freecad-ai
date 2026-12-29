"""Connect Trace: the approval flow and its row in the provider section."""

import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

from freecad_ai.llm import trace_engine  # noqa: E402

PENDING = {"device_code": "device-1", "user_code": "TULIP-42",
           "expires_in": 300, "interval": 0}


class _Gateway(HTTPServer):
    """Answers like Trace Engine on a free loopback port."""

    def __init__(self):
        super().__init__(("127.0.0.1", 0), _Handler)
        self.answers = []
        self.redirect = {}
        self.seen = []
        self.granted = {"access_token": "issued-key",
                        "base_url": f"http://127.0.0.1:{self.server_port}/v1"}


class _Handler(BaseHTTPRequestHandler):
    def do_POST(self):  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.seen.append((self.path, body))
        if self.path in self.server.redirect:
            self.send_response(302)
            self.send_header("Location", self.server.redirect[self.path])
            self.end_headers()
            return
        status, answer = ((200, PENDING) if self.path.endswith("authorization")
                          else self.server.answers.pop(0))
        self.send_response(status)
        self.end_headers()
        self.wfile.write(json.dumps(answer).encode())

    def do_GET(self):  # noqa: N802 -- only a followed redirect gets here
        self.server.seen.append((self.path, None))
        self.send_response(200)
        self.end_headers()

    def log_message(self, *args):
        pass


@pytest.fixture
def gateway(monkeypatch):
    server = _Gateway()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(trace_engine, "_read_port", lambda: server.server_port)
    monkeypatch.setattr(trace_engine, "_open_app", lambda: False)
    yield server
    server.shutdown()
    server.server_close()


class TestConnect:
    def test_approval_returns_the_address_and_key(self, gateway):
        gateway.answers = [(400, {"error": "authorization_pending"}),
                           (200, gateway.granted)]
        codes = []
        assert trace_engine.connect(codes.append, threading.Event()) == (
            gateway.granted["base_url"], "issued-key")
        assert codes == ["TULIP-42"]
        assert gateway.seen[0][1] == {"client_name": "FreeCAD AI"}
        assert gateway.seen[-1][1]["device_code"] == "device-1"

    @pytest.mark.parametrize("error, reason", [
        ("access_denied", "denied"), ("expired_token", "failed")])
    def test_a_refusal_says_why(self, gateway, error, reason):
        gateway.answers = [(400, {"error": error})]
        with pytest.raises(trace_engine.TraceEngineError) as e:
            trace_engine.connect(lambda code: None, threading.Event())
        assert e.value.reason == reason

    @pytest.mark.parametrize("base_url", [
        "http://192.168.1.9:47631/v1", "http://127.0.0.1.example.test/v1"])
    def test_only_this_computer_is_accepted(self, gateway, base_url):
        gateway.answers = [(200, {**gateway.granted, "base_url": base_url})]
        with pytest.raises(trace_engine.TraceEngineError):
            trace_engine.connect(lambda code: None, threading.Event())

    @pytest.mark.parametrize("path", [
        "/oauth/device_authorization", "/oauth/token"])
    def test_a_redirect_is_not_followed(self, gateway, path):
        gateway.redirect[path] = "/elsewhere"
        with pytest.raises(trace_engine.TraceEngineError):
            trace_engine.connect(lambda code: None, threading.Event())
        assert "/elsewhere" not in [p for p, _ in gateway.seen]

    def test_cancel_while_trace_engine_starts(self, monkeypatch):
        cancel = threading.Event()
        monkeypatch.setattr(trace_engine, "_read_port", lambda: None)
        monkeypatch.setattr(trace_engine, "_open_app",
                            lambda: cancel.set() or True)
        assert trace_engine.connect(pytest.fail, cancel) is None

    def test_cancel_while_asking_for_the_code(self, gateway, monkeypatch):
        cancel = threading.Event()
        monkeypatch.setattr(trace_engine, "_read_port",
                            lambda: cancel.set() or gateway.server_port)
        assert trace_engine.connect(pytest.fail, cancel) is None

    def test_not_installed(self, monkeypatch):
        monkeypatch.setattr(trace_engine, "_read_port", lambda: None)
        monkeypatch.setattr(trace_engine, "_open_app", lambda: False)
        with pytest.raises(trace_engine.TraceEngineError) as e:
            trace_engine.connect(pytest.fail, threading.Event())
        assert e.value.reason == "missing"


try:
    from PySide6 import QtWidgets
except ImportError:
    try:
        from PySide2 import QtWidgets
    except ImportError:
        QtWidgets = None


@pytest.mark.skipif(QtWidgets is None, reason="PySide6/PySide2 not available")
class TestTheRow:
    @pytest.fixture
    def section(self):
        from freecad_ai.config import AppConfig, ProviderConfig
        from freecad_ai.ui.provider_section import ProviderSection
        self.app = (QtWidgets.QApplication.instance()
                    or QtWidgets.QApplication([]))
        cfg = AppConfig()
        cfg.profiles = {
            "mine": ProviderConfig(name="trace-engine", base_url="", model=""),
            "cloud": ProviderConfig(name="anthropic", api_key="k1")}
        cfg.active_profile = "mine"
        s = ProviderSection()
        s.load(cfg)
        s.show()
        yield s
        s.close()
        s.deleteLater()

    def _wait_for(self, condition):
        deadline = time.monotonic() + 5
        while not condition():
            assert time.monotonic() < deadline, "the row did not change"
            self.app.processEvents()
            time.sleep(0.01)

    def test_it_shows_for_trace_engine_only(self, section):
        from freecad_ai.llm.providers import get_provider_names
        assert not section.trace_row.isHidden()
        section.provider_combo.setCurrentIndex(0)
        assert section.trace_row.isHidden()
        section.provider_combo.setCurrentIndex(
            get_provider_names().index("trace-engine"))
        assert not section.trace_row.isHidden()
        assert section.model_edit.text() == "default"

    def test_approval_fills_in_the_profile(self, section, monkeypatch):
        approve = threading.Event()

        def connect(on_code, cancel):
            on_code("TULIP-42")
            approve.wait(5)
            return "http://127.0.0.1:4100/v1", "issued-key"

        monkeypatch.setattr(trace_engine, "connect", connect)
        section.trace_btn.click()
        self._wait_for(lambda: "TULIP-42" in section.trace_status.text())
        approve.set()
        self._wait_for(lambda: section.api_key_edit.text() == "issued-key")
        profile = section.current_profile()
        assert (profile.base_url, profile.api_key) == (
            "http://127.0.0.1:4100/v1", "issued-key")

    @pytest.mark.parametrize("with_code", [False, True])
    @pytest.mark.parametrize("stop", ["button", "profile", "window"])
    def test_nothing_changes_after_a_stop(
            self, section, monkeypatch, stop, with_code):
        started, finished = threading.Event(), threading.Event()

        def connect(on_code, cancel):
            if with_code:
                on_code("TULIP-42")
            started.set()
            if cancel.wait(5):
                finished.set()
            return "http://127.0.0.1:4100/v1", "issued-key"

        monkeypatch.setattr(trace_engine, "connect", connect)
        section.trace_btn.click()
        assert started.wait(5)
        if with_code:
            self._wait_for(lambda: "TULIP-42" in section.trace_status.text())
        {"button": section.trace_btn.click,
         "profile": lambda: section.profile_combo.setCurrentIndex(1),
         "window": section.close}[stop]()
        assert finished.wait(5)
        section._poll_trace()
        assert not section._trace_timer.isActive()
        assert "issued-key" not in [
            p.api_key for p in section.profiles().values()]

    def test_not_installed_says_where_to_get_it(self, section, monkeypatch):
        def connect(on_code, cancel):
            raise trace_engine.TraceEngineError("missing")

        monkeypatch.setattr(trace_engine, "connect", connect)
        section.trace_btn.click()
        self._wait_for(
            lambda: trace_engine.DOWNLOAD_URL in section.trace_status.text())
