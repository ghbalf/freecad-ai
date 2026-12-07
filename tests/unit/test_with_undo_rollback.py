"""_with_undo() rolls back a step that leaves the document broken (#174).

FreeCAD logs most recompute failures instead of raising them, so a tool used
to report success and keep a feature in the ``Invalid`` state (#168's cycle).
The step that broke the document must say so and be undone. Objects that
were already broken, or were waiting for a recompute, are never blamed on it.
"""

import pytest

from freecad_ai.tools import freecad_tools as ft
from freecad_ai.tools.registry import ToolResult

OK = ["Up-to-date"]
BROKEN = ["Touched", "Invalid"]


class FakeObj:
    def __init__(self, name, state=None, status="Valid", label=None):
        self.Name = name
        self.Label = label or name
        self.State = list(state or OK)
        self._status = status

    def getStatusString(self):
        if isinstance(self._status, Exception):
            raise self._status
        return self._status


class FakeDoc:
    def __init__(self, objects=(), on_recompute=None):
        self.Objects = list(objects)
        self.calls = []
        self._on_recompute = on_recompute

    def openTransaction(self, label):
        self.calls.append("open")

    def commitTransaction(self):
        self.calls.append("commit")

    def abortTransaction(self):
        self.calls.append("abort")

    def recompute(self):
        self.calls.append("recompute")
        if self._on_recompute and "abort" not in self.calls:
            self._on_recompute(self)


@pytest.fixture
def use_doc(monkeypatch):
    def _use(doc):
        from freecad_ai.core import active_document
        monkeypatch.setattr(active_document, "get_synced_active_document", lambda: doc)
        return doc
    return _use


def _breaks(name, status):
    """on_recompute hook: the named object fails its recompute."""
    def hook(doc):
        for o in doc.Objects:
            if o.Name == name:
                o.State = list(BROKEN)
                o._status = status
    return hook


def _adds(*objs, result=None):
    def do(doc):
        doc.Objects.extend(objs)
        return result or ToolResult(success=True, output="ok")
    return do


def test_success_commits_and_returns_handler_result(use_doc):
    doc = use_doc(FakeDoc())
    result = ToolResult(success=True, output="made a box")
    r = ft._with_undo("Box", _adds(FakeObj("Box"), result=result))
    assert r is result
    assert doc.calls[-1] == "commit"
    assert "abort" not in doc.calls


def test_handler_failure_rolls_back(use_doc):
    doc = use_doc(FakeDoc())
    failed = ToolResult(success=False, output="", error="bad radius")
    r = ft._with_undo("Fillet", _adds(FakeObj("Fillet"), result=failed))
    assert r.error == "bad radius"
    assert "abort" in doc.calls
    assert "commit" not in doc.calls


def test_new_invalid_object_rolls_back_with_reason(use_doc):
    reason = "No planar face in AttachEngine3D::calculateAttachedPlacement()!"
    doc = use_doc(FakeDoc(on_recompute=_breaks("Sketch", reason)))
    r = ft._with_undo("Sketch", _adds(FakeObj("Sketch")))
    assert not r.success
    assert "abort" in doc.calls and "commit" not in doc.calls
    assert "Sketch is invalid: No planar face in AttachEngine3D" in r.error
    assert "undone" in r.error


def test_previously_healthy_object_now_invalid_rolls_back(use_doc):
    sketch = FakeObj("Sketch")
    doc = use_doc(FakeDoc([sketch], on_recompute=_breaks("Sketch", "Bad constraint")))
    r = ft._with_undo("Edit Sketch", lambda d: ToolResult(success=True, output="ok"))
    assert not r.success
    assert "Sketch is invalid: Bad constraint" in r.error
    assert "abort" in doc.calls


def test_preexisting_invalid_object_is_not_blamed(use_doc):
    old = FakeObj("Mesh", state=BROKEN, status="Shape is invalid")
    doc = use_doc(FakeDoc([old]))
    r = ft._with_undo("Box", _adds(FakeObj("Box")))
    assert r.success
    assert doc.calls[-1] == "commit"


def test_preexisting_touched_object_is_not_blamed(use_doc):
    pending = FakeObj("Pocket", state=["Touched"])
    doc = use_doc(FakeDoc([pending], on_recompute=_breaks("Pocket", "Resulting shape is empty")))
    r = ft._with_undo("Box", _adds(FakeObj("Box")))
    assert r.success
    assert doc.calls[-1] == "commit"


def test_reports_every_new_invalid_object(use_doc):
    def both(doc):
        _breaks("Sketch", "No planar face")(doc)
        _breaks("Pad", "No object linked")(doc)
    doc = use_doc(FakeDoc(on_recompute=both))
    r = ft._with_undo("Pad", _adds(FakeObj("Sketch"), FakeObj("Pad")))
    assert "Sketch is invalid: No planar face" in r.error
    assert "Pad is invalid: No object linked" in r.error


def test_status_string_failure_falls_back(use_doc):
    doc = use_doc(FakeDoc(on_recompute=_breaks("Pad", RuntimeError("no status"))))
    r = ft._with_undo("Pad", _adds(FakeObj("Pad")))
    assert not r.success
    assert "Pad is invalid: Invalid" in r.error


def test_handler_exception_path_unchanged(use_doc):
    doc = use_doc(FakeDoc())

    def boom(d):
        raise ValueError("x")
    r = ft._with_undo("Boom", boom)
    assert not r.success
    assert r.error == "x"
    assert "abort" in doc.calls


def test_deleted_object_is_fine(use_doc):
    doomed = FakeObj("Old")
    doc = use_doc(FakeDoc([doomed]))

    def delete(d):
        d.Objects.remove(doomed)
        return ToolResult(success=True, output="deleted")
    r = ft._with_undo("Delete", delete)
    assert r.success
    assert doc.calls[-1] == "commit"


def test_allow_invalid_commits_a_deliberately_breaking_step(use_doc):
    """delete_object(force=True) breaks its users on purpose (#174 review)."""
    box = FakeObj("Box")
    doc = use_doc(FakeDoc([box], on_recompute=_breaks("Box", "Params not found")))
    r = ft._with_undo("Delete Object",
                      lambda d: ToolResult(success=True, output="deleted"),
                      allow_invalid=True)
    assert r.success
    assert doc.calls[-1] == "commit"
