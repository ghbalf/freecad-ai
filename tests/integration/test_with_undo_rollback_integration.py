"""#174 on real FreeCAD: a step that leaves an object Invalid is undone.

The fake-document unit tests prove the logic; these prove the premise, that
FreeCAD really leaves these failures as an Invalid State plus a status
string, and that the abort really removes the half-built feature.
"""

import pytest

pytestmark = pytest.mark.integration


def test_pad_without_profile_is_rolled_back(run_freecad_script):
    result = run_freecad_script("""
from freecad_ai.tools.freecad_tools import _with_undo
from freecad_ai.tools.registry import ToolResult

body = doc.addObject("PartDesign::Body", "Body")
doc.recompute()

def do(d):
    pad = d.addObject("PartDesign::Pad", "Pad")
    body.addObject(pad)
    return ToolResult(success=True, output="ok")

r = _with_undo("Pad", do)
results["data"] = {"success": r.success, "error": r.error,
                   "pad_exists": doc.getObject("Pad") is not None}
""")
    assert result["ok"], result["error"]
    d = result["data"]
    assert not d["success"]
    assert "No object linked" in d["error"]
    assert d["pad_exists"] is False


def test_sketch_attached_to_own_body_is_rolled_back(run_freecad_script):
    # The #168 cycle: a sketch whose support is the Body that contains it.
    result = run_freecad_script("""
from freecad_ai.tools.freecad_tools import _with_undo
from freecad_ai.tools.registry import ToolResult

body = doc.addObject("PartDesign::Body", "Body")
box = doc.addObject("PartDesign::AdditiveBox", "Box")
body.addObject(box)
doc.recompute()

def do(d):
    sk = d.addObject("Sketcher::SketchObject", "Sketch")
    body.addObject(sk)
    sk.AttachmentSupport = [(body, "")]
    sk.MapMode = "FlatFace"
    return ToolResult(success=True, output="ok")

r = _with_undo("Sketch", do)
results["data"] = {"success": r.success, "error": r.error,
                   "sketch_exists": doc.getObject("Sketch") is not None,
                   "box_ok": "Invalid" not in doc.getObject("Box").State}
""")
    assert result["ok"], result["error"]
    d = result["data"]
    assert not d["success"]
    assert "No planar face" in d["error"]
    assert d["sketch_exists"] is False
    assert d["box_ok"]


def test_healthy_box_still_commits(run_freecad_script):
    result = run_freecad_script("""
from freecad_ai.tools.freecad_tools import _handle_create_primitive

r = _handle_create_primitive(shape_type="box", label="B", length=10, width=10, height=10)
results["data"] = {"success": r.success,
                   "exists": bool(doc.getObjectsByLabel("B"))}
""")
    assert result["ok"], result["error"]
    d = result["data"]
    assert d["success"]
    assert d["exists"]
