"""Unified LLM client using only stdlib (urllib, json, ssl).

Supports two API styles:
  - OpenAI-compatible: /chat/completions (OpenAI, Ollama, Gemini, OpenRouter, custom)
  - Anthropic: /v1/messages (Anthropic's native API)

Both streaming and non-streaming modes are supported, with optional tool calling.
"""

import base64
import json
import logging
import os
import random
import re
try:
    import ssl
    _HAS_SSL = True
except ImportError:
    _HAS_SSL = False
import time
import urllib.request
import urllib.error
from dataclasses import dataclass, field
from typing import Generator

logger = logging.getLogger(__name__)

from .providers import get_api_style
from ..utils.secret_source import SecretSourceError, resolve_secret

# Anthropic API version header
ANTHROPIC_API_VERSION = "2023-06-01"

# Set once a session, the first time usage logging is on but a provider
# reports nothing. Module level on purpose: the chat builds a client per
# send, so a per-instance flag would repeat the notice every turn (#47).
_USAGE_SILENCE_REPORTED = False


@dataclass
class ToolCall:
    """A tool call requested by the LLM."""
    id: str
    name: str
    arguments: dict


@dataclass
class LLMResponse:
    """Response from a non-streaming LLM call."""
    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    stop_reason: str = "end_turn"
    reasoning_content: str = ""


@dataclass
class LLMStreamEvent:
    """A single event from a streaming LLM response."""
    type: str  # "text_delta", "thinking_delta", "tool_call_start", "tool_call_delta", "tool_call_end", "done"
    text: str = ""
    tool_call: ToolCall | None = None
    argument_delta: str = ""


class LLMError(Exception):
    """Error communicating with the LLM provider.

    ``kind`` tells the fallback walker (#104) whether another profile is
    worth trying: ``"unreachable"`` (no connection, timeout, 5xx, 429) or
    ``"config"`` (the provider answered and refused: 4xx, bad setup).
    ``status`` is the HTTP code when there was one.
    """

    def __init__(self, message, status=None, kind="config"):
        super().__init__(message)
        self.status = status
        self.kind = kind


def _generate_probe_image() -> tuple[int, bytes]:
    """Generate a small PNG with a random 3-digit number for vision probing.

    Returns (number, png_bytes).
    Uses QPainter if available, falls back to a minimal manual PNG.
    """
    number = random.randint(100, 999)
    try:
        # Use the compat shim — FreeCAD 1.0+ ships PySide6, older builds use
        # PySide2. Hard-coding PySide2 here silently fell through to the 1x1
        # pixel fallback on FreeCAD 1.1.0, breaking OCR-based vision probing
        # for non-Ollama providers.
        from ..ui.compat import QtCore as _QtCore, QtGui as _QtGui
        QImage = _QtGui.QImage
        QPainter = _QtGui.QPainter
        QFont = _QtGui.QFont
        QColor = _QtGui.QColor
        Qt = _QtCore.Qt
        # Require a running QCoreApplication — if none exists Qt may crash
        if _QtCore.QCoreApplication.instance() is None:
            raise RuntimeError("No QApplication")

        # 128x64 / 32pt: empirically clean threshold. 64x32 sat right
        # at qwen3-vl's preprocessing cliff (anything smaller returned
        # an empty response in 0.1s — image rejected before inference).
        # 128x64 gives 4x area headroom while still being <1KB PNG.
        img = QImage(128, 64, QImage.Format_RGB32)
        img.fill(QColor(255, 255, 255))
        painter = QPainter(img)
        painter.setPen(QColor(0, 0, 0))
        font = QFont("Sans", 32)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(img.rect(), Qt.AlignCenter, str(number))
        painter.end()

        buf = _QtCore.QBuffer()
        buf.open(_QtCore.QBuffer.WriteOnly)
        img.save(buf, "PNG")
        png_bytes = bytes(buf.data())
        buf.close()
        return number, png_bytes
    except (ImportError, RuntimeError):
        # Fallback: create minimal 1x1 white PNG (for unit tests without Qt)
        import struct
        import zlib

        def _minimal_png() -> bytes:
            signature = b'\x89PNG\r\n\x1a\n'
            # IHDR
            ihdr_data = struct.pack('>IIBBBBB', 1, 1, 8, 2, 0, 0, 0)
            ihdr_crc = zlib.crc32(b'IHDR' + ihdr_data) & 0xFFFFFFFF
            ihdr = struct.pack('>I', 13) + b'IHDR' + ihdr_data + struct.pack('>I', ihdr_crc)
            # IDAT
            raw = zlib.compress(b'\x00\xff\xff\xff')
            idat_crc = zlib.crc32(b'IDAT' + raw) & 0xFFFFFFFF
            idat = struct.pack('>I', len(raw)) + b'IDAT' + raw + struct.pack('>I', idat_crc)
            # IEND
            iend_crc = zlib.crc32(b'IEND') & 0xFFFFFFFF
            iend = struct.pack('>I', 0) + b'IEND' + struct.pack('>I', iend_crc)
            return signature + ihdr + idat + iend

        return number, _minimal_png()


def _check_probe_response(response: str, expected_number: int) -> bool:
    """Check if the LLM response contains the expected number."""
    return str(expected_number) in response


# Vendors documenting `prompt_cache_key` on the chat-completions body.
_CACHE_KEY_PROVIDERS = {"moonshot", "openai"}

# These may load the model from disk before the first token.
_LOCAL_PROVIDERS = {"ollama", "trace-engine"}

# Claude generations that take the old request shape: `temperature`, and
# thinking as `type: enabled` + `budget_tokens`. Current models reject both
# with a 400, and Haiku 4.5 rejects the adaptive replacement, so no single
# body serves every model (#107). This list is closed — Anthropic ships no
# new models in the old shape — so anything *not* on it gets the current one.
_LEGACY_CLAUDE_OLD_NAMING = re.compile(r"claude-(?:[0-3](?!\d)|instant)")
_LEGACY_CLAUDE_4 = re.compile(r"claude-(?:opus|sonnet|haiku)-4(?:-(\d+))?")


def _current_claude_format(model: str) -> bool:
    """True for a Claude model that wants adaptive thinking and no
    temperature. Ids naming no Claude model at all — another vendor's
    model behind an Anthropic-compatible gateway — keep the old shape."""
    model = (model or "").lower()
    if "claude" not in model or _LEGACY_CLAUDE_OLD_NAMING.search(model):
        return False
    m = _LEGACY_CLAUDE_4.search(model)
    if m is None:
        return True
    minor = m.group(1)
    # No minor, or a date where the minor would be: plain Claude 4 (4.0).
    if minor is None or len(minor) >= 8:
        return False
    return int(minor) > 6


def _chunk_text(value) -> str:
    """Flatten a Mistral thinking value: a string, a chunk, or a list of them."""
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "".join(_chunk_text(item) for item in value)
    if isinstance(value, dict):
        if value.get("type") == "text":
            return value.get("text") or ""
        if value.get("type") == "thinking":
            return _chunk_text(value.get("thinking"))
    return ""


def _iter_openai_content(content):
    """Yield ``("text" | "thinking", str)`` pieces of a message's content (#201).

    Most providers send a string. Mistral's reasoning models send a list of
    chunks: ``{"type": "thinking", "thinking": [<text chunks>]}`` and
    ``{"type": "text", "text": ...}``. Other chunk types are skipped, never
    shown as the answer.
    """
    if isinstance(content, str):
        if content:
            yield "text", content
        return
    if not isinstance(content, list):
        return
    for chunk in content:
        if not isinstance(chunk, dict):
            continue
        if chunk.get("type") == "text":
            text = chunk.get("text") or ""
        elif chunk.get("type") == "thinking":
            text = _chunk_text(chunk.get("thinking"))
        else:
            continue
        if text:
            yield chunk["type"], text


def _split_openai_content(content) -> tuple[str, str]:
    """Return ``(answer, reasoning)`` from a message's content."""
    parts = {"text": [], "thinking": []}
    for kind, text in _iter_openai_content(content):
        parts[kind].append(text)
    return "".join(parts["text"]), "".join(parts["thinking"])


def _reasoning_content_by_default(provider_name: str, base_url: str) -> bool:
    """Auto for ``reasoning_history``: Mistral wants the chunk form.

    The Mistral preset, or any profile pointed at Mistral's own API. Every
    other vendor keeps the top-level field unless its profile says otherwise.
    """
    return (provider_name == "mistral"
            or "api.mistral.ai" in (base_url or "").lower())


def _reasoning_as_content_chunk(message: dict) -> dict:
    """Move ``reasoning_content`` into a thinking chunk (#202).

    Mistral's chat endpoint refuses a top-level ``reasoning_content`` on an
    assistant message (HTTP 422, "extra_forbidden") and takes the reasoning
    back as the first chunk of ``content``. Returns a new dict; the stored
    conversation keeps its provider-neutral form.
    """
    if "reasoning_content" not in message:
        return message
    converted = dict(message)
    reasoning = converted.pop("reasoning_content")
    if not reasoning or converted.get("role") != "assistant":
        return converted
    content = converted.get("content")
    if isinstance(content, list):
        if any(isinstance(c, dict) and c.get("type") == "thinking"
               for c in content):
            return converted
        chunks = list(content)
    elif content:
        chunks = [{"type": "text", "text": content}]
    else:
        chunks = []
    converted["content"] = [
        {"type": "thinking", "thinking": [{"type": "text", "text": reasoning}]},
        *chunks,
    ]
    return converted


def omits_parameter(value) -> bool:
    """Whether a Model Parameters value means "do not send this" (#199).

    ``none`` or an empty value. Used for temperature, which the client
    otherwise always sends: some models (Mistral's reasoning models) refuse
    every value but one, and a profile must be able to leave it out.
    """
    return isinstance(value, str) and value.strip().lower() in ("", "none")


def _thinking_kind(value: str) -> str:
    """How the request builders render a thinking value (#108).

    "off", "on" and "extended" are the global vocabulary and keep the
    bytes they always had ("off" / "preset"). "default" sends no thinking
    field. Anything else came from a profile and goes to the vendor as
    typed: ASCII digits are an Anthropic token budget, any other word a
    level. Case-sensitive — "Off" is a word the vendor gets to reject.
    """
    if value == "off":
        return "off"
    if value in ("on", "extended"):
        return "preset"
    if value == "default":
        return "default"
    if value.isascii() and value.isdigit():
        return "budget"
    return "level"

# Anthropic `error.type` values that are the request's fault, not the
# vendor's — a retry or a fallback profile would fail the same way (#104).
# Everything else (overloaded_error, api_error, rate_limit_error, and any
# type Anthropic adds later) is treated as worth trying another profile.
_ANTHROPIC_STREAM_CONFIG_ERRORS = {
    "invalid_request_error", "authentication_error",
    "permission_error", "not_found_error",
}

# HTTP-like codes an OpenAI-compatible server may put in an in-stream error
# chunk's "code" field to mean "this request, not the vendor". Kept as a
# small, explicit list rather than "anything 4xx" so a proxy's odd numbering
# doesn't accidentally swallow a real outage (#104).
_OPENAI_STREAM_CONFIG_CODES = {400, 401, 403, 404}


def _classify_anthropic_stream_error(error: dict) -> "LLMError":
    """Build the ``LLMError`` for an in-stream Anthropic ``event: error`` chunk."""
    err_type = error.get("type") or ""
    message = error.get("message") or "unknown error"
    kind = ("config" if err_type in _ANTHROPIC_STREAM_CONFIG_ERRORS
            else "unreachable")
    text = f"{err_type}: {message}" if err_type else message
    return LLMError(text, kind=kind)


def _classify_openai_stream_error(error: dict) -> "LLMError":
    """Build the ``LLMError`` for an in-stream OpenAI-style ``error`` chunk."""
    err_type = error.get("type") or ""
    message = error.get("message") or "unknown error"
    code = error.get("code")
    try:
        code_int = int(code)
    except (TypeError, ValueError):
        code_int = None
    is_config = (err_type == "invalid_request_error"
                 or code_int in _OPENAI_STREAM_CONFIG_CODES)
    kind = "config" if is_config else "unreachable"
    text = f"{err_type}: {message}" if err_type else message
    return LLMError(text, kind=kind)


# Probe URLs (#158) that answered like a different kind of server: an
# HTTP error, or JSON without the fields that server always sends. Asked
# once per FreeCAD session, so a Custom profile pointed at a cloud gateway
# costs three GETs once, not three per request.
_NOT_THIS_SERVER: set[str] = set()


class _NotThisServer(Exception):
    """The response doesn't have the shape this probe reads."""


def _ctx_int(value):
    """A context size is a positive int; anything else counts as unknown."""
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return value
    return None


def _entries(data, key):
    if not isinstance(data, dict) or not isinstance(data.get(key), list):
        raise _NotThisServer
    return [m for m in data[key] if isinstance(m, dict)]


def _ctx_from_ollama_ps(data, model):
    """``/api/ps``: ``models[].context_length``; a name without tag = ``:latest``."""
    want = model if ":" in model else model + ":latest"
    for m in _entries(data, "models"):
        if want in (m.get("name"), m.get("model")):
            return _ctx_int(m.get("context_length"))
    return None


def _ctx_from_openai_models(data, model):
    """``/v1/models``: llama.cpp ``meta.n_ctx``, vLLM ``max_model_len``.

    llama.cpp serves one model under its file path, whatever name the
    profile uses, so a single entry that reports a context counts. A list
    where no entry reports one (OpenAI, gateways, Ollama, LM Studio) is
    not this kind of server.
    """
    entries = _entries(data, "data")
    found = {}
    for m in entries:
        meta = m.get("meta") if isinstance(m.get("meta"), dict) else {}
        n = _ctx_int(meta.get("n_ctx")) or _ctx_int(m.get("max_model_len"))
        if n:
            found[m.get("id")] = n
    if entries and not found:
        raise _NotThisServer
    if model in found:
        return found[model]
    return next(iter(found.values())) if len(found) == 1 else None


def _ctx_from_lmstudio(data, model):
    """LM Studio ``/api/v0/models``: ``loaded_context_length`` of a loaded model."""
    entries = _entries(data, "data")
    if entries and not any("state" in m for m in entries):
        raise _NotThisServer
    for m in entries:
        if m.get("id") == model and m.get("state") == "loaded":
            return _ctx_int(m.get("loaded_context_length"))
    return None


class LLMClient:
    """Unified client for multiple LLM providers."""

    def __init__(self, provider_name: str, base_url: str, api_key: str,
                 model: str, max_tokens: int = 4096, temperature: float = 0.3,
                 thinking: str = "off", model_params: dict | None = None,
                 prompt_caching: bool = False, log_usage: bool = False,
                 cache_key: str = "", context_window: int = 0,
                 reasoning_history: str | None = None):
        self.provider_name = provider_name
        # None = auto; "field" / "content" force the form (#202).
        self.reasoning_history = reasoning_history
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.max_tokens = max_tokens
        self.temperature = temperature
        self.thinking = thinking  # "off", "on", "extended"
        self.model_params = model_params or {}  # freeform per-model params
        self.api_style = get_api_style(provider_name)

        # Set when the last stream ended because it hit the output-token limit
        # rather than finishing. Read by the UI to warn the user (issue #50).
        self.response_truncated = False

        # Prompt caching (#47). Both default off: the first changes what the
        # model is shown, the second changes the request body on OpenAI-style
        # streams, so neither is free enough to switch on for everyone.
        self.prompt_caching = prompt_caching
        self.log_usage = log_usage
        # Opaque per-conversation id for the sticky-routing hint below.
        # Empty for every call site that has no conversation to be sticky to.
        self.cache_key = cache_key
        # The profile's "Compact above" value; 0 = unknown. Never sent: the
        # chat worker checks the fixed part of a request against it (#158).
        self.context_window = context_window
        # Token counts from the most recent response, normalised across both
        # API styles, or None if nothing reported any. Same ownership as
        # response_truncated above: the client records, the UI reads.
        self.last_usage = None

        # SSL context for HTTPS requests.
        # Snap-packaged FreeCAD may lack the _ssl C extension, in which
        # case we fall back to no certificate verification.  The connection
        # is still TLS-encrypted; only server identity is unverified.
        if _HAS_SSL:
            try:
                self._ssl_ctx = ssl.create_default_context()
            except Exception:
                # Cert store unavailable (e.g. snap sandbox)
                self._ssl_ctx = ssl._create_unverified_context()
        else:
            self._ssl_ctx = None

    # ── API key resolution ─────────────────────────────────────

    def _resolve_api_key(self) -> str:
        """Resolve the API key, supporting file: and cmd: prefixes.

        - ``file:/path/to/token`` — reads token from file (re-read each call)
        - ``cmd:some command``    — runs command, uses stdout as token
        - anything else           — used as-is (literal key)

        A failing source is logged and yields "" (the request then fails
        with the provider's own auth error), as before #141.
        """
        if not self.api_key:
            return ""
        try:
            return resolve_secret(self.api_key)
        except SecretSourceError as e:
            logger.error("API key: %s", e)
            return ""

    # ── Public API ──────────────────────────────────────────────

    def send(self, messages: list[dict], system: str = "") -> str:
        """Send a non-streaming completion request. Returns the full response text."""
        if self.api_style == "anthropic":
            return self._send_anthropic(messages, system, stream=False)
        else:
            return self._send_openai(messages, system, stream=False)

    def send_with_tools(self, messages: list[dict], system: str = "",
                        tools: list[dict] | None = None) -> LLMResponse:
        """Send a non-streaming request with tool definitions. Returns full response."""
        self.response_truncated = False  # never carry a stale warning into a new turn
        if self.api_style == "anthropic":
            return self._send_anthropic_tools(messages, system, tools)
        else:
            return self._send_openai_tools(messages, system, tools)

    def stream_with_tools(self, messages: list[dict], system: str = "",
                          tools: list[dict] | None = None) -> Generator[LLMStreamEvent, None, None]:
        """Send a streaming request with tool definitions. Yields LLMStreamEvents."""
        self.response_truncated = False  # never carry a stale warning into a new turn
        if self.api_style == "anthropic":
            yield from self._stream_anthropic_tools(messages, system, tools)
        else:
            yield from self._stream_openai_tools(messages, system, tools)

    def test_connection(self) -> str:
        """Send a minimal test message. Returns the response or raises LLMError."""
        test_messages = [{"role": "user", "content": "Say 'hello' in one word."}]
        return self.send(test_messages, system="Respond briefly.")

    def _ollama_capabilities(self) -> set[str] | None:
        """Query Ollama's /api/show for the model's capabilities array.

        Returns a set like {"completion", "tools", "vision"} or None if the
        call fails (server unreachable, model not pulled, older Ollama
        without capabilities support, etc.). /api/show is at the host
        root, not under /v1 — strip /v1 if the configured base_url has it.

        Result is cached on the instance so callers (vision_probe,
        detect_capabilities, settings dialog) don't each pay a round trip.
        """
        if self.provider_name != "ollama":
            return None
        if hasattr(self, "_ollama_caps_cache"):
            return self._ollama_caps_cache
        base = self.base_url
        if base.endswith("/v1"):
            base = base[:-3]
        url = f"{base}/api/show"
        try:
            data = self._http_post(
                url, {"Content-Type": "application/json"}, {"model": self.model}
            )
        except Exception:
            self._ollama_caps_cache = None
            return None
        caps = data.get("capabilities")
        result = {str(c).lower() for c in caps} if isinstance(caps, list) else None
        self._ollama_caps_cache = result
        return result

    def loaded_context(self) -> int | None:
        """The context the server runs this model with, if it says (#158).

        Only local servers report it: ``ollama`` asks ``/api/ps``;
        ``custom`` tries ``{base}/models`` (llama.cpp ``meta.n_ctx``, vLLM
        ``max_model_len``), LM Studio's ``/api/v0/models`` and Ollama's
        ``/api/ps``. Never the model's maximum (``n_ctx_train``,
        ``max_context_length``). Cloud providers are not asked; a source
        that answers like another kind of server is not asked again this
        session (``_NOT_THIS_SERVER``). A found value is cached on the
        client; None is not, as the model may load later.
        """
        if getattr(self, "_loaded_ctx", None):
            return self._loaded_ctx
        root = self.base_url[:-3] if self.base_url.endswith("/v1") else self.base_url
        if self.provider_name == "ollama":
            sources = [(f"{root}/api/ps", _ctx_from_ollama_ps)]
        elif self.provider_name == "custom":
            sources = [(f"{self.base_url}/models", _ctx_from_openai_models),
                       (f"{root}/api/v0/models", _ctx_from_lmstudio),
                       (f"{root}/api/ps", _ctx_from_ollama_ps)]
        else:
            return None
        headers = {"User-Agent": "FreeCAD-AI"}
        key = self._resolve_api_key()
        if key:
            headers["Authorization"] = f"Bearer {key}"
        for url, read in sources:
            if url in _NOT_THIS_SERVER:
                continue
            try:
                n = read(self._http_get_json(url, headers), self.model)
            except urllib.error.HTTPError:
                _NOT_THIS_SERVER.add(url)  # 404, 401, …: not this server
                continue
            except OSError:
                return None  # down or unreachable: try again next request
            except Exception:
                _NOT_THIS_SERVER.add(url)  # not JSON, or another shape
                continue
            if n:
                self._loaded_ctx = n
                return n
        return None

    def _http_get_json(self, url: str, headers: dict) -> dict:
        """One short GET for server metadata: no retries, 3 s timeout."""
        self._check_ssl(url)
        ctx = self._ssl_ctx if url.startswith("https") else None
        req = urllib.request.Request(url, headers=headers, method="GET")
        with urllib.request.urlopen(req, context=ctx, timeout=3) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def detect_capabilities(self) -> dict:
        """Detect provider/model capabilities for the Settings dialog.

        Returns a dict with at least "vision" set. For Ollama with
        /api/show available, also includes "tools" and "thinking" as
        explicit booleans. For non-Ollama providers, only "vision" is
        populated (via the behavioral OCR probe) — tools support comes
        from the provider-wide static flag, no per-model detection.
        """
        if self.provider_name == "ollama":
            caps = self._ollama_capabilities()
            if caps is not None:
                return {
                    "vision": "vision" in caps,
                    "tools": "tools" in caps,
                    "thinking": "thinking" in caps,
                }
        return {"vision": self.vision_probe()}

    def vision_probe(self) -> bool:
        """Test if the model supports vision.

        For Ollama, prefer the structured /api/show capability check —
        the behavioral OCR probe below is too fragile for vision models
        that handle real images fine but struggle to read tiny text in a
        64×32 PNG. For other providers, fall back to the behavioral probe.
        """
        if self.provider_name == "ollama":
            caps = self._ollama_capabilities()
            if caps is not None:
                return "vision" in caps
            # capability call failed (older Ollama, transient network) →
            # fall through to the behavioral probe rather than give up
        try:
            number, png_bytes = _generate_probe_image()
            b64 = base64.b64encode(png_bytes).decode("ascii")

            if self.api_style == "anthropic":
                messages = [{
                    "role": "user",
                    "content": [
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": "image/png",
                                "data": b64,
                            },
                        },
                        {
                            "type": "text",
                            "text": "What number is shown in this image? Reply with only the number.",
                        },
                    ],
                }]
            else:
                # OpenAI-compatible format
                data_uri = f"data:image/png;base64,{b64}"
                messages = [{
                    "role": "user",
                    "content": [
                        {
                            "type": "image_url",
                            "image_url": {"url": data_uri},
                        },
                        {
                            "type": "text",
                            "text": "What number is shown in this image? Reply with only the number.",
                        },
                    ],
                }]

            response = self.send(messages, system="Respond briefly.")
            return _check_probe_response(response, number)
        except Exception:
            return False

    # ── OpenAI-compatible ───────────────────────────────────────

    def _openai_url(self) -> str:
        return f"{self.base_url}/chat/completions"

    def _openai_headers(self) -> dict:
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "FreeCAD-AI",
        }
        resolved_key = self._resolve_api_key()
        if resolved_key:
            headers["Authorization"] = f"Bearer {resolved_key}"
        return headers

    def _reasoning_as_content(self) -> bool:
        """Whether history reasoning goes back as a thinking chunk (#202)."""
        if self.reasoning_history == "content":
            return True
        if self.reasoning_history == "field":
            return False
        return _reasoning_content_by_default(self.provider_name, self.base_url)

    def _openai_body(self, messages: list[dict], system: str, stream: bool,
                     tools: list[dict] | None = None) -> dict:
        kind = _thinking_kind(self.thinking)
        msgs = []
        if system:
            sys_content = system
            # For Ollama: append /think or /no_think tags for models that support them
            # (models that don't will just ignore these as text). Only for the
            # global vocabulary: a profile's own value travels as
            # reasoning_effort, which Ollama's /v1 validates (#108).
            if self.provider_name == "ollama":
                if kind == "off":
                    sys_content += "\n/no_think"
                elif kind == "preset":
                    sys_content += "\n/think"
            msgs.append({"role": "system", "content": sys_content})
        if self._reasoning_as_content():
            msgs.extend(_reasoning_as_content_chunk(m) for m in messages)
        else:
            msgs.extend(messages)

        body = {
            "model": self.model,
            "messages": msgs,
            "temperature": self.model_params.get("temperature", self.temperature),
            "stream": stream,
            "max_tokens": self.max_tokens,
        }
        # Merge freeform model params (top_p, top_k, etc.) into body.
        # Keys already set above (model, messages, stream, max_tokens) are
        # not overwritten — only new keys like top_p, top_k, n, etc. are added.
        _RESERVED = {"model", "messages", "stream", "max_tokens", "temperature",
                      "tools", "tool_choice"}
        for key, value in self.model_params.items():
            if key not in _RESERVED:
                body[key] = value
        if omits_parameter(body["temperature"]):
            del body["temperature"]

        if tools:
            body["tools"] = tools
            body["tool_choice"] = "auto"
        if kind in ("level", "budget"):
            # Set on the profile, so meant for Act mode too (#108).
            body["reasoning_effort"] = self.thinking
        # OpenAI reasoning models (o1, o3, etc.) — the global setting keeps
        # its old "not with tools" rule, so an upgrade changes no request.
        elif kind == "preset" and not tools:
            effort_map = {"on": "medium", "extended": "high"}
            body["reasoning_effort"] = effort_map[self.thinking]

        # An OpenAI-style stream reports no usage at all unless asked, so
        # this is the price of measuring anything (#47). Only on streams —
        # off-stream it buys nothing, and an unknown key is one more thing
        # for a thin proxy to 400 on.
        if stream and self.log_usage:
            body["stream_options"] = {"include_usage": True}

        # A byte-perfect prefix is necessary but not sufficient: Moonshot's
        # backend is many clusters, each holding its own KV blocks, so a
        # follow-up routed to a cluster that has none of this conversation's
        # cache misses anyway. `prompt_cache_key` is a scheduling hint that
        # asks for the same cluster; OpenAI documents the same field and also
        # recommends one value per conversation. Only the two vendors that
        # document it -- an unknown key is one more thing for a thin proxy to
        # 400 on -- and never over a value the user set themselves.
        if (self.prompt_caching and self.cache_key
                and self.provider_name in _CACHE_KEY_PROVIDERS
                and "prompt_cache_key" not in body):
            body["prompt_cache_key"] = self.cache_key

        # Provider-specific API transformations
        self._apply_provider_overrides(body)

        return body

    def _apply_provider_overrides(self, body: dict) -> None:
        """Apply provider-specific API transformations.

        These are structural changes the API requires (parameter renames,
        removals) — NOT sampling parameter defaults.  Sampling defaults
        belong in providers.py ``default_params`` and are user-editable
        via the Model Parameters table in Settings.
        """
        # Scope automatic rewrites to OpenAI itself: compatible providers
        # may serve the same model name with a different parameter contract.
        model = (self.model or "").lower()
        if model.startswith("ft:"):
            model = model.split(":", 2)[1]
        gpt = re.match(r"^gpt-(\d+)(?:[.-]|$)", model)
        reasoning_model = (
            re.match(r"^o\d+(?:-|$)", model) is not None
            or (gpt is not None and int(gpt.group(1)) >= 5)
        )
        if self.provider_name == "openai" and reasoning_model:
            # o-series and GPT-5+ use a completion budget (including reasoning
            # tokens), and do not accept the default sampling temperature.
            body.pop("temperature", None)
            if "max_tokens" in body:
                limit = body.pop("max_tokens")
                body.setdefault("max_completion_tokens", limit)

        # An explicit Model Parameters row also works for deployment aliases
        # and custom endpoints. Never send both names or overwrite that row.
        if "max_completion_tokens" in body:
            body.pop("max_tokens", None)

    def _send_openai(self, messages: list[dict], system: str, stream: bool = False) -> str:
        body = self._openai_body(messages, system, stream=False)
        data = self._http_post(self._openai_url(), self._openai_headers(), body)
        try:
            text, _reasoning = _split_openai_content(
                data["choices"][0]["message"]["content"])
            return text
        except (KeyError, IndexError, TypeError, AttributeError) as e:
            raise LLMError(f"Unexpected response format: {e}\n{json.dumps(data, indent=2)}")

    def _send_openai_tools(self, messages: list[dict], system: str,
                           tools: list[dict] | None) -> LLMResponse:
        body = self._openai_body(messages, system, stream=False, tools=tools)
        data = self._http_post(self._openai_url(), self._openai_headers(), body)
        try:
            choice = data["choices"][0]
            msg = choice["message"]
            text, reasoning = _split_openai_content(msg.get("content"))
            reasoning = reasoning or msg.get("reasoning_content") or ""
            finish = choice.get("finish_reason", "stop")

            # `or []`, not a get() default: a default is only reached when
            # the key is *absent*, and plenty of OpenAI-compatible gateways
            # spell "nothing here" as an explicit null instead (issue #89).
            # `content` above has always been read this way.
            tool_calls = []
            for tc in msg.get("tool_calls") or []:
                args = tc["function"].get("arguments", "{}")
                if isinstance(args, str):
                    args = json.loads(args)
                tool_calls.append(ToolCall(
                    id=tc["id"],
                    name=tc["function"]["name"],
                    arguments=args,
                ))

            if finish == "length":
                self.response_truncated = True

            stop_reason = "tool_use" if (finish == "tool_calls" or tool_calls) else "end_turn"
            return LLMResponse(text=text, tool_calls=tool_calls,
                               stop_reason=stop_reason,
                               reasoning_content=reasoning)
        # TypeError/AttributeError: a null where the schema promises an object
        # or a list. Without them a body we cannot parse surfaces as a bare
        # "'NoneType' object is not iterable" -- no body, no field name, no
        # way for a reporter to tell us which one it was. That is what #89
        # cost us; the dump below is the whole point of this handler.
        except (KeyError, IndexError, json.JSONDecodeError,
                TypeError, AttributeError) as e:
            raise LLMError(f"Unexpected response format: {e}\n{json.dumps(data, indent=2)}")

    def _stream_openai_tools(self, messages: list[dict], system: str,
                             tools: list[dict] | None) -> Generator[LLMStreamEvent, None, None]:
        body = self._openai_body(messages, system, stream=True, tools=tools)
        # Track in-progress tool calls: {index: {"id": ..., "name": ..., "arguments_json": ...}}
        pending_tools: dict[int, dict] = {}

        stream = self._http_stream(
            self._openai_url(), self._openai_headers(), body)
        for chunk in stream:
            try:
                error = chunk.get("error")
                if error:
                    raise _classify_openai_stream_error(error)
                choices = chunk.get("choices", [])
                if not choices:
                    continue
                choice = choices[0]
                delta = choice.get("delta") or {}
                finish = choice.get("finish_reason")

                # Thinking/reasoning content (Ollama qwen3, OpenAI o1/o3)
                reasoning = delta.get("reasoning_content") or delta.get("reasoning")
                if reasoning:
                    yield LLMStreamEvent(type="thinking_delta", text=reasoning)

                # Text content: a string, or Mistral's chunk list, which can
                # carry thinking and answer in one delta (#201).
                for kind, text in _iter_openai_content(delta.get("content")):
                    yield LLMStreamEvent(
                        type="text_delta" if kind == "text" else "thinking_delta",
                        text=text)

                # Tool calls
                for tc_delta in delta.get("tool_calls") or []:
                    idx = tc_delta.get("index", 0)
                    if idx not in pending_tools:
                        pending_tools[idx] = {
                            "id": tc_delta.get("id", ""),
                            "name": "",
                            "arguments_json": "",
                        }

                    pt = pending_tools[idx]
                    if tc_delta.get("id"):
                        pt["id"] = tc_delta["id"]

                    func = tc_delta.get("function") or {}
                    if func.get("name"):
                        pt["name"] = func["name"]
                        yield LLMStreamEvent(
                            type="tool_call_start",
                            tool_call=ToolCall(id=pt["id"], name=pt["name"], arguments={}),
                        )

                    arg_chunk = func.get("arguments", "")
                    if arg_chunk:
                        pt["arguments_json"] += arg_chunk
                        yield LLMStreamEvent(type="tool_call_delta", argument_delta=arg_chunk)

                # Cut off at the output limit. Any pending tool call is
                # incomplete — its arguments JSON stops mid-object — so it is
                # deliberately dropped rather than emitted with silently
                # defaulted arguments. Record the truncation and end the turn;
                # the loop halts on it instead of acting on a partial payload
                # (issue #52).
                if finish == "length":
                    self.response_truncated = True
                    self._drain(stream)
                    yield LLMStreamEvent(type="done")
                    return

                # Finish — emit any pending tool calls regardless of
                # finish_reason, because some providers (e.g. Moonshot/Kimi)
                # return "stop" instead of "tool_calls" even when the
                # response contains tool calls.
                if finish in ("tool_calls", "stop"):
                    if pending_tools:
                        for idx, pt in sorted(pending_tools.items()):
                            try:
                                args = json.loads(pt["arguments_json"]) if pt["arguments_json"] else {}
                            except json.JSONDecodeError:
                                args = {}
                            yield LLMStreamEvent(
                                type="tool_call_end",
                                tool_call=ToolCall(id=pt["id"], name=pt["name"], arguments=args),
                            )
                    self._drain(stream)
                    yield LLMStreamEvent(type="done")
                    return

            except (KeyError, IndexError):
                continue

        yield LLMStreamEvent(type="done")

    @staticmethod
    def _convert_ollama_images(msgs: list[dict]):
        """Convert OpenAI-style content block arrays to Ollama's flat images field.

        Ollama expects: {"role": "user", "content": "text", "images": ["base64..."]}
        instead of content block arrays with image_url types.
        Modifies msgs in place.
        """
        for msg in msgs:
            if not isinstance(msg.get("content"), list):
                continue
            text_parts = []
            images = []
            for block in msg["content"]:
                if block.get("type") == "text":
                    text_parts.append(block["text"])
                elif block.get("type") == "image_url":
                    # Extract base64 from data URI: "data:image/png;base64,..."
                    url = block.get("image_url", {}).get("url", "")
                    if ";base64," in url:
                        images.append(url.split(";base64,", 1)[1])
                elif block.get("type") == "image":
                    # Internal format — shouldn't reach here but handle gracefully
                    images.append(block.get("data", ""))
            msg["content"] = "\n".join(text_parts)
            if images:
                msg["images"] = images

    # ── Anthropic ───────────────────────────────────────────────

    def _anthropic_url(self) -> str:
        return f"{self.base_url}/v1/messages"

    def _anthropic_headers(self) -> dict:
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "FreeCAD-AI",
            "x-api-key": self._resolve_api_key(),
            "anthropic-version": ANTHROPIC_API_VERSION,
        }
        # Only `type: enabled` thinking interleaves on request; adaptive
        # does it unasked, and current models never take `enabled` (#107).
        if (_thinking_kind(self.thinking) in ("preset", "budget")
                and not _current_claude_format(self.model)):
            headers["anthropic-beta"] = "interleaved-thinking-2025-05-14"
        return headers

    def _anthropic_body(self, messages: list[dict], system: str, stream: bool,
                        tools: list[dict] | None = None) -> dict:
        body = {
            "model": self.model,
            "messages": messages,
            "max_tokens": self.max_tokens,
            "stream": stream,
        }
        kind = _thinking_kind(self.thinking)
        current = _current_claude_format(self.model)
        if kind == "level" or (kind == "preset" and current):
            # Adaptive thinking: current models take nothing else (#107),
            # and a level typed on a profile is sent whatever the model —
            # if the model refuses it, its 400 says so (#108).
            effort = (self.thinking if kind == "level" else
                      {"on": "medium", "extended": "high"}[self.thinking])
            body["thinking"] = {"type": "adaptive"}
            body["output_config"] = {"effort": effort}
            # A row the user set on this profile is still theirs to send.
            if ("temperature" in self.model_params
                    and not omits_parameter(self.model_params["temperature"])):
                body["temperature"] = self.model_params["temperature"]
        elif kind in ("preset", "budget"):
            # `type: enabled` requires temperature=1 and a budget.
            budget = (int(self.thinking) if kind == "budget" else
                      {"on": 4096, "extended": 16384}[self.thinking])
            body["temperature"] = 1
            body["thinking"] = {"type": "enabled", "budget_tokens": budget}
        elif current:
            # off / default. Current models 400 on a global temperature
            # and think by default regardless; no key at all, since Opus
            # 5.5 rejects `disabled` (#107).
            if ("temperature" in self.model_params
                    and not omits_parameter(self.model_params["temperature"])):
                body["temperature"] = self.model_params["temperature"]
        else:
            temperature = self.model_params.get("temperature", self.temperature)
            if not omits_parameter(temperature):
                body["temperature"] = temperature
        if system:
            body["system"] = system
        if tools:
            body["tools"] = tools

        # Prompt caching (#47). Anthropic caches in a fixed order — tools,
        # then system, then messages — and a breakpoint caches everything
        # up to and including the block it sits on. So a single mark on
        # `system` covers the ~12.5k tool block behind it; marking both
        # would spend a second of the four available breakpoints for
        # nothing.
        #
        # Gated on tools because a cache *write* costs 1.25x a normal read.
        # Act mode re-sends the same prefix on every tool turn, so the
        # write pays for itself immediately. Plan mode sends no tools
        # (chat_widget: use_tools requires mode == "act") and often just
        # one request, which would pay the premium and never read it back.
        if self.prompt_caching and tools:
            mark = {"type": "ephemeral"}
            if system:
                body["system"] = [
                    {"type": "text", "text": system, "cache_control": mark}]
            else:
                # No system prompt to hang it on — fall back to the last
                # tool, which caches the tool block alone. Copied, because
                # the caller reuses its schema list across turns and an
                # in-place mark would accumulate over the whole session.
                body["tools"] = tools[:-1] + [dict(tools[-1], cache_control=mark)]
        return body

    def _send_anthropic(self, messages: list[dict], system: str, stream: bool = False) -> str:
        body = self._anthropic_body(messages, system, stream=False)
        data = self._http_post(self._anthropic_url(), self._anthropic_headers(), body)
        try:
            return data["content"][0]["text"]
        except (KeyError, IndexError, TypeError) as e:
            raise LLMError(f"Unexpected response format: {e}\n{json.dumps(data, indent=2)}")

    def _send_anthropic_tools(self, messages: list[dict], system: str,
                              tools: list[dict] | None) -> LLMResponse:
        body = self._anthropic_body(messages, system, stream=False, tools=tools)
        data = self._http_post(self._anthropic_url(), self._anthropic_headers(), body)
        try:
            text = ""
            tool_calls = []
            # `or`, not a get() default, on every one of these: a default
            # only fires when the key is *absent*, and a gateway is free to
            # send an explicit null instead. Same class as #89, which reached
            # a user through the OpenAI parser.
            for block in data.get("content") or []:
                if block["type"] == "text":
                    text += block["text"]
                elif block["type"] == "tool_use":
                    tool_calls.append(ToolCall(
                        id=block["id"],
                        name=block["name"],
                        arguments=block.get("input") or {},
                    ))
            stop_reason = data.get("stop_reason") or "end_turn"
            if stop_reason == "max_tokens":
                self.response_truncated = True
            return LLMResponse(text=text, tool_calls=tool_calls, stop_reason=stop_reason)
        except (KeyError, IndexError, TypeError, AttributeError) as e:
            raise LLMError(f"Unexpected response format: {e}\n{json.dumps(data, indent=2)}")

    def _stream_anthropic_tools(self, messages: list[dict], system: str,
                                tools: list[dict] | None) -> Generator[LLMStreamEvent, None, None]:
        body = self._anthropic_body(messages, system, stream=True, tools=tools)
        # Track current tool call being streamed
        current_tool_id = ""
        current_tool_name = ""
        current_tool_json = ""

        for chunk in self._http_stream(self._anthropic_url(), self._anthropic_headers(), body):
            event_type = chunk.get("type") or ""

            if event_type == "error":
                raise _classify_anthropic_stream_error(chunk.get("error") or {})

            elif event_type == "content_block_start":
                block = chunk.get("content_block") or {}
                if block.get("type") == "tool_use":
                    current_tool_id = block.get("id") or ""
                    current_tool_name = block.get("name") or ""
                    current_tool_json = ""
                    yield LLMStreamEvent(
                        type="tool_call_start",
                        tool_call=ToolCall(id=current_tool_id, name=current_tool_name, arguments={}),
                    )

            elif event_type == "content_block_delta":
                delta = chunk.get("delta") or {}
                if delta.get("type") == "text_delta":
                    text = delta.get("text", "")
                    if text:
                        yield LLMStreamEvent(type="text_delta", text=text)
                elif delta.get("type") == "thinking_delta":
                    thinking_text = delta.get("thinking", "")
                    if thinking_text:
                        yield LLMStreamEvent(type="thinking_delta", text=thinking_text)
                elif delta.get("type") == "input_json_delta":
                    json_chunk = delta.get("partial_json", "")
                    if json_chunk:
                        current_tool_json += json_chunk
                        yield LLMStreamEvent(type="tool_call_delta", argument_delta=json_chunk)

            elif event_type == "content_block_stop":
                if current_tool_name:
                    try:
                        args = json.loads(current_tool_json) if current_tool_json else {}
                    except json.JSONDecodeError:
                        args = {}
                    yield LLMStreamEvent(
                        type="tool_call_end",
                        tool_call=ToolCall(id=current_tool_id, name=current_tool_name, arguments=args),
                    )
                    current_tool_name = ""
                    current_tool_id = ""
                    current_tool_json = ""

            elif event_type == "message_stop":
                yield LLMStreamEvent(type="done")
                return

            elif event_type == "message_delta":
                # Check stop_reason
                delta = chunk.get("delta") or {}
                if delta.get("stop_reason") == "max_tokens":
                    self.response_truncated = True  # issue #52
                elif delta.get("stop_reason") == "tool_use":
                    pass  # tool_call_end already emitted from content_block_stop

        yield LLMStreamEvent(type="done")

    # ── Token accounting (#47) ──────────────────────────────────

    _USAGE_FIELDS = {
        # normalised name -> the spellings the two API styles use
        "input": ("input_tokens", "prompt_tokens"),
        "output": ("output_tokens", "completion_tokens"),
        "cache_write": ("cache_creation_input_tokens",),
        "cache_read": ("cache_read_input_tokens",),
    }

    @staticmethod
    def _count(value) -> int | None:
        # bools are ints in Python, and a provider sending `true` here would
        # otherwise be recorded as 1 token.
        if isinstance(value, bool) or not isinstance(value, int):
            return None
        return value

    def _begin_request(self) -> None:
        """Drop the previous request's counters.

        The client outlives the request — chat_widget keeps one per turn
        and stream_with_tools loops on it — so without this a response
        that reports no usage would be logged with the last one's numbers.
        Stale-but-plausible is worse than absent. ``response_truncated``
        is deliberately left alone; #52 owns its own lifecycle.
        """
        self.last_usage = None

    def _record_usage(self, chunk) -> None:
        """Merge any usage counters in ``chunk`` into ``last_usage``.

        Called for every response body and every SSE chunk, so it has to
        cope with four shapes: a non-streaming body with a top-level
        ``usage``, Anthropic's ``message_start`` (nested under ``message``),
        Anthropic's ``message_delta`` (output count only, arriving after
        the input count — hence merge rather than replace), and an
        OpenAI-style final chunk. Everything else is ignored.

        Never raises. This runs on the response path of every request, and
        a proxy with creative ideas about the usage block must not be able
        to take the chat down with it.
        """
        if not isinstance(chunk, dict):
            return
        raw = chunk.get("usage")
        if raw is None and isinstance(chunk.get("message"), dict):
            raw = chunk["message"].get("usage")
        if not isinstance(raw, dict):
            return

        found = {}
        for name, spellings in self._USAGE_FIELDS.items():
            for spelling in spellings:
                count = self._count(raw.get(spelling))
                if count is not None:
                    found[name] = count
                    break
        # OpenAI reports its cache hits nested, and has no write counter at
        # all — its cache is automatic and writes are not billed.
        details = raw.get("prompt_tokens_details")
        if isinstance(details, dict):
            cached = self._count(details.get("cached_tokens"))
            if cached is not None:
                found["cache_read"] = cached
        if not found:
            return

        merged = dict(self.last_usage) if self.last_usage else {
            "input": 0, "output": 0, "cache_write": 0, "cache_read": 0}
        merged.update(found)
        self.last_usage = merged

    def _drain(self, stream) -> None:
        """Pull whatever is left of ``stream`` so the usage chunk arrives.

        An OpenAI-style stream puts its counters in a final chunk *after*
        the one carrying finish_reason (`choices` empty, `usage` set), so a
        consumer that returns on finish_reason closes the generator one
        chunk too early -- and `_log_usage`, firing from that generator's
        `finally`, finds nothing to report. What is left is the usage chunk
        and `[DONE]`, so this is two reads, not a second response.

        Gated on log_usage: without the opt-in the request never asked for
        that chunk, and waiting on a socket for a turn that is already over
        would be a cost with nothing to collect.
        """
        if not self.log_usage:
            return
        try:
            for _ in stream:
                pass
        except Exception:
            # A truncated or misbehaving tail must not lose a turn the user
            # has already been shown. Missing counters is the lesser harm.
            pass

    def _log_usage(self) -> None:
        """Emit one line per request, to the log and the Report view."""
        usage = self.last_usage
        if not self.log_usage:
            return
        if not usage:
            # Asked for counters and got none. Say so once, or the user is
            # left reading an empty Report view unable to tell a broken
            # workbench from a provider that simply does not report.
            global _USAGE_SILENCE_REPORTED
            if not _USAGE_SILENCE_REPORTED:
                _USAGE_SILENCE_REPORTED = True
                self._emit(
                    "token usage logging is on, but {} returned no usage "
                    "counters. The provider may not report them; there is "
                    "nothing to measure on this endpoint.".format(
                        self.provider_name))
            return
        # Anthropic's input_tokens EXCLUDES whatever was served from cache;
        # OpenAI's prompt_tokens already INCLUDES its cached_tokens. Same
        # idea, different denominator — computing one share both ways would
        # quietly overstate the hit rate on Anthropic.
        if self.api_style == "anthropic":
            prompt = usage["input"] + usage["cache_read"] + usage["cache_write"]
        else:
            prompt = usage["input"]
        share = (100.0 * usage["cache_read"] / prompt) if prompt else 0.0
        self._emit(
            "tokens: prompt={} (cache read {} = {:.0f}%, written {}), "
            "completion={}".format(prompt, usage["cache_read"], share,
                                   usage["cache_write"], usage["output"]))

    @staticmethod
    def _emit(msg: str) -> None:
        """One line to the log and, when there is a GUI, the Report view."""
        logger.info(msg)
        try:
            import FreeCAD as _App
            _App.Console.PrintMessage("[FreeCAD AI] {}\n".format(msg))
        except Exception:
            pass

    # ── HTTP helpers ────────────────────────────────────────────

    _MAX_RETRIES = 5
    _BASE_BACKOFF = 2  # seconds

    # A client that is not the last fallback candidate sets this to 0, so
    # a rate-limited profile hands over at once instead of backing off
    # for minutes (#104).
    max_retries = _MAX_RETRIES

    def _check_ssl(self, url: str) -> None:
        """Raise LLMError if HTTPS is requested but SSL is unavailable."""
        if url.startswith("https") and not _HAS_SSL:
            raise LLMError(
                "HTTPS is not available (Python _ssl module missing). "
                "This can happen with snap-packaged FreeCAD. "
                "Use Ollama (http://localhost:11434) or fix the snap's Python SSL support."
            )

    def _get_retry_delay(self, error: urllib.error.HTTPError, attempt: int) -> float:
        """Calculate retry delay from Retry-After header or exponential backoff."""
        retry_after = error.headers.get("Retry-After") if error.headers else None
        if retry_after:
            try:
                return max(float(retry_after), 1.0)
            except ValueError:
                pass
        return self._BASE_BACKOFF * (2 ** attempt) + random.uniform(0, 1)

    def _http_post(self, url: str, headers: dict, body: dict) -> dict:
        """Make an HTTP POST request with retry on 429. Returns parsed JSON."""
        self._begin_request()
        self._check_ssl(url)
        payload = json.dumps(body).encode("utf-8")
        timeout = 300 if self.provider_name in _LOCAL_PROVIDERS else 120
        ctx = self._ssl_ctx if url.startswith("https") else None

        for attempt in range(self.max_retries + 1):
            req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
            try:
                with urllib.request.urlopen(req, context=ctx, timeout=timeout) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                    self._record_usage(data)
                    self._log_usage()
                    return data
            except urllib.error.HTTPError as e:
                if e.code == 429 and attempt < self.max_retries:
                    delay = self._get_retry_delay(e, attempt)
                    logger.warning("Rate limited (429), retrying in %.1fs (attempt %d/%d)",
                                   delay, attempt + 1, self.max_retries)
                    time.sleep(delay)
                    continue
                raise self._classify_error(e)
            except urllib.error.URLError as e:
                raise self._classify_error(e)
            except Exception as e:
                raise self._classify_error(e)

    def _http_stream(self, url: str, headers: dict, body: dict) -> Generator[dict, None, None]:
        """Make a streaming HTTP POST with retry on 429. Yields parsed SSE data chunks."""
        self._begin_request()
        self._check_ssl(url)
        payload = json.dumps(body).encode("utf-8")
        timeout = 300 if self.provider_name in _LOCAL_PROVIDERS else 120
        ctx = self._ssl_ctx if url.startswith("https") else None

        resp = None
        for attempt in range(self.max_retries + 1):
            req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
            try:
                resp = urllib.request.urlopen(req, context=ctx, timeout=timeout)
                break
            except urllib.error.HTTPError as e:
                if e.code == 429 and attempt < self.max_retries:
                    delay = self._get_retry_delay(e, attempt)
                    logger.warning("Rate limited (429), retrying in %.1fs (attempt %d/%d)",
                                   delay, attempt + 1, self.max_retries)
                    time.sleep(delay)
                    continue
                raise self._classify_error(e)
            except urllib.error.URLError as e:
                raise self._classify_error(e)
            except Exception as e:
                raise self._classify_error(e)

        try:
            buffer = ""
            for raw_line in self._read_lines(resp):
                line = raw_line.decode("utf-8")
                buffer += line
                # Process complete lines
                while "\n" in buffer:
                    text_line, buffer = buffer.split("\n", 1)
                    text_line = text_line.strip()

                    if not text_line:
                        continue
                    if text_line.startswith(":"):
                        # SSE comment, skip
                        continue
                    if text_line == "data: [DONE]":
                        return
                    if text_line.startswith("event:"):
                        # Anthropic uses event: lines but the data follows on next line
                        continue
                    if text_line.startswith("data: "):
                        json_str = text_line[6:]
                        try:
                            chunk = json.loads(json_str)
                        except json.JSONDecodeError:
                            continue
                        # Every streaming path funnels through here, so one
                        # hook covers all eight of them (#47). Anthropic
                        # splits its counts over message_start and
                        # message_delta, so this fires more than once per
                        # request — _record_usage merges rather than
                        # replaces, and the summary is logged once below.
                        self._record_usage(chunk)
                        yield chunk
        finally:
            resp.close()
            self._log_usage()

    @staticmethod
    def _read_lines(resp):
        """Yield the response's lines; a dropped read is an LLMError.

        A server that sends headers and then stalls times out here, before
        the first event, which is exactly when the fallback walker still
        switches profiles (#104).
        """
        try:
            yield from resp
        except OSError as e:
            raise LLMError(f"Request failed: {e}", kind="unreachable") from e

    @staticmethod
    def _classify_error(e: Exception) -> LLMError:
        """Build the classified ``LLMError`` for a caught request exception.

        One function so ``_http_post`` and ``_http_stream`` raise
        identically (#104) instead of keeping two copies of the same
        classification in sync. The retry decision itself — whether to
        back off and try again — stays in each loop; this only runs once
        a loop has decided to give up and raise.
        """
        if isinstance(e, urllib.error.HTTPError):
            error_body = ""
            try:
                error_body = e.read().decode("utf-8")
            except Exception:
                pass
            return LLMError(
                f"HTTP {e.code}: {e.reason}\n{error_body}", status=e.code,
                kind="unreachable" if e.code >= 500 or e.code == 429
                else "config")
        if isinstance(e, urllib.error.URLError):
            return LLMError(f"Connection error: {e.reason}",
                            kind="unreachable")
        # A timeout is an OSError; anything else is a local fault.
        return LLMError(f"Request failed: {e}",
                        kind="unreachable" if isinstance(e, OSError)
                        else "config")


# Models that require thinking content to be stripped from conversation
# history.  Matched case-insensitively against the start of the model name.
_STRIP_THINKING_MODELS = (
    "gemma",     # Gemma 3/4: "No Thinking Content in History"
)


def should_strip_thinking(model: str, override: bool | None = None) -> bool:
    """Determine whether thinking/reasoning content should be stripped from history.

    Args:
        model: Model name string.
        override: Explicit user setting from config.strip_thinking_history.
            None=auto-detect from model name, True/False=user override.
    """
    if override is not None:
        return override
    model_lower = (model or "").lower()
    return any(model_lower.startswith(prefix) for prefix in _STRIP_THINKING_MODELS)


def resolve_profile(cfg, utility: str | None = None):
    """Return the ProviderConfig a call site should use.

    ``utility`` is a call-site identifier ("compaction", "skill_eval",
    "tool_optimize", "rerank"). None, unmapped, empty, or naming a profile
    that no longer exists all mean "inherit the active profile" — a
    deleted profile must never make the workbench unusable.
    """
    if utility:
        label = cfg.utility_profiles.get(utility, "")
        if label and label in cfg.profiles:
            return cfg.profiles[label]
    return cfg.provider


def resolve_params(cfg, profile) -> dict:
    """Return the sampling parameters a profile runs with.

    The profile is authoritative: what the Model Parameters table shows
    for a profile is exactly what that profile sends, so removing a row
    removes the parameter. ``cfg.model_params`` — the old per-model dict
    keyed by model name — is legacy and no longer read; it used to be
    underlaid here, which no widget could write and which therefore made
    Remove a no-op and stopped two profiles on one model from disagreeing.
    Migration folds it into ``profile.params`` once, on upgrade.

    ``cfg`` stays in the signature: every call site has one, and the
    resolution rule is the kind of thing that grows a config input again.
    Returns a fresh dict — callers must never alias the profile's own.
    """
    return dict(profile.params)


def take_max_tokens_row(params: dict, label: str) -> int | None:
    """Pop a profile's ``max_tokens`` params row; return it if usable.

    The row is the per-profile output cap (#103). It never travels as a
    request param — ``max_tokens`` is reserved in both request builders —
    so it is removed from ``params`` whatever its value. A value that is
    not a positive integer falls back to the caller's default, with a
    warning: silently ignoring it would leave the user no way to tell why
    their row did nothing.
    """
    if "max_tokens" not in params:
        return None
    raw = params.pop("max_tokens")
    if isinstance(raw, int) and not isinstance(raw, bool) and raw > 0:
        return raw
    if isinstance(raw, float) and raw.is_integer() and raw > 0:
        return int(raw)
    logger.warning(
        'max_tokens row %s in profile "%s" ignored — not a positive integer',
        json.dumps(raw, default=str), label)
    return None


def _profile_label(cfg, profile) -> str:
    """The key ``profile`` is stored under in ``cfg.profiles``."""
    for label, candidate in cfg.profiles.items():
        if candidate is profile:
            return label
    return cfg.active_profile


def create_client(cfg=None, utility: str | None = None, *,
                  max_tokens: int | None = None,
                  temperature: float | None = None,
                  thinking: str | None = None,
                  cache_key: str = "",
                  profile: str | None = None) -> LLMClient:
    """Build an LLMClient for one call site.

    Connection settings (vendor, url, key, model, params) come from the
    resolved profile. Job settings (max_tokens, temperature, thinking)
    come from the config unless the call site overrides them — the
    reranker wants 1024 tokens and no thinking whichever profile it runs
    on. A valid ``max_tokens`` row in the profile's params, and a
    profile's own ``thinking`` value, sit between the two: they beat the
    config, never a call-site override (#103, #108).

    An empty ``api_key`` on the profile falls back to the vendor-wide
    default in ``cfg.provider_keys``, so one Anthropic secret serves every
    Anthropic profile while a gateway-authenticated Ollama profile can
    still carry its own.

    ``profile`` names a profile by label and wins over ``utility``; the
    fallback walker uses it (#104). An unknown label means the same as
    None, so a profile deleted mid-turn never breaks the chat.
    """
    from ..config import context_window_for, get_config
    if cfg is None:
        cfg = get_config()
    chosen = (cfg.profiles[profile] if profile in cfg.profiles
              else resolve_profile(cfg, utility))

    params = resolve_params(cfg, chosen)
    row_cap = take_max_tokens_row(params, _profile_label(cfg, chosen))
    if max_tokens is None:
        max_tokens = row_cap if row_cap is not None else cfg.max_tokens
    if thinking is None:
        thinking = (chosen.thinking if chosen.thinking is not None
                    else cfg.thinking)

    return LLMClient(
        provider_name=chosen.name,
        base_url=chosen.base_url,
        api_key=chosen.api_key or cfg.provider_keys.get(chosen.name, ""),
        model=chosen.model,
        max_tokens=max_tokens,
        temperature=cfg.temperature if temperature is None else temperature,
        thinking=thinking,
        model_params=params,
        # Job settings like the three above, but with no call-site override:
        # caching is a property of the conversation, not of one call, and a
        # utility client (reranker, vision probe) sends a different prefix
        # every time anyway — nothing there would ever be re-read.
        prompt_caching=cfg.optimize_prompt_caching and utility is None,
        log_usage=cfg.log_token_usage,
        cache_key=cache_key,
        reasoning_history=chosen.reasoning_history,
        context_window=context_window_for(cfg, chosen),
    )


def create_client_from_config(*, cache_key: str = "") -> LLMClient:
    """Chat client from the active profile. Kept for third-party hooks."""
    return create_client(cache_key=cache_key)
