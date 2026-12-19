"""McpPage: the MCP client list and the built-in server settings (#101)."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

try:
    from PySide6 import QtWidgets
except ImportError:
    try:
        from PySide2 import QtWidgets
    except ImportError:
        pytest.skip("PySide6/PySide2 not available", allow_module_level=True)

from freecad_ai.config import AppConfig  # noqa: E402
from freecad_ai.ui.settings_pages.mcp_page import McpPage  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    app = QtWidgets.QApplication.instance()
    if app is None:
        app = QtWidgets.QApplication([])
    return app


@pytest.fixture
def page(qapp):
    p = McpPage()
    yield p
    p.deleteLater()


def _cfg():
    c = AppConfig()
    c.mcp_servers = [{"name": "a", "command": "x", "args": []}]
    c.mcp_server_host = "127.0.0.1"
    c.mcp_server_port = 30000
    c.mcp_server_allowed_hosts = ["localhost"]
    c.mcp_server_auth_token = "tok"
    return c


def test_three_group_boxes(page):
    titles = [g.title() for g in page.findChildren(QtWidgets.QGroupBox)]
    assert titles == ["MCP Servers", "Built-in MCP Server",
                      "Connect an external agent"]


def test_untouched_load_writes_nothing(page):
    page.load(_cfg())
    target = _cfg()
    target.mcp_server_port = 4242     # a newer value from elsewhere
    page.apply_to(target)
    assert target.mcp_server_port == 4242
    assert page.is_dirty() is False


def test_retyping_the_same_host_is_not_a_change(page):
    page.load(_cfg())
    page.mcp_server_host_edit.setText("  127.0.0.1 ")
    page.mcp_server_allowed_hosts_edit.setText("localhost ,")
    assert page.is_dirty() is False


def test_a_port_edit_writes_only_the_port(page):
    page.load(_cfg())
    page.mcp_server_port_edit.setText("31000")
    target = _cfg()
    target.mcp_server_auth_token = "other"
    page.apply_to(target)
    assert target.mcp_server_port == 31000
    assert target.mcp_server_auth_token == "other"


def test_removing_a_server_is_a_change(page):
    page.load(_cfg())
    page.mcp_list.setCurrentRow(0)
    page._remove_mcp_server()
    target = _cfg()
    page.apply_to(target)
    assert target.mcp_servers == []


def test_an_empty_allowed_hosts_field_saves_an_empty_list(page):
    """Empty must stay empty (the transport default), not the loopback list."""
    page.load(_cfg())
    page.mcp_server_allowed_hosts_edit.setText("")
    target = _cfg()
    page.apply_to(target)
    assert target.mcp_server_allowed_hosts == []


# --- Connect an external agent (#139) ---------------------------------------

from freecad_ai.agent_recipes import DEFAULT_AGENT_RECIPES  # noqa: E402

UNTESTED = {"name": "Other", "template": "other add {url}{header_args}",
            "header_arg": " -H {header}", "docs_url": "https://example.org",
            "tested": False}


def _agent_cfg(recipes=None):
    c = _cfg()
    c.mcp_agent_recipes = (list(DEFAULT_AGENT_RECIPES) if recipes is None
                           else recipes)
    return c


def test_autostart_round_trips(page):
    cfg = _agent_cfg()
    cfg.mcp_server_autostart = True
    page.load(cfg)
    assert page.mcp_server_autostart_check.isChecked()
    page.mcp_server_autostart_check.setChecked(False)
    target = _agent_cfg()
    target.mcp_server_autostart = True
    page.apply_to(target)
    assert target.mcp_server_autostart is False


def test_url_follows_port_field(page):
    page.load(_agent_cfg())
    assert page.agent_url_edit.text() == "http://127.0.0.1:30000/mcp"
    page.mcp_server_port_edit.setText("31000")
    assert page.agent_url_edit.text() == "http://127.0.0.1:31000/mcp"


def test_wildcard_url_follows_allowed_hosts_field(page):
    # A 0.0.0.0 bind is for agents elsewhere: show a name they can dial (#190).
    page.load(_agent_cfg())
    page.mcp_server_host_edit.setText("0.0.0.0")
    assert page.agent_url_edit.text() == "http://127.0.0.1:30000/mcp"
    page.mcp_server_allowed_hosts_edit.setText("localhost, 192.168.1.50")
    assert page.agent_url_edit.text() == "http://192.168.1.50:30000/mcp"


def test_command_shows_token(page):
    page.load(_agent_cfg())
    page.agent_combo.setCurrentIndex(page.agent_combo.findText("Claude Code"))
    assert page.agent_command_edit.text().endswith(
        "-H 'Authorization: Bearer tok'")
    assert page.agent_header_edit.text() == "Authorization: Bearer tok"
    page.mcp_server_auth_token_edit.setText("")
    assert "-H" not in page.agent_command_edit.text()
    assert "Authorization" not in page.agent_json_edit.toPlainText()


def test_untested_note(page):
    page.load(_agent_cfg([UNTESTED]))
    assert "not tested by the maintainer" in page.agent_note_label.text()
    assert "https://example.org" in page.agent_note_label.text()


def test_page_survives_bad_recipes(page):
    raw = [42, {"name": "x"}]
    page.load(_agent_cfg(raw))
    assert page.agent_combo.count() == 0
    assert page._values()["mcp_agent_recipes"] == raw


def test_reset_backup_failure_keeps_list(page, monkeypatch):
    from freecad_ai.ui.settings_pages import mcp_page
    page.load(_agent_cfg([UNTESTED]))

    def _fail(*a, **k):
        raise OSError("read-only")

    monkeypatch.setattr(mcp_page, "reset_recipes", _fail)
    monkeypatch.setattr(mcp_page.QMessageBox, "question",
                        lambda *a, **k: mcp_page.QMessageBox.Yes)
    warned = []
    monkeypatch.setattr(mcp_page.QMessageBox, "warning",
                        lambda *a, **k: warned.append(a))
    page._reset_agent_recipes()
    assert page._values()["mcp_agent_recipes"] == [UNTESTED]
    assert warned


def test_reset_replaces_list_and_marks_dirty(page, monkeypatch, tmp_path):
    from freecad_ai.ui.settings_pages import mcp_page
    page.load(_agent_cfg([UNTESTED]))
    monkeypatch.setattr(mcp_page, "_config_dir", lambda: str(tmp_path))
    monkeypatch.setattr(mcp_page.QMessageBox, "question",
                        lambda *a, **k: mcp_page.QMessageBox.Yes)
    monkeypatch.setattr(mcp_page.QMessageBox, "information",
                        lambda *a, **k: None)
    page._reset_agent_recipes()
    assert page._values()["mcp_agent_recipes"] == list(DEFAULT_AGENT_RECIPES)
    assert page.is_dirty()
    assert len(list(tmp_path.iterdir())) == 1
    assert page.agent_combo.count() == len(DEFAULT_AGENT_RECIPES)


def test_command_shows_its_start(page):
    """A long command must show 'claude mcp add …', not its tail."""
    page.load(_agent_cfg())
    page.mcp_server_auth_token_edit.setText("x" * 80)
    assert page.agent_command_edit.cursorPosition() == 0


def test_hint_says_edit_config_while_freecad_is_closed(page):
    """The config is cached in memory and written back on any save, so an
    edit made with FreeCAD open is silently lost (final review #2)."""
    texts = " ".join(l.text() for l in page.findChildren(QtWidgets.QLabel))
    assert "while FreeCAD is closed" in texts


# --- token from a file or command (#141) ------------------------------------

posix = pytest.mark.skipif(os.name != "posix", reason="POSIX shell")


def _agent_widget_texts(page):
    return [page.agent_url_edit.text(), page.agent_header_edit.text(),
            page.agent_json_edit.toPlainText(), page.agent_command_edit.text()]


@pytest.fixture
def run_counter(monkeypatch):
    """Counts commands a cmd: source runs, still running them."""
    import subprocess
    calls, real = [], subprocess.run

    def counting(*a, **k):
        calls.append(a)
        return real(*a, **k)
    monkeypatch.setattr(subprocess, "run", counting)
    return calls


@posix
def test_cmd_token_shows_placeholder(page):
    page.load(_cfg())
    page.mcp_server_auth_token_edit.setText("cmd:printf tok")
    assert page.agent_header_edit.text() == \
        "Authorization: Bearer <token from cmd:>"
    assert not any("tok" in t.replace("<token from cmd:>", "")
                   .replace("token", "") for t in _agent_widget_texts(page))


def test_typing_a_cmd_token_runs_nothing(page, run_counter):
    page.load(_cfg())
    for prefix in ("c", "cmd:", "cmd:secret-tool lookup x y"):
        page.mcp_server_auth_token_edit.setText(prefix)
    assert run_counter == []


@posix
def test_copy_resolves_the_token(page, qapp):
    # An agent without env_token (#146) still gets the literal token.
    page.load(_agent_cfg([UNTESTED]))
    page.mcp_server_auth_token_edit.setText("cmd:printf s3cret")
    page._copy_agent_text("command")
    copied = qapp.clipboard().text()
    assert "s3cret" in copied and "<token from" not in copied


def test_copy_failure_warns_and_copies_nothing(page, qapp, monkeypatch, tmp_path):
    from freecad_ai.ui.settings_pages import mcp_page
    warned = []
    monkeypatch.setattr(mcp_page.QMessageBox, "warning",
                        lambda *a, **k: warned.append(a))
    qapp.clipboard().setText("before")
    page.load(_cfg())
    page.mcp_server_auth_token_edit.setText(f"file:{tmp_path / 'missing'}")
    page._copy_agent_text("header")
    assert len(warned) == 1
    assert qapp.clipboard().text() == "before"


def test_literal_token_copy_unchanged(page, qapp):
    page.load(_cfg())
    page._copy_agent_text("header")
    assert qapp.clipboard().text() == "Authorization: Bearer tok"
    page._copy_agent_text("url")
    assert qapp.clipboard().text() == "http://127.0.0.1:30000/mcp"


def _pick(page, name):
    page.agent_combo.setCurrentIndex(page.agent_combo.findText(name))


@posix
def test_cmd_source_claude_command_uses_env_ref(page, qapp, run_counter):
    page.load(_agent_cfg())
    _pick(page, "Claude Code")
    page.mcp_server_auth_token_edit.setText("cmd:printf s3cret")
    assert page.agent_command_edit.text().endswith(
        "-H 'Authorization: Bearer ${FREECAD_MCP_TOKEN}'")
    page._copy_agent_text("command")
    assert "s3cret" not in qapp.clipboard().text()
    assert run_counter == []


@posix
def test_launch_row_shows_and_copies(page, qapp, run_counter):
    page.load(_agent_cfg())
    _pick(page, "Claude Code")
    page.mcp_server_auth_token_edit.setText("cmd:printf s3cret")
    assert not page.agent_launch_row.isHidden()
    assert not page.agent_launch_label.isHidden()
    assert page.agent_launch_edit.text() == \
        'FREECAD_MCP_TOKEN="$(printf s3cret)" claude'
    page._copy_agent_text("launch")
    assert qapp.clipboard().text() == page.agent_launch_edit.text()
    assert run_counter == []
    assert "commands the agent runs" in page.agent_note_label.text().lower()


@posix
def test_launch_note_gives_only_advice_that_works(page):
    """Review: a .desktop Exec= line runs no shell, so the launch line
    fails there; and the launch line is tested on Linux only."""
    page.load(_agent_cfg())
    _pick(page, "Claude Code")
    page.mcp_server_auth_token_edit.setText("cmd:printf s3cret")
    note = page.agent_note_label.text()
    assert ".desktop" not in note and "Exec=" not in note
    assert "Linux only" in note


def test_literal_token_hides_launch_row(page):
    page.load(_agent_cfg())
    _pick(page, "Claude Code")
    assert page.agent_launch_row.isHidden()
    assert page.agent_launch_label.isHidden()
    assert page.agent_command_edit.text().endswith(
        "-H 'Authorization: Bearer tok'")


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
    page.load(_agent_cfg())
    _pick(page, "Claude Code")
    page.mcp_server_auth_token_edit.setText("cmd:x")
    assert page.agent_launch_row.isHidden()
    assert "FREECAD_MCP_TOKEN" in page.agent_note_label.text()


def test_generate_asks_before_replacing_a_source(page, monkeypatch):
    from freecad_ai.ui.settings_pages import mcp_page
    page.load(_cfg())
    page.mcp_server_auth_token_edit.setText("cmd:x")
    monkeypatch.setattr(mcp_page.QMessageBox, "question",
                        lambda *a, **k: mcp_page.QMessageBox.No)
    page._generate_mcp_auth_token()
    assert page.mcp_server_auth_token_edit.text() == "cmd:x"
    monkeypatch.setattr(mcp_page.QMessageBox, "question",
                        lambda *a, **k: mcp_page.QMessageBox.Yes)
    page._generate_mcp_auth_token()
    token = page.mcp_server_auth_token_edit.text()
    assert token and ":" not in token


def test_generate_on_literal_does_not_ask(page, monkeypatch):
    from freecad_ai.ui.settings_pages import mcp_page
    asked = []
    monkeypatch.setattr(mcp_page.QMessageBox, "question",
                        lambda *a, **k: asked.append(a))
    page.load(_cfg())
    page._generate_mcp_auth_token()
    assert asked == [] and page.mcp_server_auth_token_edit.text() != "tok"


def test_broken_ip_in_allowed_hosts_shows_a_warning(page):
    # A dot typed for a comma made one bogus entry out of two IPs (#189).
    page.load(_agent_cfg())
    page.show()
    assert not page.mcp_server_allowed_hosts_warning.isVisible()
    page.mcp_server_allowed_hosts_edit.setText("192.168.68.75.192.168.68.52")
    assert page.mcp_server_allowed_hosts_warning.isVisible()
    assert "192.168.68.75.192.168.68.52" in \
        page.mcp_server_allowed_hosts_warning.text()
    page.mcp_server_allowed_hosts_edit.setText("192.168.68.75, 192.168.68.52")
    assert not page.mcp_server_allowed_hosts_warning.isVisible()
    page.hide()


@pytest.mark.parametrize("entry,bad", [
    ("192.168.1.50", False), ("freecad-pc.local", False), ("fd00::5", False),
    ("localhost", False), ("192.168.1", True), ("192.168.1.256", True),
    ("1.2.3.4.5", True), ("*", True),
])
def test_bad_host_entries(entry, bad):
    from freecad_ai.ui.settings_pages.mcp_page import bad_host_entries
    assert bad_host_entries([entry]) == ([entry] if bad else [])
