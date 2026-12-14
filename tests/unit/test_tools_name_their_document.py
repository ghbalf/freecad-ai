"""Viewport tools say which document they acted on, and execute_code says
when the active document changed (#183).

An agent reported that set_view "switched the active document". The tools
act on the document whose tab is visible; when something else changed it
(code that opens a document, a click in the window), nothing said so.
"""

import sys
from unittest.mock import patch

import pytest

from tests.unit.test_no_document import _Doc, _FakeApp, _FakeGui, _GDoc


class _LookupDoc(_Doc):
    def getObject(self, name):
        return next((o for o in self.Objects if o.Name == name), None)


class _View:
    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        if name.startswith("view") or name == "setCameraType":
            return lambda *a: self.calls.append(name)
        raise AttributeError(name)


class _Obj:
    def __init__(self, name):
        self.Name = self.Label = name


class _ViewGui(_FakeGui):
    """The visible tab can differ from App.ActiveDocument, as in FreeCAD."""

    def __init__(self, app):
        super().__init__(app)
        self.visible = None
        self.messages = []
        self.Selection = type("Sel", (), {
            "clearSelection": staticmethod(lambda: None),
            "addSelection": staticmethod(lambda obj: None)})()

    def getDocument(self, name):
        g = self._gdocs.setdefault(name, _GDoc(self._app._docs[name]))
        if not hasattr(g, "ActiveView"):
            g.ActiveView = _View()
        return g

    @property
    def ActiveDocument(self):
        name = self.visible or (self._app.ActiveDocument and self._app.ActiveDocument.Name)
        return self.getDocument(name) if name else None

    def SendMsgToActiveView(self, msg):
        self.messages.append(msg)


def _new_document(self, name="Unnamed", label=None):
    doc = _LookupDoc(self._unique(name))
    if label:
        doc.Label = label
    self._docs[doc.Name] = doc
    self.ActiveDocument = doc
    return doc


@pytest.fixture
def gui():
    app = _FakeApp()
    app.newDocument = _new_document.__get__(app)
    g = _ViewGui(app)
    with patch.dict(sys.modules, {"FreeCAD": app, "FreeCADGui": g}):
        rech = app.newDocument("Rech", label="rechenschieber")
        rech.Objects.append(_Obj("Box"))
        yield app, g


def _ft():
    from freecad_ai.tools import freecad_tools as ft
    return ft


def test_set_view_names_the_document(gui):
    r = _ft()._handle_set_view(orientation="front")
    assert r.success, r.error
    assert "'rechenschieber'" in r.output
    assert r.data["document"] == "Rech"


def test_capture_viewport_names_the_document(gui, tmp_path):
    with patch("freecad_ai.utils.viewport.capture_viewport_image", return_value=b"png"), \
         patch("freecad_ai.utils.viewport.image_to_base64_png", return_value="cG5n"):
        r = _ft()._handle_capture_viewport(filepath=str(tmp_path / "s.png"))
    assert r.success, r.error
    assert "'rechenschieber'" in r.output
    assert r.data["document"] == "Rech"


def test_zoom_object_follows_the_visible_document_and_names_it(gui):
    """zoom_object read App.ActiveDocument while every other tool follows the
    visible tab: with the two apart it looked in the wrong document."""
    app, g = gui
    app.newDocument("Other")          # App's active document moves away
    g.visible = "Rech"                # the user still sees rechenschieber
    r = _ft()._handle_zoom_object(object_name="Box")
    assert r.success, r.error
    assert "'rechenschieber'" in r.output
    assert r.data["document"] == "Rech"


def _run_code(code):
    with patch("freecad_ai.core.dangerous_mode.get_dangerous_mode") as dm:
        dm.return_value.active = True  # no sandbox subprocess in a unit test
        return _ft()._handle_execute_code(code)


def test_execute_code_keeps_the_document_it_ran_in(gui):
    """Code that opens or creates another document (a DXF import does) must
    not move the next tools there: execute_code makes its document active again."""
    app, _ = gui
    r = _run_code("App.newDocument('Tmp')")
    assert r.success, r.error
    assert "Tmp" in app.listDocuments()
    assert app.ActiveDocument.Name == "Rech"
    assert "Active document changed" not in r.output


def test_failed_code_keeps_the_document_it_ran_in(gui):
    """Regression (#183): on an error the new document stayed active, and the
    next tools silently worked in it."""
    app, _ = gui
    r = _run_code("App.newDocument('Tmp')\nraise ValueError('boom')")
    assert not r.success
    assert app.ActiveDocument.Name == "Rech"


def test_execute_code_says_nothing_when_the_document_stays(gui):
    r = _run_code("x = 1")
    assert r.success, r.error
    assert "Active document changed" not in r.output


def test_execute_code_reports_a_change_it_cannot_undo(gui):
    """Code that closes its own document: the tools move on, and say so."""
    app, _ = gui
    app.newDocument("Other")
    app.setActiveDocument("Rech")
    r = _run_code("App.closeDocument('Rech')")
    assert "Active document changed: 'rechenschieber' → 'Other'" in (r.output + r.error)
