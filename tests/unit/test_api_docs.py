"""Offline FreeCAD API search: indexing, ranking, and the tool handler."""

import logging

import pytest

from freecad_ai.utils import api_docs


@pytest.fixture
def api_tree(tmp_path):
    bim = tmp_path / "BIM"
    bim.mkdir()
    (bim / "ArchWindow.py").write_text(
        'def makeWindowPreset(windowtype="Fixed", width=1000, height=1000,'
        " h1=None):\n"
        '    """Create a window preset. Host it with Hosts=[wall]."""\n'
        "    return None\n"
        "\n"
        "class Window:\n"
        '    """A window object."""\n'
        "\n"
        "    def isHostedBy(self, wall):\n"
        '        """Whether this window is hosted by wall."""\n'
        "        return False\n",
        encoding="utf-8",
    )
    (bim / "bad.py").write_text("def broken(:\n", encoding="utf-8")
    return {"BIM": str(bim)}


def test_build_index_extracts_signatures_and_docstrings(api_tree):
    entries = api_docs.build_index(api_tree)
    by_name = {entry.name: entry for entry in entries}
    preset = by_name["makeWindowPreset"]
    assert preset.signature.startswith("(windowtype='Fixed', width=1000")
    assert "Host it" in preset.doc
    assert preset.module == "BIM"
    assert by_name["Window.isHostedBy"].signature == "(self, wall)"


def test_unparseable_source_is_skipped_with_a_warning(api_tree, caplog):
    with caplog.at_level(logging.WARNING):
        entries = api_docs.build_index(api_tree)
    assert all("bad.py" not in entry.path for entry in entries)
    assert any("unparseable" in record.message for record in caplog.records)


def test_search_ranks_the_exact_name_first(api_tree):
    entries = api_docs.build_index(api_tree)
    hits = api_docs.search(entries, "makeWindowPreset")
    assert hits
    assert hits[0].name == "makeWindowPreset"


def test_search_splits_camel_case_and_scopes_by_module(api_tree):
    entries = api_docs.build_index(api_tree)
    assert api_docs.search(entries, "window preset")
    assert api_docs.search(entries, "makeWindowPreset", module="BIM")
    assert api_docs.search(entries, "makeWindowPreset", module="Part") == []


def test_format_entries_includes_location_and_doc(api_tree):
    entries = api_docs.build_index(api_tree)
    text = api_docs.format_entries(
        api_docs.search(entries, "makeWindowPreset"))
    assert "BIM.makeWindowPreset" in text
    assert "# ArchWindow.py:" in text
    assert "Host it" in text


def test_handler_reports_hits(api_tree, monkeypatch):
    monkeypatch.setattr(api_docs, "resolve_module_roots", lambda: api_tree)
    monkeypatch.setattr(api_docs, "_INDEX_CACHE", {})
    from freecad_ai.tools.api_docs_tools import _handle_search_freecad_api

    result = _handle_search_freecad_api("makeWindowPreset")
    assert result.success
    assert "makeWindowPreset" in result.output
    assert result.data["count"] >= 1


def test_handler_without_sources_fails_clearly(monkeypatch):
    monkeypatch.setattr(api_docs, "resolve_module_roots", lambda: {})
    from freecad_ai.tools.api_docs_tools import _handle_search_freecad_api

    result = _handle_search_freecad_api("makeWindowPreset")
    assert not result.success
    assert "inside FreeCAD" in result.error
