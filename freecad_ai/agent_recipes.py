"""Commands that connect an external agent to our MCP server (#139).

The recipes a user sees live in their config (``mcp_agent_recipes``), not
here: agent CLIs change their syntax faster than we release, so the user
must be able to fix an entry. ``DEFAULT_AGENT_RECIPES`` only seeds that
key once and backs "Reset to defaults". Append-only, like the provider list.

Stdlib only (plus the stdlib-only ``utils.secret_source``), and no
``freecad_ai.mcp`` import: ``config`` reads this module.
"""

import copy
import json
import os
import shlex
import string

from .utils.secret_source import secret_source_kind

# The variable an agent reads the token from when FreeCAD AI's token is a
# cmd:/file: source (#146). Not MCP_AUTH_TOKEN, which the server reads.
TOKEN_ENV_VAR = "FREECAD_MCP_TOKEN"
TOKEN_ENV_REF = "${" + TOKEN_ENV_VAR + "}"

# Each syntax is copied from the docs_url page. Only Claude Code was run by
# the maintainer. "env_token": the agent expands ${VAR} in the headers it
# stores; for Claude Code that was verified 2026-12-08 on 2.1.337 (a header
# stored by `claude mcp add -H` in ~/.claude.json is expanded on connect).
# The others document expansion only for stdio `env`, so they don't get it. Codex is absent on purpose: `codex mcp add` takes a bearer
# token only via an environment-variable name, not as a header.
DEFAULT_AGENT_RECIPES = (
    {
        "name": "Claude Code",
        "template": "claude mcp add --transport http freecad {url}{header_args}",
        "header_arg": " -H {header}",
        "docs_url": "https://code.claude.com/docs/en/mcp",
        "tested": True,
        "env_token": True,
    },
    {
        "name": "Gemini CLI",
        "template": "gemini mcp add --transport http{header_args} freecad {url}",
        "header_arg": " --header {header}",
        "docs_url": "https://github.com/google-gemini/gemini-cli/blob/main/docs/tools/mcp-server.md",
        "tested": False,
    },
    {
        "name": "Qwen Code",
        "template": "qwen mcp add --transport http freecad {url}{header_args}",
        "header_arg": " --header {header}",
        "docs_url": "https://github.com/QwenLM/qwen-code/blob/main/docs/users/features/mcp.md",
        "tested": False,
    },
)

_FIELDS = {"name": str, "template": str, "header_arg": str,
           "docs_url": str, "tested": bool}
_OPTIONAL = {"env_token": bool}
_ALLOWED = {"template": {"url", "header_args"}, "header_arg": {"header"}}


_LOOPBACK_NAMES = frozenset({"127.0.0.1", "localhost", "::1"})


def dialable_url(host: str, port: int, allowed_hosts=()) -> str:
    """The URL an agent dials. A wildcard bind is not an address: it means
    "agents elsewhere", so use the first non-loopback allowed host, the name
    those agents send; with none, the agent is on this machine (#190)."""
    if host in ("0.0.0.0", "::"):
        remote = [h for h in allowed_hosts if h.lower() not in _LOOPBACK_NAMES]
        host = remote[0] if remote else {"0.0.0.0": "127.0.0.1"}.get(host, "::1")
    if ":" in host:
        host = f"[{host}]"
    return f"http://{host}:{port}/mcp"


def _placeholders(text: str) -> set:
    """Field names in ``text``. A format spec or conversion ("{url:d}",
    "{url!x}") is reported as its own pseudo-name: parse() accepts them,
    but .format() raises on them at render time."""
    names = set()
    for _, field, spec, conv in string.Formatter().parse(text):
        if field is None:
            continue
        if spec or conv:
            names.add(f"{field}:{spec}" if spec else f"{field}!{conv}")
        else:
            names.add(field)
    return names


def _problem(entry) -> str | None:
    if not isinstance(entry, dict):
        return "not an object"
    for key, kind in _FIELDS.items():
        if not isinstance(entry.get(key), kind):
            return f"field {key!r} missing or not {kind.__name__}"
    for key, kind in _OPTIONAL.items():
        if key in entry and not isinstance(entry[key], kind):
            return f"field {key!r} is not {kind.__name__}"
    for key, allowed in _ALLOWED.items():
        try:
            unknown = _placeholders(entry[key]) - allowed
        except ValueError as e:
            return f"field {key!r}: {e}"
        if unknown:
            return f"field {key!r} has unknown placeholder(s) {sorted(unknown)}"
    return None


def valid_recipes(entries) -> tuple[list[dict], list[str]]:
    """Usable entries, and one warning per skipped one. Never raises."""
    if not isinstance(entries, (list, tuple)):
        return [], [f"mcp_agent_recipes is not a list: {type(entries).__name__}"]
    kept, warnings = [], []
    for i, entry in enumerate(entries):
        problem = _problem(entry)
        if problem:
            warnings.append(f"mcp_agent_recipes[{i}] skipped: {problem}")
        else:
            kept.append(entry)
    return kept, warnings


def _auth_header(token: str) -> str:
    return f"Authorization: Bearer {token}"


def render_command(recipe: dict, url: str, token: str | None) -> str:
    header_args = ""
    if token:
        header_args = recipe["header_arg"].format(
            header=shlex.quote(_auth_header(token)))
    return recipe["template"].format(url=url, header_args=header_args)


def uses_env_token(recipe: dict) -> bool:
    """Whether ``recipe``'s agent expands ${VAR} in the headers it stores."""
    return recipe.get("env_token") is True


def launch_line(recipe: dict, source: str) -> str | None:
    """A POSIX shell line starting the agent with the token in
    ``TOKEN_ENV_VAR``, read from the cmd:/file: ``source``; None for a
    literal token. Nothing is run here: the user's shell runs it."""
    source = (source or "").strip()
    kind = secret_source_kind(source)
    if kind is None:
        return None
    spec = source[len(kind) + 1:].strip()
    if kind == "file":
        # Expanded as resolve_secret() does: inside quotes the shell wouldn't.
        path = os.path.expandvars(os.path.expanduser(spec))
        spec = f"cat {shlex.quote(path)}"
    prog = recipe["template"].split()[0]
    return f'{TOKEN_ENV_VAR}="$({spec})" {prog}'


def generic_snippets(url: str, token: str | None) -> dict:
    """URL, header line and a JSON block: built in code, never stale."""
    server: dict = {"type": "http", "url": url}
    if token:
        server["headers"] = {"Authorization": f"Bearer {token}"}
    return {
        "url": url,
        "header": _auth_header(token) if token else "",
        "json": json.dumps({"mcpServers": {"freecad": server}}, indent=2),
    }


def _defaults() -> list[dict]:
    return copy.deepcopy(list(DEFAULT_AGENT_RECIPES))


def seed_recipes(cfg) -> bool:
    """Fill an absent key (None) with the defaults, once. ``[]`` stays empty."""
    if cfg.mcp_agent_recipes is not None:
        return False
    cfg.mcp_agent_recipes = _defaults()
    return True


def migrate_recipes(cfg) -> bool:
    """Give an unedited, pre-#146 Claude Code entry its ``env_token``.

    Only an entry equal to the old default changes; an edited one is the
    user's, and "Reset to defaults" offers them the new form.
    """
    recipes = cfg.mcp_agent_recipes
    if not isinstance(recipes, list):
        return False
    changed = False
    for new in DEFAULT_AGENT_RECIPES:
        if "env_token" not in new:
            continue
        old = {k: v for k, v in new.items() if k != "env_token"}
        for i, entry in enumerate(recipes):
            if entry == old:
                recipes[i] = copy.deepcopy(new)
                changed = True
    return changed


def reset_recipes(current: list, config_dir: str, now) -> tuple[list, str | None]:
    """The defaults, after backing ``current`` up when it differs from them.

    The backup goes to ``<config_dir>/mcp_agent_recipes.<YYYYMMDD-HHMMSS>.json``
    (``-1``, ``-2`` … on a same-second clash; never overwritten). An OSError
    from writing it propagates, so a caller cannot replace what it failed to
    save. Neither mutates ``current`` nor saves the config.
    """
    if current == list(DEFAULT_AGENT_RECIPES):
        return _defaults(), None
    stem = os.path.join(
        config_dir, f"mcp_agent_recipes.{now.strftime('%Y%m%d-%H%M%S')}")
    data = json.dumps(current, indent=2)
    n = 0
    while True:
        path = f"{stem}{f'-{n}' if n else ''}.json"
        try:
            with open(path, "x") as f:  # "x": fail rather than overwrite
                f.write(data)
            return _defaults(), path
        except FileExistsError:
            n += 1
