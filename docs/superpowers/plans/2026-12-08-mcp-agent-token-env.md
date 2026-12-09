# Agent snippets read the MCP token from an env var (#146) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** When the MCP token comes from `cmd:`/`file:`, the connect box's
command for an agent that expands `${VAR}` stores
`Authorization: Bearer ${FREECAD_MCP_TOKEN}` instead of the token. The box
also shows a launch line that sets the variable.

**Architecture:** `agent_recipes.py` gains the constants, an optional
`env_token` recipe field, a launch-line renderer and a one-time migration
(hooked next to `seed_recipes` in `config.load_config`). `mcp_page.py`
renders the command with the env reference for such recipes and adds a
Launch row. The existing "resolve only if the placeholder is in the text"
copy logic then never reads the secret for that command.

**Tech Stack:** Python 3.11 stdlib, Qt via `freecad_ai/ui/compat.py`
(PySide2/6), pytest.

**Spec:** `docs/superpowers/specs/2026-12-08-mcp-agent-token-env-design.md`

## Global Constraints

- Applies only when the token field holds `cmd:` or `file:`
  (`secret_source_kind(field)` is not None). A literal token or an empty
  field renders exactly as today.
- Variable name `FREECAD_MCP_TOKEN`; reference text `${FREECAD_MCP_TOKEN}`.
- `env_token` is optional, bool when present, and missing means `False`.
  The recipe list stays append-only.
- Claude Code default gets `"env_token": True`. Gemini CLI and Qwen Code
  get no `env_token` (False).
- Launch line: `cmd:X` gives `FREECAD_MCP_TOKEN="$(X)" <prog>`, and
  `file:P` gives `FREECAD_MCP_TOKEN="$(cat <shlex.quote(P')>)" <prog>`,
  where P' is P with `~` and `$VARS` expanded exactly as `resolve_secret`
  does (inside single quotes the shell would not).
  `<prog>` is the first word of the recipe template.
- On Windows (`mcp_page._is_windows()`, i.e. `os.name == "nt"`) there is no launch line, only the note
  naming the variable.
- Typing in the token field never runs a command (#141). Copying the
  env-form command or the launch line never reads the secret.
- Run tests with `env PYTHONPATH= .venv/bin/pytest …` and
  `--ignore=tests/unit/test_document_attach.py`.
- Imports to Qt only through `freecad_ai/ui/compat.py`. Use flat enums.

## Review Focus

1. A user-edited Claude entry (any field differs) must not be migrated.
   Covered by `test_migrate_leaves_edited_entry`.
2. `cmd:` with surrounding spaces, e.g. `"cmd:  secret-tool lookup a b "`,
   must give `$(secret-tool lookup a b)`, not stray blanks or a lost
   command. Covered by `test_launch_line_strips_source`.
3. A `file:` path with spaces or quotes must stay one shell word. Covered
   by `test_launch_line_quotes_file_path`.
4. Switching the agent combo to Gemini with a `cmd:` source must hide the
   Launch row and show the plain-text warning. Switching back to Claude
   must show the row again. Covered by `test_switching_agent_toggles_launch_row`.
5. A non-bool `env_token` (e.g. `"yes"`) must skip that recipe with a
   warning, not crash or count as true. Covered by
   `test_non_bool_env_token_is_rejected`.

---

### Task 1: Recipe model: env reference, launch line, migration

**Files:**
- Modify: `freecad_ai/agent_recipes.py`
- Modify: `freecad_ai/config.py` (the `seed_recipes` block in `load_config`)
- Test: `tests/unit/test_agent_recipes.py`, `tests/unit/test_agent_recipes_config.py`

**Interfaces:**
- Produces, in `freecad_ai/agent_recipes.py`:
  - `TOKEN_ENV_VAR = "FREECAD_MCP_TOKEN"`
  - `TOKEN_ENV_REF = "${FREECAD_MCP_TOKEN}"`
  - `uses_env_token(recipe: dict) -> bool`: `recipe.get("env_token") is True`.
  - `launch_line(recipe: dict, source: str) -> str | None`. `source` is the
    raw token field. Returns None for a literal source.
  - `migrate_recipes(cfg) -> bool`: True if it changed `cfg.mcp_agent_recipes`.

- [ ] **Step 1: Write the failing tests** (append to `tests/unit/test_agent_recipes.py`)

```python
CLAUDE = DEFAULT_AGENT_RECIPES[0]

def test_claude_default_uses_env_token():
    assert uses_env_token(CLAUDE)
    assert not any(uses_env_token(r) for r in DEFAULT_AGENT_RECIPES[1:])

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
```

Append to `tests/unit/test_agent_recipes_config.py`:

```python
OLD_CLAUDE = {k: v for k, v in DEFAULT_AGENT_RECIPES[0].items() if k != "env_token"}

class TestMigrateEnvToken:
    def test_unedited_claude_entry_gains_env_token(self, staged):
        staged.write_text(json.dumps({"mcp_agent_recipes": [OLD_CLAUDE, CUSTOM]}))
        cfg = config_mod.load_config()
        assert cfg.mcp_agent_recipes[0]["env_token"] is True
        assert cfg.mcp_agent_recipes[1] == CUSTOM
        assert json.loads(staged.read_text())["mcp_agent_recipes"][0]["env_token"] is True

    def test_migrate_leaves_edited_entry(self, staged):
        edited = dict(OLD_CLAUDE, template=OLD_CLAUDE["template"] + " --scope user")
        staged.write_text(json.dumps({"mcp_agent_recipes": [edited]}))
        assert "env_token" not in config_mod.load_config().mcp_agent_recipes[0]

    def test_current_list_is_not_rewritten(self, staged, monkeypatch):
        staged.write_text(json.dumps({"mcp_agent_recipes": list(DEFAULT_AGENT_RECIPES)}))
        saves = []
        monkeypatch.setattr(config_mod, "save_config", lambda c: saves.append(c))
        config_mod.load_config()
        assert saves == []
```

- [ ] **Step 2: Run to verify they fail**

Run: `env PYTHONPATH= .venv/bin/pytest tests/unit/test_agent_recipes.py tests/unit/test_agent_recipes_config.py -q`
Expected: the new tests fail with ImportError on `uses_env_token` /
`TOKEN_ENV_REF` / `launch_line`. Make the imports module-level, so the
whole new file errors first. Existing tests are unaffected once the
imports exist.

- [ ] **Step 3: Implement in `freecad_ai/agent_recipes.py` and hook in `config.py`**

- Add `"env_token": True` to the Claude Code default, and a comment that
  `${VAR}` expansion in a header stored by `claude mcp add -H` was
  verified 2026-12-08 on Claude Code 2.1.337 (user and local scope).
- Add `_OPTIONAL = {"env_token": bool}`. `_problem()` rejects a present
  but wrong-typed optional field, with the field name in the message.
- `launch_line`: use `secret_source_kind` and slicing as `resolve_secret`
  does (import from `.utils.secret_source`, which is stdlib-only; keep
  the "no `freecad_ai.mcp` import" rule). Strip the source and the spec.
  Take `<prog>` from `recipe["template"].split()[0]`. For `file:`, expand
  with `os.path.expandvars(os.path.expanduser(path))` before `shlex.quote`.
- `migrate_recipes(cfg)`: if `cfg.mcp_agent_recipes` is a list, replace
  each entry equal to the env_token-less Claude default with a deepcopy of
  the current default. Return whether anything changed.
- In `config.load_config`: `changed = seed_recipes(cfg)`, then
  `changed = migrate_recipes(cfg) or changed`. Save under the same
  `os.path.exists(CONFIG_FILE)` / OSError guard as today.

- [ ] **Step 4: Run to verify they pass**

Run: `env PYTHONPATH= .venv/bin/pytest tests/unit/test_agent_recipes.py tests/unit/test_agent_recipes_config.py -q`
Expected: all pass. `test_defaults_are_valid` and the reset tests still
pass, because the defaults now carry `env_token`.

- [ ] **Step 5: Commit**

```bash
git add freecad_ai/agent_recipes.py freecad_ai/config.py tests/unit/test_agent_recipes.py tests/unit/test_agent_recipes_config.py
git commit -m "feat(mcp): env_token recipes, launch line and migration (#146)"
```

### Task 2: Connect box: env-form command, Launch row, notes, German

**Files:**
- Modify: `freecad_ai/ui/settings_pages/mcp_page.py` (`_build_agent_group`, `_agent_texts`, `_refresh_agent_box`)
- Modify: `translations/freecad_ai_de.ts`, then regenerate `translations/freecad_ai_de.qm`
- Test: `tests/unit/test_mcp_page.py`

**Interfaces:**
- Consumes: `TOKEN_ENV_VAR`, `TOKEN_ENV_REF`, `uses_env_token`, `launch_line` from Task 1.
- Produces: widgets `self.agent_launch_edit` (read-only QLineEdit) and
  `self.agent_launch_row` and `self.agent_launch_label`, both hidden
  together. Copy key `"launch"`.

- [ ] **Step 1: Write the failing tests** (in `tests/unit/test_mcp_page.py`, near the cmd: tests)

```python
def _pick(page, name):
    page.agent_combo.setCurrentIndex(page.agent_combo.findText(name))

@posix
def test_cmd_source_claude_command_uses_env_ref(page, qapp, run_counter):
    page.load(_agent_cfg()); _pick(page, "Claude Code")
    page.mcp_server_auth_token_edit.setText("cmd:printf s3cret")
    assert page.agent_command_edit.text().endswith(
        "-H 'Authorization: Bearer ${FREECAD_MCP_TOKEN}'")
    page._copy_agent_text("command")
    assert "s3cret" not in qapp.clipboard().text()
    assert run_counter == []

@posix
def test_launch_row_shows_and_copies(page, qapp, run_counter):
    page.load(_agent_cfg()); _pick(page, "Claude Code")
    page.mcp_server_auth_token_edit.setText("cmd:printf s3cret")
    assert not page.agent_launch_row.isHidden()
    assert page.agent_launch_edit.text() == 'FREECAD_MCP_TOKEN="$(printf s3cret)" claude'
    page._copy_agent_text("launch")
    assert qapp.clipboard().text() == page.agent_launch_edit.text()
    assert run_counter == []
    assert "commands the agent runs" in page.agent_note_label.text().lower()

def test_literal_token_hides_launch_row(page):
    page.load(_agent_cfg()); _pick(page, "Claude Code")
    assert page.agent_launch_row.isHidden() and page.agent_launch_label.isHidden()
    assert page.agent_command_edit.text().endswith("-H 'Authorization: Bearer tok'")

@posix
def test_switching_agent_toggles_launch_row(page):
    page.load(_agent_cfg())
    page.mcp_server_auth_token_edit.setText("cmd:printf s3cret")
    _pick(page, "Gemini CLI")
    assert page.agent_launch_row.isHidden()
    assert "plain text" in page.agent_note_label.text()
    _pick(page, "Claude Code")
    assert not page.agent_launch_row.isHidden()

def test_windows_has_no_launch_line(page, monkeypatch):
    from freecad_ai.ui.settings_pages import mcp_page
    monkeypatch.setattr(mcp_page, "_is_windows", lambda: True)
    page.load(_agent_cfg()); _pick(page, "Claude Code")
    page.mcp_server_auth_token_edit.setText("cmd:x")
    assert page.agent_launch_row.isHidden()
    assert "FREECAD_MCP_TOKEN" in page.agent_note_label.text()
```

Change the existing `test_copy_resolves_the_token` to use
`_agent_cfg([UNTESTED])` (an agent without `env_token`), so it keeps
proving the literal-copy path.

- [ ] **Step 2: Run to verify they fail**

Run: `env PYTHONPATH= .venv/bin/pytest tests/unit/test_mcp_page.py -q`
Expected: the five new tests fail (no `agent_launch_row`, or the command
still has the placeholder). Everything else passes.

- [ ] **Step 3: Implement in `mcp_page.py`**

- `_build_agent_group`: a "Launch:" row via `self._copy_row(self.agent_launch_edit, "launch")`,
  placed right after the Command row. Keep the label as
  `self.agent_launch_label` and the row widget as `self.agent_launch_row`.
  Hide or show both, since QFormLayout has no PySide2-safe `setRowVisible`.
- `_agent_texts(token)`: when the source is `cmd:`/`file:` and the
  selected recipe `uses_env_token`, render the command with
  `TOKEN_ENV_REF`. Add a module-level `_is_windows() -> bool` (`os.name == "nt"`).
  Add `texts["launch"]`: `launch_line(recipe, field)` when not
  `_is_windows()`, else `""` (also `""` when not env form).
  `_copy_agent_text` needs no change: the placeholder is not in those texts.
- `_refresh_agent_box`: show the Launch row iff `texts["launch"]`. Append
  to the existing docs/untested note, each a `translate("SettingsDialog", …)`:
  - env form, POSIX: "This agent reads the token from the FREECAD_MCP_TOKEN
    environment variable. Start it with the launch line, e.g. as a shell
    alias or a .desktop Exec= line. Commands the agent runs can read the
    variable too."
  - env form, Windows: "This agent reads the token from the
    FREECAD_MCP_TOKEN environment variable; set it before starting the
    agent. Not tested on Windows."
  - `cmd:`/`file:` source, recipe without env_token: "This agent's config
    will contain the token in plain text."
- `translations/freecad_ai_de.ts`: add the four new strings ("Launch:"
  and the three notes) in the `SettingsDialog` context, with German
  translations. Then run `cd translations && python3 compile_ts.py freecad_ai_de.ts`.

- [ ] **Step 4: Run to verify they pass, then the full unit suite**

Run: `env PYTHONPATH= .venv/bin/pytest tests/unit/test_mcp_page.py -q`, then
`env PYTHONPATH= .venv/bin/pytest -q tests/unit --ignore=tests/unit/test_document_attach.py`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add freecad_ai/ui/settings_pages/mcp_page.py tests/unit/test_mcp_page.py translations/freecad_ai_de.ts translations/freecad_ai_de.qm
git commit -m "feat(mcp): connect box shows env-var command and launch line (#146)"
```

### Task 3: CHANGELOG, wiki, spec note

**Files:**
- Modify: `CHANGELOG.md` (Unreleased → Added)
- Modify: `../freecad-ai-wiki/MCP-Integration.md` (section "2. Copy the connection from Settings"; separate repo, separate commit)
- Modify: `docs/superpowers/specs/2026-12-08-mcp-agent-token-env-design.md` (step 7 result)

- [ ] **Step 1: CHANGELOG.** Entry: with a `cmd:`/`file:` token, the Claude
  Code command stores `Bearer ${FREECAD_MCP_TOKEN}` instead of the token,
  and a launch line sets the variable from the keyring or file. Gemini
  CLI and Qwen Code still get the literal token, with a note. Codex: add
  `bearer_token_env_var = "FREECAD_MCP_TOKEN"` to its `config.toml`. An
  unedited Claude Code entry is updated automatically; edited ones via
  "Reset to defaults". Commands the agent runs can read the variable.
  Close with `(#146)`.
- [ ] **Step 2: Wiki.**
  - Replace the paragraph starting "A `cmd:`/`file:` token shows as" with
    the new behaviour: the Claude command, the Launch row, the
    plain-text note for the others, and the security note.
  - Fix the Codex TOML example's port from `3000` to `30000` (the default).
  - Commit in the wiki repo: `docs(mcp): env-var token for agents (#146)`.
  - Don't push the wiki until the PR merges.
- [ ] **Step 3: Spec.** Append under step 7: "Verified 2026-12-08:
  `claude mcp add -H 'Authorization: Bearer ${FREECAD_MCP_TOKEN}'`
  stores the reference unexpanded in `~/.claude.json` and sends the
  variable's value on connect. With the variable unset it sends the
  literal text and warns 'Missing environment variables'."
- [ ] **Step 4: Run the full unit suite**

Run: `env PYTHONPATH= .venv/bin/pytest -q tests/unit --ignore=tests/unit/test_document_attach.py`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add CHANGELOG.md docs/superpowers/specs/2026-12-08-mcp-agent-token-env-design.md
git commit -m "docs: CHANGELOG and spec note for #146"
```
