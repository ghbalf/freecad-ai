"""MCP tool calls stay off the GUI thread, and a dead server fails them fast.

An MCP tool handler only writes a request to the server's pipe and waits for
the reply; it never touches FreeCAD. Registered with the default
``main_thread=True`` it ran on the GUI thread, which froze the UI for as long
as the server took, and deadlocked outright when the server itself needed
the GUI thread (a server that drives FreeCAD through an RPC addon). With the
server killed, the stdio reader exited on EOF without failing the requests
in flight, so the caller still sat out its full timeout (600 s by default).
"""

import subprocess
import sys
import threading
import time
from unittest.mock import MagicMock

from freecad_ai.mcp import protocol
from freecad_ai.mcp.client import MCPClient, MCPToolInfo
from freecad_ai.mcp.manager import MCPManager
from freecad_ai.mcp.transport import StdioClientTransport
from freecad_ai.tools.registry import ToolRegistry


# ---------------------------------------------------------------------------
# Registration: MCP tools run on the worker, like execute_code_headless
# ---------------------------------------------------------------------------

def _manager_with_one_tool(schema):
    manager = MCPManager()
    client = MagicMock(spec=MCPClient)
    client.name = "srv"
    client.is_connected = True
    client.tools = [MCPToolInfo("do_it", "Does it", schema)]
    client.get_tool_schema.return_value = {"type": "object", "properties": {}}
    manager._clients["srv"] = client
    return manager


def test_eager_mcp_tool_is_registered_off_the_main_thread():
    manager = _manager_with_one_tool({"type": "object", "properties": {}})
    registry = ToolRegistry()
    manager.register_tools_into(registry)

    assert registry.get("srv__do_it").main_thread is False


def test_deferred_mcp_tool_is_registered_off_the_main_thread():
    manager = _manager_with_one_tool(None)
    registry = ToolRegistry()
    manager.register_tools_into(registry)

    tool = registry.get("srv__do_it")
    assert tool.has_deferred_params
    assert tool.main_thread is False


# ---------------------------------------------------------------------------
# Transport: EOF on the server's stdout fails every request in flight
# ---------------------------------------------------------------------------

# A "server" that reads requests and never answers them.
_SILENT_SERVER = "import sys\nfor line in sys.stdin:\n    pass\n"


def _wait_for(predicate, timeout=5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return predicate()


def test_pending_request_fails_when_the_server_dies():
    transport = StdioClientTransport([sys.executable, "-c", _SILENT_SERVER])
    transport.start()
    outcome = {}

    def call():
        started = time.monotonic()
        try:
            outcome["response"] = transport.send_request(
                "tools/call", {"name": "do_it", "arguments": {}}, timeout=60)
        except Exception as e:  # TimeoutError without the fix
            outcome["exception"] = e
        outcome["elapsed"] = time.monotonic() - started

    caller = threading.Thread(target=call, daemon=True)
    try:
        caller.start()
        assert _wait_for(lambda: len(transport._pending) == 1), \
            "the request should be pending"

        transport._process.kill()
        caller.join(timeout=5)

        assert not caller.is_alive(), \
            "the caller is still waiting 5 s after the server died"
        assert "exception" not in outcome, outcome.get("exception")
        error = outcome["response"]["error"]
        assert error["code"] == protocol.INTERNAL_ERROR
        assert "closed the connection" in error["message"]
        assert transport._pending == {}
    finally:
        transport.stop()


def test_eof_leaves_an_already_answered_request_alone():
    transport = StdioClientTransport([sys.executable, "-c", _SILENT_SERVER])
    answered = {"jsonrpc": "2.0", "id": 1, "result": {"ok": True}}
    waiting = threading.Event()
    transport._pending = {
        1: {"event": threading.Event(), "response": answered},
        2: {"event": waiting, "response": None},
    }

    transport._fail_pending("MCP server closed the connection")

    assert transport._pending[1]["response"] is answered
    assert waiting.is_set()
    assert transport._pending[2]["response"]["error"]["code"] == protocol.INTERNAL_ERROR


def test_a_server_that_answers_still_gets_through():
    """The EOF handling must not get in the way of the normal path."""
    echo_server = (
        "import json, sys\n"
        "for line in sys.stdin:\n"
        "    msg = json.loads(line)\n"
        "    sys.stdout.write(json.dumps({'jsonrpc': '2.0', 'id': msg['id'],\n"
        "                                 'result': {'echo': msg['method']}}) + '\\n')\n"
        "    sys.stdout.flush()\n"
    )
    transport = StdioClientTransport([sys.executable, "-c", echo_server])
    transport.start()
    try:
        response = transport.send_request("ping", timeout=10)
    finally:
        transport.stop()

    assert response["result"] == {"echo": "ping"}
    assert transport._pending == {}
