"""create_hole (PartDesign::Hole with countersink/counterbore) and import_dxf (#184)."""

import math

import pytest

pytestmark = pytest.mark.integration

# A 40 x 40 x 10 box in a Body, and a sketch on its top face with two circles.
_PLATE = """
from freecad_ai.tools.freecad_tools import (_handle_create_primitive, _handle_create_sketch,
                                            _handle_create_hole)
r = _handle_create_primitive(shape_type="box", length=40, width=40, height=10)
doc.recompute()
body = doc.getObject(r.data["body_name"])
vol0 = body.Shape.Volume
s = _handle_create_sketch(support=r.data["name"], face="{face}", geometries=[
    {{"type": "circle", "cx": 10, "cy": 10, "radius": 2}},
    {{"type": "circle", "cx": 30, "cy": 30, "radius": 2}}])
doc.recompute()
h = _handle_create_hole(sketch_name=s.data["name"], {args})
doc.recompute()
results["data"] = {{"ok": h.success, "error": h.error, "output": h.output,
                   "removed": vol0 - body.Shape.Volume, "valid": body.Shape.isValid(),
                   "cut": doc.getObject(h.data["name"]).HoleCutType if h.success else None}}
"""


def _plate(run, args, face="Face6"):
    result = run(_PLATE.format(face=face, args=args))
    assert result["ok"], result.get("error")
    return result["data"]


def _cyl(d, h):
    return math.pi * (d / 2) ** 2 * h


class TestCreateHole:
    def test_countersink_through_all(self, run_freecad_script):
        d = _plate(run_freecad_script,
                   'diameter=5, head="countersink", head_diameter=10')
        assert d["ok"], d["error"]
        assert d["valid"] and d["cut"] == "Countersink"
        # per hole: Ø5 through 10 mm + a 90° cone from Ø10 down to Ø5 (2.5 mm deep)
        cone = math.pi * 2.5 / 3 * (5 ** 2 + 5 * 2.5 + 2.5 ** 2) - _cyl(5, 2.5)
        assert d["removed"] == pytest.approx(2 * (_cyl(5, 10) + cone), rel=1e-3)
        assert "2 holes" in d["output"]

    def test_counterbore_blind_flat(self, run_freecad_script):
        d = _plate(run_freecad_script,
                   'diameter=5, depth=6, drill_point="flat", head="counterbore", '
                   'head_diameter=9, head_depth=3')
        assert d["ok"], d["error"]
        assert d["cut"] == "Counterbore"
        per_hole = _cyl(9, 3) + _cyl(5, 3)
        assert d["removed"] == pytest.approx(2 * per_hole, rel=1e-3)

    def test_direction_is_detected(self, run_freecad_script):
        """A sketch on the Body's XY plane faces +Z, into the box: FreeCAD's
        default direction (against the normal) drills into air."""
        result = run_freecad_script("""
from freecad_ai.tools.freecad_tools import (_handle_create_primitive, _handle_create_sketch,
                                            _handle_create_hole)
r = _handle_create_primitive(shape_type="box", length=40, width=40, height=10)
doc.recompute()
body = doc.getObject(r.data["body_name"])
vol0 = body.Shape.Volume
s = _handle_create_sketch(plane="XY", body_name=body.Name, geometries=[
    {"type": "circle", "cx": 10, "cy": 10, "radius": 2},
    {"type": "circle", "cx": 30, "cy": 30, "radius": 2}])
h = _handle_create_hole(sketch_name=s.data["name"], diameter=4)
doc.recompute()
results["data"] = {"ok": h.success, "error": h.error, "removed": vol0 - body.Shape.Volume,
                   "reversed": doc.getObject(h.data["name"]).Reversed if h.success else None}
""")
        assert result["ok"], result.get("error")
        d = result["data"]
        assert d["ok"], d["error"]
        assert d["removed"] == pytest.approx(2 * _cyl(4, 10), rel=1e-3)
        assert d["reversed"] is True     # FreeCAD's default would have drilled into air

    def test_countersink_angle_in_radians(self, run_freecad_script):
        d = _plate(run_freecad_script,
                   f'diameter=5, head="countersink", head_diameter=10, '
                   f'countersink_angle={math.pi / 2!r}, angle_unit="rad"')
        assert d["ok"], d["error"]
        cone = math.pi * 2.5 / 3 * (5 ** 2 + 5 * 2.5 + 2.5 ** 2) - _cyl(5, 2.5)
        assert d["removed"] == pytest.approx(2 * (_cyl(5, 10) + cone), rel=1e-3)

    @pytest.mark.parametrize("args, message", [
        ('diameter=5, head="countersink"', "head_diameter"),
        ('diameter=5, head="counterbore", head_diameter=9', "head_depth"),
        ('diameter=5, head="countersink", head_diameter=4', "larger than"),
        ('diameter=0', "diameter"),
    ])
    def test_invalid_arguments(self, run_freecad_script, args, message):
        d = _plate(run_freecad_script, args)
        assert d["ok"] is False
        assert message in d["error"]

    def test_sketch_without_circles(self, run_freecad_script):
        result = run_freecad_script("""
from freecad_ai.tools.freecad_tools import (_handle_create_primitive, _handle_create_sketch,
                                            _handle_create_hole)
r = _handle_create_primitive(shape_type="box", length=40, width=40, height=10)
s = _handle_create_sketch(support=r.data["name"], face="Face6", geometries=[
    {"type": "line", "x1": 0, "y1": 0, "x2": 10, "y2": 0}])
h = _handle_create_hole(sketch_name=s.data["name"], diameter=5)
results["data"] = {"ok": h.success, "error": h.error,
                   "holes": [o.Name for o in doc.Objects if o.TypeId == "PartDesign::Hole"]}
""")
        assert result["ok"], result.get("error")
        d = result["data"]
        assert d["ok"] is False and "circle" in d["error"]
        assert d["holes"] == []          # rolled back


# FreeCAD writes the DXF itself, so the file is valid for every version's reader.
_DXF = """
import os, Part, importDXF
V = App.Vector
src = App.newDocument("Src")
objs = []
for a, b in ((V(0,0,0),V(60,0,0)),(V(60,0,0),V(60,30,0)),(V(60,30,0),V(0,30,0)),(V(0,30,0),V(0,0,0))):
    o = src.addObject("Part::Feature", "L"); o.Shape = Part.LineSegment(a, b).toShape(); objs.append(o)
c = src.addObject("Part::Feature", "C"); c.Shape = Part.Circle(V(15,15,0), V(0,0,1), 3).toShape(); objs.append(c)
src.recompute()
path = os.path.join(os.path.dirname(RESULT_FILE), "drawing.dxf")
importDXF.export(objs, path)
App.closeDocument("Src")
App.setActiveDocument(doc.Name)
other = App.newDocument("Other")
App.setActiveDocument(doc.Name)
pref = App.ParamGet("User parameter:BaseApp/Preferences/Mod/Draft")
pref.SetBool("dxfShowDialog", True)
from freecad_ai.tools.import_tools import _handle_import_dxf
"""


class TestImportDxf:
    def test_import_as_shapes(self, run_freecad_script):
        result = run_freecad_script(_DXF + """
before = set(o.Name for o in doc.Objects)
r = _handle_import_dxf(filepath=path)
new = [o for o in doc.Objects if o.Name not in before]
results["data"] = {"ok": r.success, "error": r.error, "output": r.output,
                   "edges": sum(len(o.Shape.Edges) for o in new if o.TypeId == "Part::Feature"),
                   "active": App.ActiveDocument.Name, "doc": doc.Name,
                   "other_empty": len(other.Objects) == 0,
                   "dialog_pref": pref.GetBool("dxfShowDialog", False)}
""")
        assert result["ok"], result.get("error")
        d = result["data"]
        assert d["ok"], d["error"]
        assert d["edges"] == 5
        assert "4 lines" in d["output"] and "1 circle" in d["output"]
        assert "60 x 30 mm" in d["output"]
        assert d["active"] == d["doc"] and d["other_empty"]
        assert d["dialog_pref"] is True          # the user's setting is restored

    def test_import_as_sketch_in_a_body(self, run_freecad_script):
        result = run_freecad_script(_DXF + """
from freecad_ai.tools.freecad_tools import _handle_create_body
b = _handle_create_body(label="Body").data["name"]
before = set(o.Name for o in doc.Objects)
r = _handle_import_dxf(filepath=path, mode="sketch", body_name=b)
doc.recompute()
new = [o for o in doc.Objects if o.Name not in before]
sk = doc.getObject(r.data["name"]) if r.success else None
results["data"] = {"ok": r.success, "error": r.error, "output": r.output,
                   "new": [(o.Name, o.TypeId) for o in new],
                   "geo": [g.__class__.__name__ for g in sk.Geometry] if sk else None,
                   "in_body": bool(sk) and sk in doc.getObject(b).Group,
                   "attached": bool(sk) and sk.MapMode == "FlatFace",
                   "valid": bool(sk) and sk.isValid(),
                   "active": App.ActiveDocument.Name, "doc": doc.Name}
""")
        assert result["ok"], result.get("error")
        d = result["data"]
        assert d["ok"], d["error"]
        assert [t for _, t in d["new"]] == ["Sketcher::SketchObject"], d["new"]
        assert sorted(d["geo"]) == ["Circle"] + ["LineSegment"] * 4
        assert d["in_body"] and d["attached"] and d["valid"]
        assert d["active"] == d["doc"]

    def test_missing_file(self, run_freecad_script):
        result = run_freecad_script("""
from freecad_ai.tools.import_tools import _handle_import_dxf
r = _handle_import_dxf(filepath="/nonexistent/x.dxf")
results["data"] = {"ok": r.success, "error": r.error}
""")
        assert result["ok"], result.get("error")
        assert result["data"]["ok"] is False and "not found" in result["data"]["error"]
