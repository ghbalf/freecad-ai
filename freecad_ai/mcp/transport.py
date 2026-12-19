"""Transports for MCP communication.

StdioClientTransport — manages a subprocess MCP server (client side).
StdioServerTransport — reads stdin / writes stdout (server side).
HTTPServerTransport — serves MCP over HTTP: Streamable HTTP and HTTP+SSE.
"""

import hmac
import json
import logging
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from http.server import HTTPServer, BaseHTTPRequestHandler
from socketserver import ThreadingMixIn
from typing import Any, Callable

from . import protocol
from ..utils.proc import hidden_process_kwargs

logger = logging.getLogger(__name__)


def validate_modern_headers(headers, msg):
    """Return a JSON-RPC error when the mirrored headers disagree with the
    body, or None when they agree.

    2026-07-28 mirrors selected body fields into headers so an intermediary
    can route, authorize or rate-limit without parsing the body. That only
    holds if the two always say the same thing: a request whose header names
    one tool and whose body names another is how a policy layer in front of
    this server gets walked past. So a mismatch is a MUST-reject, not a
    preference for one source over the other.

    Reads each mirrored header with ``.get_all()`` where available (guarded,
    since a caller may pass a plain mapping) rather than ``.get()`` alone.
    ``.get()`` on an ``email.message.Message`` silently returns only the
    FIRST occurrence of a repeated header, so a smuggled second copy would
    validate or not purely on which one comes first — and intermediaries
    disagree on that (nginx keeps the first, Envoy joins duplicates with a
    comma, some WAFs keep the last). A duplicate is therefore rejected
    outright rather than resolved by picking one: there is no rule for
    "use the first" that every intermediary in front of us also follows,
    so any such rule would just relocate the bypass.

    Module level, not a method of the nested RequestHandler: that class is
    built inside HTTPServerTransport._make_server() and cannot be reached
    without binding a socket.
    """
    msg_id = msg.get("id")

    def mismatch(text):
        return protocol.make_error(msg_id, protocol.HEADER_MISMATCH, text)

    get_all = getattr(headers, "get_all", None)
    if get_all is not None:
        for name in (protocol.HEADER_PROTOCOL_VERSION, protocol.HEADER_METHOD,
                     protocol.HEADER_NAME):
            if len(get_all(name) or ()) > 1:
                return mismatch("Header %s appears more than once." % name)

    version = protocol.request_protocol_version(msg)
    header_version = headers.get(protocol.HEADER_PROTOCOL_VERSION)
    if header_version is None:
        return mismatch("Missing required MCP-Protocol-Version header.")
    if header_version != version:
        return mismatch(
            "Header mismatch: MCP-Protocol-Version %r does not match the %r "
            "in params._meta." % (header_version, version))

    method = msg.get("method", "")
    header_method = headers.get(protocol.HEADER_METHOD)
    if header_method is None:
        return mismatch("Missing required Mcp-Method header.")
    if header_method != method:
        return mismatch(
            "Header mismatch: Mcp-Method %r does not match the body's method "
            "%r." % (header_method, method))

    if method == "tools/call":
        raw_name = headers.get(protocol.HEADER_NAME)
        if raw_name is None:
            return mismatch("Missing required Mcp-Name header on tools/call.")
        wanted = (msg.get("params") or {}).get("name")
        decoded_name = protocol.decode_header_value(raw_name)
        if decoded_name is None or decoded_name != wanted:
            return mismatch(
                "Header mismatch: Mcp-Name %r does not name the tool the body "
                "calls (%r)." % (raw_name, wanted))

    return None


# 2026-07-28 maps these onto HTTP so an intermediary can act on them without
# parsing the body. Legacy answers 200-with-error for everything, so this map
# is applied only to a modern response.
MODERN_ERROR_STATUS = {
    protocol.METHOD_NOT_FOUND: 404,
    protocol.HEADER_MISMATCH: 400,
    protocol.MISSING_REQUIRED_CLIENT_CAPABILITY: 400,
    protocol.UNSUPPORTED_PROTOCOL_VERSION: 400,
}


def _status_for(response, modern):
    """The HTTP status a JSON-RPC response travels under."""
    if not modern or "error" not in response:
        return 200
    return MODERN_ERROR_STATUS.get(response["error"].get("code"), 200)


def _iter_sse_events(fp):
    """Yield (event, data) tuples from a streaming SSE file object.

    Parses the subset of the text/event-stream format MCP uses: ``event:`` and
    ``data:`` fields terminated by a blank line. Multiple ``data:`` lines join
    with a newline. Comment lines (leading ``:``) and other fields (``id:``,
    ``retry:``) are ignored. The event name defaults to ``"message"`` when only
    ``data`` is present.
    """
    event = None
    data_lines = []
    for raw in fp:
        line = raw.decode("utf-8") if isinstance(raw, bytes) else raw
        line = line.rstrip("\n").rstrip("\r")
        if line == "":
            if data_lines:
                yield (event or "message", "\n".join(data_lines))
            event = None
            data_lines = []
            continue
        if line.startswith(":"):
            continue
        field, _, value = line.partition(":")
        if value.startswith(" "):
            value = value[1:]
        if field == "event":
            event = value
        elif field == "data":
            data_lines.append(value)
    # A trailing frame with no terminating blank line is dropped (matches the
    # wire convention that events are terminated by a blank line).


class _RequestCorrelator:
    """Matches asynchronous JSON-RPC responses to blocked callers by id.

    Used by ``SSEClientTransport`` (whose replies arrive on a separate reader
    thread). ``StdioClientTransport`` keeps its own equivalent inline copy.
    """

    def __init__(self):
        self._pending = {}   # id -> {"event": Event, "response": dict|None}
        self._lock = threading.Lock()
        self._next_id = 1

    def next_id(self):
        with self._lock:
            rid = self._next_id
            self._next_id += 1
        return rid

    def register(self, req_id):
        event = threading.Event()
        with self._lock:
            self._pending[req_id] = {"event": event, "response": None}
        return event

    def resolve(self, msg):
        msg_id = msg.get("id")
        if msg_id is None:
            return
        with self._lock:
            entry = self._pending.get(msg_id)
            if entry is not None:
                entry["response"] = msg
                entry["event"].set()

    def wait(self, req_id, event, timeout):
        if not event.wait(timeout):
            with self._lock:
                self._pending.pop(req_id, None)
            raise TimeoutError(f"MCP request id={req_id} timed out after {timeout}s")
        with self._lock:
            entry = self._pending.pop(req_id)
        return entry["response"]

    def cancel(self, req_id):
        with self._lock:
            self._pending.pop(req_id, None)

    def fail_all(self, error):
        with self._lock:
            for entry in self._pending.values():
                entry["response"] = error
                entry["event"].set()


class StdioClientTransport:
    """Manages a subprocess MCP server via stdin/stdout pipes."""

    def __init__(self, command: list[str], env: dict | None = None):
        self._command = command
        self._env = env
        self._process: subprocess.Popen | None = None
        self._reader_thread: threading.Thread | None = None
        self._pending: dict[Any, dict] = {}  # id -> {"event": Event, "response": dict|None}
        self._lock = threading.Lock()
        self._next_id = 1
        self._running = False

    def start(self):
        """Launch the subprocess and start the reader thread."""
        import os
        env = os.environ.copy()

        # FreeCAD's AppImage sets PYTHONHOME/PYTHONPATH to its bundled
        # Python, which breaks any subprocess that uses a different Python.
        # Strip these so the subprocess inherits a clean environment.
        for key in ("PYTHONHOME", "PYTHONPATH"):
            env.pop(key, None)

        # Restore a sane PATH — the AppImage prepends its own bin dirs.
        # Keep system paths so npx/node/python3 are findable.
        path = env.get("PATH", "")
        clean_parts = [p for p in path.split(os.pathsep)
                       if ".mount_FreeCA" not in p]
        if clean_parts:
            env["PATH"] = os.pathsep.join(clean_parts)

        if self._env:
            env.update(self._env)

        self._process = subprocess.Popen(
            self._command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
            # An MCP server speaks over the pipes above; on Windows a console
            # window would be both useless and visible.
            **hidden_process_kwargs(),
        )
        self._running = True
        self._reader_thread = threading.Thread(target=self._read_loop, daemon=True)
        self._reader_thread.start()

    def send_request(self, method: str, params: dict | None = None,
                     timeout: float = 30, headers: dict | None = None) -> dict:
        """Send a JSON-RPC request and wait for the matching response.

        ``headers`` is accepted and ignored: stdio has no header channel, and
        the modern era carries everything it needs in params._meta.
        """
        with self._lock:
            req_id = self._next_id
            self._next_id += 1

        event = threading.Event()
        with self._lock:
            self._pending[req_id] = {"event": event, "response": None}

        msg = protocol.make_request(method, params, id=req_id)
        self._write(msg)

        if not event.wait(timeout):
            with self._lock:
                self._pending.pop(req_id, None)
            raise TimeoutError(f"MCP request '{method}' timed out after {timeout}s")

        with self._lock:
            entry = self._pending.pop(req_id)
        return entry["response"]

    def send_notification(self, method: str, params: dict | None = None,
                          headers: dict | None = None):
        """Send a JSON-RPC notification (fire-and-forget)."""
        msg = protocol.make_notification(method, params)
        self._write(msg)

    def _write(self, msg: dict):
        """Write a JSON-RPC message to the subprocess stdin."""
        if self._process and self._process.stdin:
            data = protocol.encode(msg)
            self._process.stdin.write(data)
            self._process.stdin.flush()

    def _read_loop(self):
        """Background thread: read stdout line-by-line, match responses."""
        while self._running and self._process and self._process.stdout:
            try:
                line = self._process.stdout.readline()
                if not line:
                    break
                text = line.decode("utf-8").strip()
                if not text:
                    continue
                msg = protocol.decode(text)
            except (json.JSONDecodeError, UnicodeDecodeError):
                continue
            except Exception:
                break

            # Match response to pending request by id
            msg_id = msg.get("id")
            if msg_id is not None:
                with self._lock:
                    entry = self._pending.get(msg_id)
                    if entry:
                        entry["response"] = msg
                        entry["event"].set()

        self._running = False
        # The pipe closed underneath us (server crashed or was killed). Fail
        # every request still waiting, instead of leaving each caller to sit
        # out its full timeout for an answer that can never come.
        self._fail_pending("MCP server closed the connection")

    def _fail_pending(self, reason: str):
        with self._lock:
            for entry in self._pending.values():
                if entry["response"] is None:
                    entry["response"] = protocol.make_error(
                        None, protocol.INTERNAL_ERROR, reason
                    )
                    entry["event"].set()

    def stop(self):
        """Terminate the subprocess."""
        self._running = False
        if self._process:
            try:
                self._process.terminate()
                self._process.wait(timeout=5)
            except Exception:
                try:
                    self._process.kill()
                except Exception:
                    pass
            self._process = None

        # Unblock any pending requests
        with self._lock:
            for entry in self._pending.values():
                entry["response"] = protocol.make_error(
                    None, protocol.INTERNAL_ERROR, "Transport stopped"
                )
                entry["event"].set()
            self._pending.clear()

    @property
    def is_alive(self) -> bool:
        return self._running and self._process is not None and self._process.poll() is None


def _as_json_rpc(body):
    """Parse these bytes as a JSON-RPC message, or return None."""
    try:
        msg = protocol.decode(body.decode("utf-8"))
    except (json.JSONDecodeError, ValueError, UnicodeDecodeError):
        return None
    return msg if isinstance(msg, dict) and msg.get("jsonrpc") == "2.0" else None


class _ReplayedResponse:
    """An HTTPError body re-presented with the response API _post's caller uses.

    HTTPError is readable exactly once, and we have to read it to find out
    whether it is JSON-RPC at all, so the bytes travel alongside it. Only the
    members StreamableHTTPClientTransport.send_request touches are provided:
    headers, read and close. An error status always carries application/json,
    never text/event-stream, so the SSE-iteration branch is never reached.
    """

    def __init__(self, err, body):
        self.headers = err.headers
        self._body = body

    def read(self):
        return self._body

    def close(self):
        pass


class SSEClientTransport:
    """Client transport speaking the legacy MCP HTTP+SSE protocol.

    ``start()`` opens ``GET <url>`` as a streaming response on a reader thread,
    reads the advertised ``endpoint`` event, then POSTs JSON-RPC requests to
    that endpoint; responses arrive back over the GET stream and are matched by
    id via ``_RequestCorrelator``.
    """

    def __init__(self, url, headers=None, *, ssl_context=None,
                 connect_timeout=30, read_timeout=None):
        self._url = url
        self._headers = dict(headers or {})
        self._ssl_context = ssl_context
        self._connect_timeout = connect_timeout
        self._read_timeout = read_timeout
        self._correlator = _RequestCorrelator()
        # Negotiated MCP revision, latched by MCPClient after initialize. A
        # client MUST send it on every later request as of 2025-06-18.
        self.protocol_version = None
        self._resp = None
        self._reader_thread = None
        self._endpoint_url = None
        self._endpoint_ready = threading.Event()
        self._running = False

    def start(self):
        req = urllib.request.Request(self._url, method="GET")
        for key, value in self._headers.items():
            req.add_header(key, value)
        req.add_header("Accept", "text/event-stream")
        self._resp = urllib.request.urlopen(
            req, timeout=self._connect_timeout, context=self._ssl_context)
        self._set_stream_timeout(self._read_timeout)
        self._running = True
        self._reader_thread = threading.Thread(target=self._read_loop, daemon=True)
        self._reader_thread.start()
        if not self._endpoint_ready.wait(self._connect_timeout):
            self.stop()
            raise TimeoutError(
                f"MCP SSE server '{self._url}' sent no endpoint event "
                f"within {self._connect_timeout}s")
        if self._endpoint_url is None:
            self.stop()
            raise RuntimeError(f"MCP SSE stream '{self._url}' closed before handshake")

    def _set_stream_timeout(self, timeout):
        """Reset the stream socket timeout after the connect phase.

        urllib applies ``connect_timeout`` to the whole socket, which would make
        an idle SSE stream time out after ``connect_timeout`` seconds. Once the
        response headers are in (connect is done), switch the socket to
        ``read_timeout`` (None = block, no idle cap) so a quiet-but-healthy
        stream is not killed. Best-effort: if the socket isn't reachable, leave
        the connect timeout in place.
        """
        sock = getattr(getattr(getattr(self._resp, "fp", None), "raw", None),
                       "_sock", None)
        if sock is not None:
            try:
                sock.settimeout(timeout)
            except OSError:
                pass

    def _read_loop(self):
        try:
            for event, data in _iter_sse_events(self._resp):
                if event == "endpoint":
                    self._endpoint_url = urllib.parse.urljoin(self._url, data)
                    self._endpoint_ready.set()
                elif event == "message":
                    try:
                        msg = protocol.decode(data)
                    except (json.JSONDecodeError, ValueError):
                        continue
                    self._correlator.resolve(msg)
        except Exception:
            pass
        finally:
            self._running = False
            self._endpoint_ready.set()  # unblock start() if the stream died early
            self._correlator.fail_all(protocol.make_error(
                None, protocol.INTERNAL_ERROR, "SSE stream closed"))

    def send_request(self, method, params=None, timeout=30, headers=None):
        req_id = self._correlator.next_id()
        event = self._correlator.register(req_id)
        try:
            immediate = self._post(
                protocol.make_request(method, params, id=req_id), headers)
        except Exception as exc:  # noqa: BLE001 — surface as JSON-RPC error
            self._correlator.cancel(req_id)
            return protocol.make_error(req_id, protocol.INTERNAL_ERROR, str(exc))
        if immediate is not None:
            # The server answered on the POST itself; nothing will arrive on
            # the stream, so stop waiting for it.
            self._correlator.cancel(req_id)
            return immediate
        return self._correlator.wait(req_id, event, timeout)

    def send_notification(self, method, params=None, headers=None):
        # recover_error_body=False: a notification has no legitimate reply, so
        # an error status on one is a failure to surface, not a body to parse.
        # Letting the HTTPError out is what this did before _post learned to
        # recover one for requests — an expired session or a rejected token
        # must still fail connect() loudly.
        self._post(protocol.make_notification(method, params), headers,
                   recover_error_body=False)

    def _post(self, msg, headers=None, *, recover_error_body=True):
        """POST one message. Returns a JSON-RPC reply the server sent back on
        the POST itself (an error status), or None for the normal 202."""
        if self._endpoint_url is None:
            raise RuntimeError("MCP SSE transport not connected (no endpoint)")
        req = urllib.request.Request(
            self._endpoint_url, data=protocol.encode(msg), method="POST")
        for key, value in self._headers.items():
            req.add_header(key, value)
        req.add_header("Content-Type", "application/json")
        if self.protocol_version:
            req.add_header("MCP-Protocol-Version", self.protocol_version)
        for key, value in (headers or {}).items():
            req.add_header(key, value)
        try:
            resp = urllib.request.urlopen(
                req, timeout=self._connect_timeout, context=self._ssl_context)
        except urllib.error.HTTPError as err:
            if not recover_error_body:
                raise
            reply = _as_json_rpc(err.read())
            if reply is None:
                raise
            return reply
        resp.read()   # drain the 202 body
        resp.close()
        return None

    def stop(self):
        self._running = False
        if self._resp is not None:
            try:
                self._resp.close()
            except Exception:
                pass
            self._resp = None
        self._correlator.fail_all(
            protocol.make_error(None, protocol.INTERNAL_ERROR, "Transport stopped"))

    @property
    def is_alive(self):
        return (self._running and self._reader_thread is not None
                and self._reader_thread.is_alive())


class StreamableHTTPClientTransport:
    """Client transport speaking the MCP Streamable HTTP protocol.

    Each ``send_request`` POSTs JSON-RPC to a single endpoint; the reply is read
    synchronously on the calling thread — either an inline ``application/json``
    body or a ``text/event-stream`` walked until the matching id. The
    ``Mcp-Session-Id`` returned at ``initialize`` is echoed on later requests.
    """

    def __init__(self, url, headers=None, *, ssl_context=None, connect_timeout=30):
        self._url = url
        self._headers = dict(headers or {})
        self._ssl_context = ssl_context
        self._connect_timeout = connect_timeout
        self._session_id = None
        # Negotiated MCP revision, latched by MCPClient after initialize. A
        # client MUST send it on every later request as of 2025-06-18.
        self.protocol_version = None
        self._next_id = 1
        self._id_lock = threading.Lock()
        self._running = False

    def start(self):
        self._running = True

    def _alloc_id(self):
        with self._id_lock:
            rid = self._next_id
            self._next_id += 1
        return rid

    def send_request(self, method, params=None, timeout=30, headers=None):
        req_id = self._alloc_id()
        msg = protocol.make_request(method, params, id=req_id)
        try:
            resp = self._post(msg, timeout, headers)
        except Exception as exc:  # noqa: BLE001 — surface as JSON-RPC error
            closer = getattr(exc, "close", None)
            if callable(closer):
                try:
                    closer()
                except Exception:  # noqa: BLE001 — cleanup must not break the never-raise contract
                    pass
            return protocol.make_error(req_id, protocol.INTERNAL_ERROR, str(exc))

        session = resp.headers.get("Mcp-Session-Id")
        if session:
            self._session_id = session
        content_type = resp.headers.get("Content-Type", "")
        try:
            if "text/event-stream" in content_type:
                for event, data in _iter_sse_events(resp):
                    if event != "message":
                        continue
                    try:
                        candidate = protocol.decode(data)
                    except (json.JSONDecodeError, ValueError):
                        continue
                    if candidate.get("id") == req_id:
                        return candidate
                return protocol.make_error(
                    req_id, protocol.INTERNAL_ERROR,
                    "MCP HTTP stream closed before a matching response")
            body = resp.read().decode("utf-8")
            try:
                return protocol.decode(body)
            except (json.JSONDecodeError, ValueError):
                return protocol.make_error(
                    req_id, protocol.INTERNAL_ERROR,
                    "MCP HTTP response was not valid JSON")
        finally:
            resp.close()

    def send_notification(self, method, params=None, headers=None):
        # recover_error_body=False: a notification has no legitimate reply, so
        # an error status on one is a failure to surface, not a body to parse.
        # Letting the HTTPError out is what this did before _post learned to
        # recover one for requests — an expired session or a rejected token
        # must still fail connect() loudly.
        resp = self._post(protocol.make_notification(method, params),
                          self._connect_timeout, headers,
                          recover_error_body=False)
        resp.read()
        resp.close()

    def _post(self, msg, timeout, headers=None, *, recover_error_body=True):
        req = urllib.request.Request(
            self._url, data=protocol.encode(msg), method="POST")
        for key, value in self._headers.items():
            req.add_header(key, value)
        req.add_header("Content-Type", "application/json")
        req.add_header("Accept", "application/json, text/event-stream")
        if self._session_id:
            req.add_header("Mcp-Session-Id", self._session_id)
        if self.protocol_version:
            req.add_header("MCP-Protocol-Version", self.protocol_version)
        for key, value in (headers or {}).items():
            req.add_header(key, value)
        try:
            return urllib.request.urlopen(
                req, timeout=timeout, context=self._ssl_context)
        except urllib.error.HTTPError as err:
            # A modern server reports -32601 as 404 and the -3202x family as
            # 400. A status with a JSON-RPC body is an answer, not a failed
            # POST — so hand it back instead of letting the caller's broad
            # except turn it into INTERNAL_ERROR.
            if not recover_error_body:
                raise
            body = err.read()
            if _as_json_rpc(body) is None:
                raise
            return _ReplayedResponse(err, body)

    def stop(self):
        self._running = False

    @property
    def is_alive(self):
        return self._running


class StdioServerTransport:
    """Server-side transport: reads JSON-RPC from stdin, writes to stdout."""

    def run(self, handler: Callable[[dict], dict | None]):
        """Blocking loop: read requests from stdin, dispatch to handler, write responses."""
        while True:
            try:
                line = sys.stdin.readline()
                if not line:
                    break
                text = line.strip()
                if not text:
                    continue
                msg = protocol.decode(text)
            except (json.JSONDecodeError, UnicodeDecodeError):
                self._write(protocol.make_error(
                    None, protocol.PARSE_ERROR, "Parse error"
                ))
                continue
            except Exception:
                break

            try:
                response = handler(msg)
            except Exception as e:
                msg_id = msg.get("id")
                if msg_id is not None:
                    response = protocol.make_error(
                        msg_id, protocol.INTERNAL_ERROR, str(e)
                    )
                else:
                    response = None

            if response is not None:
                self._write(response)

    def _write(self, msg: dict):
        """Write a JSON-RPC message to stdout."""
        data = json.dumps(msg, separators=(",", ":")) + "\n"
        sys.stdout.write(data)
        sys.stdout.flush()


_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})

# A wildcard bind address is not a name any client's Host header ever
# carries, so it cannot seed the default Host allowlist (see __init__).
_WILDCARD_BIND_HOSTS = frozenset({"0.0.0.0", "::"})

# Distinct rejected Host values reported per server start (#189).
_MAX_REPORTED_HOSTS = 20

# Cap the Streamable HTTP request body. A negative Content-Length would make
# rfile.read() block to EOF and pin a worker thread until the socket timeout,
# answering nothing; an oversized one would buffer the whole body in memory.
MAX_REQUEST_BODY = 10 * 1024 * 1024


class HTTPServerTransport:
    """Server-side transport: serves MCP over HTTP on one listener.

    Endpoints:
        POST /mcp       — Streamable HTTP; the JSON-RPC reply comes back
                          inline as application/json
        GET  /mcp       — 405; this server offers no server-to-client stream
        GET  /sse       — legacy HTTP+SSE event stream (client subscribes here)
        POST /messages  — legacy HTTP+SSE requests (responses arrive via SSE)

    Both transports run side by side so a client connects with whichever it
    speaks. HTTP+SSE was deprecated in 2026-07-28 with a minimum twelve-month
    removal window (#65); the spec's own guidance for servers is to host both
    during it.

    Designed for a single connected client at a time (typical for a
    desktop-app MCP server like FreeCAD).

    Because ``POST /messages`` executes arbitrary tools (including run_macro),
    every request is gated: the ``Host`` header must be loopback (a
    DNS-rebinding guard) and any cross-origin ``Origin`` is rejected. Native
    MCP clients send no ``Origin``; a malicious web page's ``fetch()`` always
    does, so this blocks browser drive-by tool invocation without breaking the
    documented local client. ``allowed_hosts``/``allowed_origins`` widen the
    policy for advanced (e.g. deliberately LAN-exposed) deployments; the
    hosts are added to loopback and a concrete bind address, never replace
    them (#189). A rejected ``Host`` goes to ``report``, once per value.

    Neither check is access control: any local process can send a loopback
    ``Host`` and no ``Origin``, so anything already running on the machine can
    call every tool. ``auth_token``, when set, closes that gap by also
    requiring ``Authorization: Bearer <token>`` on every request (#59).
    Unset (the default) leaves the server exactly as before: no token is
    required, matching every currently documented start-up recipe.
    """

    def __init__(self, host: str = "127.0.0.1", port: int = 3000,
                 allowed_hosts=None, allowed_origins=(), auth_token=None,
                 report=None):
        self._host = host
        self._port = port
        self._handler: Callable[[dict], dict | None] | None = None
        self._sse_wfile: Any = None
        self._sse_lock = threading.Lock()
        self._httpd = None
        self._serving = False
        self._lifecycle_lock = threading.Lock()
        # Falsy (None or "") means "no token configured": never enforce an
        # empty token, which would reject every request with no way to admit
        # one.
        self._auth_token = auth_token or None
        if allowed_hosts is None:
            if host.lower() in _WILDCARD_BIND_HOSTS:
                raise OSError(
                    "MCP_HOST=%s binds every interface, but no real client's "
                    "Host header ever names a wildcard address, so every LAN "
                    "client would get a 403. Set MCP_HOST to the concrete "
                    "interface address clients will dial (e.g. your LAN IP), "
                    "or pass allowed_hosts explicitly to opt into a wider "
                    "policy." % host)
            allowed_hosts = ()
        # Loopback and the address we listen on are names a client of this
        # server sends, never a DNS-rebinding page's, so a list adds to them:
        # replacing them 403'd the bind IP itself (#189).
        defaults = set(_LOOPBACK_HOSTS)
        if host.lower() not in _WILDCARD_BIND_HOSTS:
            defaults.add(host.lower())
        self._allowed_hosts = frozenset(
            defaults | {h.lower() for h in allowed_hosts})
        self._report = report or logger.warning
        self._reported_hosts = set()
        self._report_lock = threading.Lock()
        self._allowed_origins = frozenset(allowed_origins)

    @staticmethod
    def _hostname_of(host_header) -> str:
        """Extract the bare hostname (no port) from a Host header value."""
        if not host_header:
            return ""
        value = host_header.strip()
        if value.startswith("["):  # IPv6 literal, e.g. [::1]:3000
            return value[1:].split("]", 1)[0].lower()
        return value.split(":", 1)[0].lower()

    def _request_allowed(self, host_header, origin_header,
                          authorization_header=None) -> bool:
        """Authorize a request by Host (DNS-rebinding), Origin (CSRF), and,
        when configured, a bearer token (access control, #59)."""
        return self._classify_request(
            host_header, origin_header, authorization_header) == "ok"

    def _classify_request(self, host_header, origin_header,
                           authorization_header=None) -> str:
        """Like ``_request_allowed``, but distinguishes *why* a request is
        denied so the HTTP handler can answer 403 vs 401.

        "denied": Host/Origin rejected the request (DNS-rebinding/CSRF),
        meaning this caller is not allowed here at all, regardless of
        credentials. "unauthorized": a bearer token is configured and the
        one presented is missing or wrong, meaning the caller may retry
        with a credential. "ok": request may proceed.
        """
        hostname = self._hostname_of(host_header)
        if hostname not in self._allowed_hosts:
            self._report_rejected_host(hostname)
            return "denied"
        if origin_header is not None and origin_header not in self._allowed_origins:
            return "denied"
        if self._auth_token is not None and not self._token_matches(authorization_header):
            return "unauthorized"
        return "ok"

    def _report_rejected_host(self, hostname):
        """Say once per value why a client got 403: a typo in the list was
        otherwise invisible in FreeCAD (#189). Capped, so a scanner cycling
        Host values cannot flood the Report view."""
        with self._report_lock:
            if (hostname in self._reported_hosts
                    or len(self._reported_hosts) >= _MAX_REPORTED_HOSTS):
                return
            self._reported_hosts.add(hostname)
        self._report(
            "MCP server refused a request (403) for Host %r: not in the "
            "allowed hosts (%s). If an agent dials this address, add it to "
            "Allowed Host headers (or MCP_ALLOWED_HOSTS)."
            % (hostname, ", ".join(sorted(self._allowed_hosts))))

    def _token_matches(self, authorization_header) -> bool:
        """Constant-time compare of the presented bearer token.

        ``hmac.compare_digest`` raises ``TypeError`` when either ``str``
        argument contains a non-ASCII character. HTTP headers are decoded
        latin-1 by ``http.client.parse_headers``, so any byte >= 0x80 in
        ``Authorization`` produces exactly that: an unauthenticated caller
        could otherwise crash the handler thread on every request, with no
        response sent at all.
        """
        try:
            return hmac.compare_digest(
                self._bearer_token_of(authorization_header),
                self._auth_token)
        except TypeError:
            return False

    @staticmethod
    def _bearer_token_of(authorization_header) -> str:
        """Extract the token from an ``Authorization: Bearer <token>`` header.

        Returns ``""`` for a missing header or any other scheme, which
        ``hmac.compare_digest`` then compares against the real token in
        constant time: a plain ``==`` would leak the token's length and
        prefix through response timing.
        """
        if not authorization_header:
            return ""
        scheme, _, value = authorization_header.partition(" ")
        if scheme.lower() != "bearer":
            return ""
        return value.strip()

    def bind(self):
        """Create and bind the listening socket. Raises OSError if unavailable.

        Split out of ``run`` so a caller on the GUI thread learns about a bind
        failure (EADDRINUSE, EACCES) synchronously. When the bind happened
        inside the serve thread the traceback went to the console and nothing
        else: FreeCAD carried on as if the server had started.

        Idempotent — binding an already-bound transport is a no-op.
        """
        with self._lifecycle_lock:
            if self._httpd is None:
                self._httpd = self._make_server()

    def serve(self, handler: Callable[[dict], dict | None] | None = None):
        """Serve until stop(). Requires a prior bind()."""
        with self._lifecycle_lock:
            if handler is not None:
                self._handler = handler
            httpd = self._httpd
            if httpd is None:
                raise RuntimeError("bind() must be called before serve()")
            self._serving = True
        logger.info(
            "MCP server listening on http://%s:%d/mcp (legacy HTTP+SSE also "
            "served at http://%s:%d/sse)",
            self._host, self._port, self._host, self._port)
        try:
            httpd.serve_forever()
        finally:
            with self._lifecycle_lock:
                self._serving = False

    def stop(self):
        """Shut down and release the socket. Safe when never bound.

        ``shutdown()`` is only safe once ``serve_forever()`` is running: it
        waits on an event that only serve_forever's exit path sets, so calling
        it on a bound-but-never-served socket blocks forever. Bound but never
        served therefore goes straight to ``server_close()``.

        The two values are captured under the lock and then released before
        any blocking call: holding the lock across ``shutdown()`` would
        deadlock against ``serve()``'s ``finally`` clause, which needs the
        same lock to clear ``_serving``.

        Shutting the listening socket down does not touch an already-attached
        SSE client: its ``process_request_thread`` sits in the keepalive loop
        and keeps writing, so the client never learns the server went away and
        its later POSTs are answered 202 by a transport that drops the reply.
        Closing ``_sse_wfile`` here makes the next keepalive write fail, which
        ends that thread and gives the client a clean EOF. Everything else
        already treats a None ``_sse_wfile`` as "no client attached", which is
        exactly the state left behind. Done outside ``_lifecycle_lock`` for
        the same deadlock reason as above.
        """
        with self._lifecycle_lock:
            httpd, self._httpd = self._httpd, None
            serving = self._serving

        with self._sse_lock:
            wfile, self._sse_wfile = self._sse_wfile, None
        if wfile is not None:
            try:
                wfile.close()
            except Exception:
                pass

        if httpd is None:
            return
        if serving:
            httpd.shutdown()
        httpd.server_close()

    def run(self, handler: Callable[[dict], dict | None]):
        """Start the HTTP server (blocking). Unchanged: bind, then serve."""
        self._handler = handler
        self.bind()
        self.serve()

    def _make_server(self):
        """Build the threaded HTTP server (split out for testability)."""
        transport = self

        class RequestHandler(BaseHTTPRequestHandler):
            # Without a timeout the connection socket blocks forever, and
            # ``_write_locked`` holds ``_sse_lock`` across its write: a client
            # that stops reading would pin that lock and freeze ``stop()`` —
            # which runs on the Qt main thread — hanging all of FreeCAD (#63).
            # ``StreamRequestHandler.setup()`` applies this via settimeout().
            # Generous enough that a merely slow client is not dropped; a
            # timed-out write surfaces as ``socket.timeout``, which is
            # ``TimeoutError`` and so already handled as a dropped client.
            timeout = 30

            def log_message(self, fmt, *args):
                logger.debug(fmt, *args)

            def _base_path(self):
                return self.path.split("?")[0].rstrip("/")

            def _authorized(self):
                status = transport._classify_request(
                    self.headers.get("Host"), self.headers.get("Origin"),
                    self.headers.get("Authorization"))
                if status == "ok":
                    return True
                if status == "unauthorized":
                    # Missing/wrong bearer token: distinct from a Host/Origin
                    # rejection so a client can tell "present a credential"
                    # from "you are not allowed here at all" (#59 review).
                    self.send_response(401)
                    self.send_header("WWW-Authenticate", "Bearer")
                    self.end_headers()
                    return False
                self.send_error(403)
                return False

            def do_GET(self):
                if not self._authorized():
                    return
                path = self._base_path()
                if path == "/sse":
                    self._handle_sse()
                elif path == "/mcp":
                    # The spec allows a server that offers no server-to-client
                    # stream to refuse GET outright, and we originate no
                    # server-initiated messages.
                    self._send_method_not_allowed()
                else:
                    self.send_error(404)

            def do_DELETE(self):
                # _authorized() is invoked per-verb by hand — BaseHTTPRequest-
                # Handler has no dispatch layer to hook — so a new verb that
                # forgets this call silently bypasses the Host/Origin guard.
                if not self._authorized():
                    return
                if self._base_path() == "/mcp":
                    # DELETE terminates a session. We issue none.
                    self._send_method_not_allowed()
                else:
                    self.send_error(404)

            def _send_method_not_allowed(self):
                self.send_response(405)
                self.send_header("Allow", "POST")
                self.send_header("Content-Length", "0")
                self.end_headers()

            def do_POST(self):
                if not self._authorized():
                    return
                path = self._base_path()
                if path == "/messages":
                    self._handle_messages()
                elif path == "/mcp":
                    self._handle_streamable()
                else:
                    self.send_error(404)

            def _handle_sse(self):
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "keep-alive")
                self.end_headers()

                session_id = uuid.uuid4().hex
                with transport._sse_lock:
                    transport._sse_wfile = self.wfile

                try:
                    endpoint_data = f"/messages?sessionId={session_id}"
                    endpoint_event = (
                        f"event: endpoint\ndata: {endpoint_data}\n\n".encode()
                    )
                    if not transport._write_locked(endpoint_event):
                        return
                    while transport._write_locked(b": keepalive\n\n"):
                        time.sleep(15)
                finally:
                    with transport._sse_lock:
                        if transport._sse_wfile is self.wfile:
                            transport._sse_wfile = None

            def _handle_messages(self):
                # Same guard as _handle_streamable, for the same reason (#69):
                # this endpoint is unauthenticated (#59), so a malformed
                # header or body must answer with a JSON-RPC error rather
                # than escape as a traceback in the user's FreeCAD console.
                # ValueError covers a non-integer Content-Length and
                # json.JSONDecodeError (a ValueError subclass, so the
                # pre-existing parse-error behaviour is unchanged); a body
                # that isn't valid UTF-8 raises UnicodeDecodeError. The range
                # check matters most: rfile.read(-1) would block to EOF and
                # pin a worker thread until the socket timeout, answering
                # nothing at all.
                try:
                    length = int(self.headers.get("Content-Length", 0))
                    if length < 0 or length > MAX_REQUEST_BODY:
                        raise ValueError(
                            "Content-Length %d out of range" % length)
                    body = self.rfile.read(length).decode("utf-8")
                    msg = json.loads(body)
                except (ValueError, UnicodeDecodeError):
                    err = protocol.make_error(
                        None, protocol.PARSE_ERROR, "Parse error"
                    )
                    self._send_json(400, err)
                    return

                # A modern-shaped message is served modern here too (both
                # endpoints share MCPServer._handle), but without the header
                # validation /mcp applies. Deliberate: mirrored headers exist
                # so an intermediary can route without parsing the body, and
                # this deprecated localhost SSE pair (#65) has none. Not worth
                # extending a transport on a removal clock.
                try:
                    response = transport._handler(msg) if transport._handler else None
                except Exception as e:
                    msg_id = msg.get("id")
                    response = protocol.make_error(
                        msg_id, protocol.INTERNAL_ERROR, str(e)
                    ) if msg_id is not None else None

                self.send_response(202)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"accepted":true}')
                self.wfile.flush()

                if response is not None:
                    transport._send_sse(response)

            def _handle_streamable(self):
                """Serve one Streamable HTTP POST.

                Unlike ``/messages``, the reply travels back in this very
                response — there is no side channel and no client to have
                dropped, so none of the SSE bookkeeping applies.

                The request/notification split is decided by ``id``, not by
                whether the handler produced something: a request that gets no
                response is a server bug, and answering it with a bare 202
                would surface as an unparseable empty body on the client.
                """
                try:
                    length = int(self.headers.get("Content-Length", 0))
                    if length < 0 or length > MAX_REQUEST_BODY:
                        raise ValueError(
                            "Content-Length %d out of range" % length)
                    body = self.rfile.read(length).decode("utf-8")
                    msg = json.loads(body)
                except (ValueError, UnicodeDecodeError):
                    # ValueError covers a non-integer Content-Length and
                    # json.JSONDecodeError (a ValueError subclass); a body
                    # that isn't valid UTF-8 raises UnicodeDecodeError. This
                    # endpoint is unauthenticated (#59), so any of the three
                    # must answer with a JSON-RPC error, never an uncaught
                    # exception reaching http.server's generic handler.
                    self._send_json(400, protocol.make_error(
                        None, protocol.PARSE_ERROR, "Parse error"))
                    return

                if not isinstance(msg, dict):
                    self._send_json(400, protocol.make_error(
                        None, protocol.INVALID_REQUEST,
                        "Expected a single JSON-RPC object. Batched requests "
                        "are not supported."))
                    return

                # Era is decided by the body, so the body must be read first.
                # This is why the version check no longer runs before it —
                # which also retires the old caveat about answering without
                # draining, safe only while protocol_version stayed HTTP/1.0.
                modern = protocol.is_modern_request(msg)
                if modern:
                    err = validate_modern_headers(self.headers, msg)
                    if err is not None:
                        self._send_json(400, err)
                        return
                else:
                    # Absent means "assume 2025-03-26" (spec SHOULD), which is
                    # what we speak. A body with no _meta naming a modern
                    # revision in the header is a broken client: the list it
                    # can act on is the legacy one.
                    version = self.headers.get("MCP-Protocol-Version")
                    if (version is not None
                            and version not in protocol.LEGACY_VERSIONS):
                        self._send_json(400, protocol.unsupported_version_error(
                            msg.get("id"), version, protocol.LEGACY_VERSIONS))
                        return

                msg_id = msg.get("id")
                try:
                    response = transport._handler(msg) if transport._handler else None
                except Exception as e:
                    response = protocol.make_error(
                        msg_id, protocol.INTERNAL_ERROR, str(e))

                if msg_id is None:
                    self.send_response(202)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return

                if response is None:
                    response = protocol.make_error(
                        msg_id, protocol.INTERNAL_ERROR,
                        "Server produced no response for method %r"
                        % msg.get("method"))

                self._send_json(_status_for(response, modern), response)

            def _send_json(self, code: int, msg: dict):
                data = json.dumps(msg, separators=(",", ":")).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_OPTIONS(self):
                if not self._authorized():
                    return
                # No permissive CORS: a cross-origin preflight gets no
                # Access-Control-Allow-Origin, so the browser blocks the
                # follow-up request (do_POST also rejects it server-side).
                self.send_response(204)
                self.end_headers()

        class ThreadedHTTPServer(ThreadingMixIn, HTTPServer):
            daemon_threads = True

        return ThreadedHTTPServer((self._host, self._port), RequestHandler)

    def _send_sse(self, msg: dict):
        """Send a JSON-RPC message to the connected SSE client."""
        data = json.dumps(msg, separators=(",", ":"))
        payload = f"event: message\ndata: {data}\n\n".encode()
        self._write_locked(payload)

    def _write_locked(self, payload: bytes) -> bool:
        """Write raw bytes to the SSE client, serialized by ``_sse_lock``.

        The lock is held across the write *and* flush (not just the pointer
        read), so the keepalive loop and tool responses — which run on
        separate ThreadingMixIn request threads — cannot interleave bytes and
        corrupt the event stream. Returns False if there is no connected
        client or the connection has dropped (the client is then cleared).
        """
        with self._sse_lock:
            wfile = self._sse_wfile
            if wfile is None:
                return False
            try:
                wfile.write(payload)
                wfile.flush()
                return True
            except (BrokenPipeError, ConnectionResetError, OSError):
                self._sse_wfile = None
                return False


# The class was SSE-only until #65 added the Streamable HTTP route. The old
# name stays bound to it permanently: mcp_server_entry.py, the wiki and user
# scripts all import it, and nothing is gained by breaking them.
SSEServerTransport = HTTPServerTransport
