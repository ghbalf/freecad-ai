"""Commands for connecting an external agent to our MCP server (#139)."""

import json
import shlex
import pytest

from freecad_ai.agent_recipes import (
    DEFAULT_AGENT_RECIPES, TOKEN_ENV_REF, dialable_url, generic_snippets,
    launch_line, render_command, uses_env_token, valid_recipes)

URL = "http://127.0.0.1:3000/mcp"
CLAUDE = next(r for r in DEFAULT_AGENT_RECIPES if r["name"] == "Claude Code")
VALID = {"name": "Agent", "template": "agent add {url}{header_args}",
         "header_arg": " -H {header}", "docs_url": "https://example.org",
         "tested": False}


def test_claude_command_without_token():
    assert render_command(CLAUDE, URL, None) == (
        "claude mcp add --transport http freecad http://127.0.0.1:3000/mcp")


def test_claude_command_with_token():
    assert render_command(CLAUDE, URL, "tok").endswith(
        "-H 'Authorization: Bearer tok'")


def test_token_needing_quotes():
    cmd = render_command(CLAUDE, URL, "a'b $x")
    assert shlex.split(cmd)[-1] == "Authorization: Bearer a'b $x"


def test_wildcard_host_shows_loopback():
    assert dialable_url("0.0.0.0", 3000) == "http://127.0.0.1:3000/mcp"
    assert dialable_url("::", 3000) == "http://[::1]:3000/mcp"


def test_wildcard_host_uses_first_remote_allowed_host():
    # Agents on other machines dial a name from the allowlist (#190).
    hosts = ["localhost", "192.168.1.50", "pn50"]
    assert dialable_url("0.0.0.0", 3000, hosts) == "http://192.168.1.50:3000/mcp"


def test_wildcard_host_with_only_loopback_names_shows_loopback():
    assert dialable_url("0.0.0.0", 3000, []) == "http://127.0.0.1:3000/mcp"
    assert dialable_url("0.0.0.0", 3000, ["LocalHost", "127.0.0.1", "::1"]) \
        == "http://127.0.0.1:3000/mcp"


def test_wildcard_ipv6_with_ipv6_entry_is_bracketed():
    assert dialable_url("::", 3000, ["fd00::5"]) == "http://[fd00::5]:3000/mcp"


def test_concrete_host_ignores_allowed_hosts():
    assert dialable_url("192.168.1.7", 3000, ["pn50"]) \
        == "http://192.168.1.7:3000/mcp"


def test_malformed_entries_are_skipped():
    entries = [42, {"name": "x"}, {**VALID, "template": "{nope}"},
               {**VALID, "tested": "yes"}, VALID]
    kept, warnings = valid_recipes(entries)
    assert kept == [VALID]
    assert len(warnings) == 4


def test_valid_recipes_never_raises_on_a_non_list():
    assert valid_recipes(None)[0] == []
    assert valid_recipes("claude")[0] == []


def test_defaults_are_valid():
    kept, warnings = valid_recipes(DEFAULT_AGENT_RECIPES)
    assert warnings == []
    assert len(kept) == len(DEFAULT_AGENT_RECIPES)
    assert all(r["docs_url"].startswith("https://") for r in kept)
    assert [r["name"] for r in kept if r["tested"] is True] == ["Claude Code"]


def test_generic_json_omits_headers_without_token():
    snip = generic_snippets(URL, None)
    assert snip["header"] == ""
    assert json.loads(snip["json"]) == {
        "mcpServers": {"freecad": {"type": "http", "url": URL}}}


def test_generic_json_with_token():
    snip = generic_snippets(URL, "tok")
    assert snip["url"] == URL
    assert snip["header"] == "Authorization: Bearer tok"
    server = json.loads(snip["json"])["mcpServers"]["freecad"]
    assert server["headers"]["Authorization"] == "Bearer tok"


@pytest.mark.parametrize("template", [
    "x {url!x}", "x {url:d}", "x {url:{0}}", "x {url:>{header_args}}",
    "x {url!s}",
])
def test_format_spec_or_conversion_is_rejected(template):
    """parse() reports these as the field 'url', but .format raises at
    render time, which took the whole MCP page down (final review #1)."""
    entry = dict(DEFAULT_AGENT_RECIPES[0], template=template)
    kept, warnings = valid_recipes([entry])
    assert kept == [] and len(warnings) == 1


def test_format_spec_in_header_arg_is_rejected():
    entry = dict(DEFAULT_AGENT_RECIPES[0], header_arg=" -H {header:>9}")
    assert valid_recipes([entry])[0] == []


# --- #146: the token from an environment variable ---------------------------

def test_claude_default_uses_env_token():
    assert uses_env_token(CLAUDE)
    assert not any(uses_env_token(r) for r in DEFAULT_AGENT_RECIPES
                   if r["name"] != "Claude Code")


def test_env_ref_renders_unexpanded():
    cmd = render_command(CLAUDE, URL, TOKEN_ENV_REF)
    assert cmd.endswith("-H 'Authorization: Bearer ${FREECAD_MCP_TOKEN}'")


def test_launch_line_for_cmd():
    assert launch_line(CLAUDE, "cmd:secret-tool lookup service fc") == \
        'FREECAD_MCP_TOKEN="$(secret-tool lookup service fc)" claude'


def test_launch_line_strips_source():
    assert launch_line(CLAUDE, "  cmd:  secret-tool lookup a b ") == \
        'FREECAD_MCP_TOKEN="$(secret-tool lookup a b)" claude'


def test_launch_line_quotes_file_path():
    assert launch_line(CLAUDE, "file:/home/me/my token") == \
        "FREECAD_MCP_TOKEN=\"$(cat '/home/me/my token')\" claude"


def test_launch_line_expands_home(monkeypatch):
    monkeypatch.setenv("HOME", "/home/me")
    assert launch_line(CLAUDE, "file:~/tok") == \
        'FREECAD_MCP_TOKEN="$(cat /home/me/tok)" claude'


def test_launch_line_none_for_literal():
    assert launch_line(CLAUDE, "abc") is None
    assert launch_line(CLAUDE, "") is None


def test_non_bool_env_token_is_rejected():
    kept, warnings = valid_recipes([dict(CLAUDE, env_token="yes")])
    assert kept == [] and "env_token" in warnings[0]


def test_missing_env_token_is_valid():
    old = {k: v for k, v in CLAUDE.items() if k != "env_token"}
    assert valid_recipes([old])[0] == [old]
