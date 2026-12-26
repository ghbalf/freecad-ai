"""_with_undo() rolls back a step that leaves the document broken (#174).

FreeCAD logs most recompute failures instead of raising them, so a tool used
to report success and keep a feature in the ``Invalid`` state (#168's cycle).
A step whose NEW object is Invalid is undone and says why. An existing object
the step breaks is kept with a warning: edits that break a dependent worked
before and keep working. Objects that were already broken or pending a
recompute, and everything depending on them, are never blamed on the step.
"""

import importlib

import pytest

from freecad_ai.tools import freecad_tools as ft
from freecad_ai.tools.registry import ToolResult

OK = ["Up-to-date"]
BROKEN = ["Touched", "Invalid"]


class FakeObj:
    def __init__(self, name, state=None, status="Valid", label=None,
                 type_id="Part::Feature", solve=0, users=()):
        self.Name = name
        self.Label = label or name
        self.State = list(state or OK)
        self._status = status
        self.TypeId = type_id
        self._solve = solve
        self.InListRecursive = list(users)

    def solve(self):
        return self._solve

    def getStatusString(self):
        if isinstance(self._status, Exception):
            raise self._status
        return self._status


class FakeDoc:
    def __init__(self, objects=(), on_recompute=None, undo_mode=1):
        self.Objects = list(objects)
        self.calls = []
        self._on_recompute = on_recompute
        self.UndoMode = undo_mode
        self.undo_mode_at_abort = None

    def openTransaction(self, label):
        self.calls.append("open")

    def commitTransaction(self):
        self.calls.append("commit")

    def abortTransaction(self):
        self.calls.append("abort")
        self.undo_mode_at_abort = self.UndoMode

    def recompute(self):
        self.calls.append("recompute")
        if self._on_recompute and "abort" not in self.calls:
            self._on_recompute(self)


@pytest.fixture
def use_doc(monkeypatch):
    def _use(doc):
        # The module sys.modules serves, which _with_undo imports from. An
        # earlier test's patch.dict(sys.modules) can drop it, leaving the
        # package attribute pointing at a stale copy.
        active_document = importlib.import_module("freecad_ai.core.active_document")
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


def test_existing_object_broken_by_step_is_kept_with_warning(use_doc):
    """An edit that breaks a dependent (a Fillet losing its edge) worked
    before #174 and must keep working; the model is told what broke."""
    fillet = FakeObj("Fillet")
    doc = use_doc(FakeDoc([fillet], on_recompute=_breaks("Fillet", "Edge not found")))
    r = ft._with_undo("Set Length", lambda d: ToolResult(success=True, output="set"))
    assert r.success
    assert doc.calls[-1] == "commit"
    assert r.output.startswith("set")
    assert "Fillet is invalid: Edge not found" in r.output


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


def test_dependent_of_a_pending_edit_is_not_blamed(use_doc):
    """Review #1: the user edited the Sketch without recomputing. FreeCAD
    marks only the Sketch Touched; the Pad on it still looks Up-to-date."""
    pad = FakeObj("Pad")
    sketch = FakeObj("Sketch", state=["Touched"], users=[pad])
    doc = use_doc(FakeDoc([sketch, pad], on_recompute=_breaks("Pad", "Wire is not closed")))
    r = ft._with_undo("Box", _adds(FakeObj("Box")))
    assert r.success
    assert doc.calls[-1] == "commit"
    assert "Pad" not in r.output


def test_new_sketch_with_constraint_problem_is_kept(use_doc):
    """create_sketch reports redundant constraints itself, with the 0-based
    numbers edit_sketch takes; FreeCAD's own message counts from 1."""
    doc = use_doc(FakeDoc(on_recompute=_breaks("Sketch", "Sketch with redundant constraints")))
    sketch = FakeObj("Sketch", type_id="Sketcher::SketchObject", solve=-2)
    r = ft._with_undo("Create Sketch", _adds(sketch))
    assert r.success
    assert doc.calls[-1] == "commit"


def test_new_sketch_that_fails_to_attach_rolls_back(use_doc):
    """#168: the sketch solves fine; its attachment is what failed."""
    doc = use_doc(FakeDoc(on_recompute=_breaks("Sketch", "No planar face")))
    sketch = FakeObj("Sketch", type_id="Sketcher::SketchObject", solve=0)
    r = ft._with_undo("Create Sketch", _adds(sketch))
    assert not r.success
    assert "Sketch is invalid: No planar face" in r.error


def test_undo_is_switched_on_for_the_step_and_restored(use_doc):
    """Review #2: abortTransaction does nothing while UndoMode is 0, so
    "undone" would be a lie and the broken Pad would stay."""
    doc = use_doc(FakeDoc(on_recompute=_breaks("Pad", "No object linked"), undo_mode=0))
    r = ft._with_undo("Pad", _adds(FakeObj("Pad")))
    assert not r.success
    assert doc.undo_mode_at_abort == 1
    assert doc.UndoMode == 0


def test_undo_mode_restored_after_success(use_doc):
    doc = use_doc(FakeDoc(undo_mode=0))
    ft._with_undo("Box", _adds(FakeObj("Box")))
    assert doc.UndoMode == 0
