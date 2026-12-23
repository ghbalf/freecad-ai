"""Code in the chat must name a monospaced font that exists on each platform."""

import re

from freecad_ai.ui.message_view import (
    render_code_block, render_execution_result, render_message)


def _families(html):
    return re.findall(r"font-family: ([^;]+);", html)


def test_code_names_a_font_for_linux_macos_and_windows():
    html = (render_code_block("a = 1")
            + render_message("assistant", "Use `a` here")
            + render_execution_result(False, "out", "err"))
    families = _families(html)
    assert len(families) >= 4
    for family in families:
        assert [f.strip() for f in family.split(",")] == [
            "monospace", "Menlo", "Consolas"]
