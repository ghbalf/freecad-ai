"""Ask Trace Engine on this computer for a key, once the user approves it there.

The OAuth device flow against a loopback server. Trace Engine's own notes:
https://github.com/YourTraceApps/trace-engine/tree/main/kit
"""

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from ..utils.proc import hidden_process_kwargs

DOWNLOAD_URL = "https://www.yourtraceapp.com/engine/"
_OPEN_URL = "traceengine://connect"
_DEVICE_GRANT = "urn:ietf:params:oauth:grant-type:device_code"
_START_TIMEOUT = 20.0


class TraceEngineError(Exception):
    """Not connected. ``reason`` is "missing", "denied" or "failed"."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """The device code and the key never leave this computer."""

    def redirect_request(self, *args, **kwargs):
        return None


# No proxy either: one cannot reach this computer's loopback address.
_opener = urllib.request.build_opener(
    urllib.request.ProxyHandler({}), _NoRedirect)


def connect(on_code, cancel):
    """Wait for approval; return ``(base_url, key)``, or None when cancelled.

    ``on_code`` gets the code the user compares; ``cancel`` is a
    threading.Event.
    """
    try:
        port = _find_port(cancel)
        if port is None:
            return None
        status, pending = _post(port, "/oauth/device_authorization",
                                {"client_name": "FreeCAD AI"})
        if status != 200:
            raise TraceEngineError("failed")
        if cancel.is_set():
            return None
        on_code(str(pending["user_code"]))
        return _wait_for_approval(port, pending, cancel)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        raise TraceEngineError("failed") from e


def _wait_for_approval(port, pending, cancel):
    deadline = time.monotonic() + float(pending.get("expires_in", 300))
    interval = float(pending.get("interval", 1))
    while not cancel.is_set() and time.monotonic() < deadline:
        # Trace Engine holds this request for up to 10 seconds.
        status, answer = _post(port, "/oauth/token", {
            "grant_type": _DEVICE_GRANT,
            "device_code": pending["device_code"]})
        if cancel.is_set():
            return None
        if status == 200:
            base_url, key = str(answer["base_url"]), str(answer["access_token"])
            address = urlsplit(base_url)
            if (address.scheme, address.hostname) != ("http", "127.0.0.1"):
                break
            return base_url, key
        error = answer.get("error")
        if error == "access_denied":
            raise TraceEngineError("denied")
        if error == "slow_down":
            interval += 1.0
        elif error != "authorization_pending":
            break
        cancel.wait(interval)
    if cancel.is_set():
        return None
    raise TraceEngineError("failed")


def _post(port, path, body):
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"})
    try:
        with _opener.open(request, timeout=30) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as e:
        with e:
            return e.code, json.loads(e.read())


def _find_port(cancel):
    port = _read_port()
    if port is not None:
        return port
    if _open_app():
        deadline = time.monotonic() + _START_TIMEOUT
        while time.monotonic() < deadline:
            if cancel.wait(0.5):
                return None
            port = _read_port()
            if port is not None:
                return port
    if cancel.is_set():
        return None
    raise TraceEngineError("missing")


def _state_dir():
    if sys.platform == "darwin":
        return os.path.expanduser("~/Library/Application Support/TraceEngine")
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    else:
        base = (os.environ.get("XDG_CONFIG_HOME")
                or os.path.expanduser("~/.config"))
    return os.path.join(base, "TraceEngine")


def _read_port():
    """Trace Engine writes its port here while it runs."""
    try:
        with open(os.path.join(_state_dir(), "gateway.json"),
                  encoding="utf-8") as f:
            return int(json.load(f)["port"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _open_app():
    """Start Trace Engine through its link; False when nothing handles it."""
    try:
        if sys.platform == "win32":
            os.startfile(_OPEN_URL)
            return True
        command = "open" if sys.platform == "darwin" else "xdg-open"
        return subprocess.run(
            [command, _OPEN_URL], capture_output=True, timeout=10,
            **hidden_process_kwargs()).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False
