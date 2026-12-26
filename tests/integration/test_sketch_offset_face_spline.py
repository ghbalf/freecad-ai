"""Real FreeCAD: sketch offset follows the plane normal (#213), face sketches
report where they are (#214), polygon and bspline geometry (#215)."""

import pytest

pytestmark = pytest.mark.integration

_PLACEMENT = """
def where(name):
    sk = doc.getObject(name); pl = sk.getGlobalPlacement()
    return {"origin": [round(c, 3) for c in pl.Base],
            "normal": [round(c, 3) for c in pl.Rotation.multVec(App.Vector(0, 0, 1))]}
"""


class TestOffsetAlongNormal:
    def test_offset_moves_each_origin_plane_along_its_normal(self, run_freecad_script):
        result = run_freecad_script(_PLACEMENT + """
from freecad_ai.tools.freecad_tools import _handle_create_body, _handle_create_sketch
out = {}
for plane in ("XY", "XZ", "YZ"):
    b = _handle_create_body(label="B" + plane).data["name"]; doc.recompute()
    r = _handle_create_sketch(body_name=b, plane=plane, offset=40,
        geometries=[{"type": "circle", "cx": 0, "cy": 0, "radius": 5}])
    doc.recompute(); out[plane] = where(r.data["name"])
results["data"] = out
""")
        assert result["ok"], result
        d = result["data"]
        assert d["XY"] == {"origin": [0, 0, 40], "normal": [0, 0, 1]}
        assert d["XZ"] == {"origin": [0, -40, 0], "normal": [0, -1, 0]}
        assert d["YZ"] == {"origin": [40, 0, 0], "normal": [1, 0, 0]}


    def test_standalone_sketch_matches_the_body_plane_frame(self, run_freecad_script):
        # Without a body the sketch is not attached; it must still lie on the
        # requested plane, offset along its normal, like a body sketch (#213).
        result = run_freecad_script("""
from freecad_ai.tools.freecad_tools import (
    _handle_create_body, _handle_create_sketch, _sketch_frame)
out = {}
for plane in ("XY", "XZ", "YZ"):
    b = _handle_create_body(label="B" + plane).data["name"]; doc.recompute()
    in_body = _handle_create_sketch(body_name=b, plane=plane, offset=25).data["name"]
    alone = _handle_create_sketch(plane=plane, offset=25).data["name"]
    doc.recompute()
    out[plane] = [_sketch_frame(doc.getObject(in_body)), _sketch_frame(doc.getObject(alone))]
results["data"] = out
""")
        assert result["ok"], result
        for plane, (in_body, alone) in result["data"].items():
            assert alone == in_body, plane


class TestFaceSketchReportsPlacement:
    def test_reported_axes_map_sketch_points_to_their_global_position(self, run_freecad_script):
        result = run_freecad_script("""
from freecad_ai.tools.freecad_tools import _handle_create_primitive, _handle_create_sketch
_handle_create_primitive(shape_type="box", label="Block", body_label="Guide",
    length=60, width=60, height=30, x=-30, y=200, z=-5)
doc.recompute()
r = _handle_create_sketch(support="Block", face="Face4",
    geometries=[{"type": "circle", "cx": 7, "cy": 11, "radius": 3}])
doc.recompute()
sk = doc.getObject(r.data["name"])
actual = sk.getGlobalPlacement().multVec(sk.Geometry[0].Center)
results["data"] = {"output": r.output, "placement": r.data.get("placement"),
                   "actual": [round(c, 3) for c in actual]}
""")
        assert result["ok"], result
        d = result["data"]
        p = d["placement"]
        assert p is not None
        predicted = [round(o + 7 * x + 11 * y, 3)
                     for o, x, y in zip(p["origin"], p["x_axis"], p["y_axis"])]
        assert predicted == d["actual"]
        assert p["normal"] == [0, 1, 0]
        assert "Sketch origin" in d["output"] and "local X" in d["output"]

    def test_plain_xy_sketch_output_has_no_placement_line(self, run_freecad_script):
        result = run_freecad_script("""
from freecad_ai.tools.freecad_tools import _handle_create_body, _handle_create_sketch
b = _handle_create_body(label="B").data["name"]; doc.recompute()
r = _handle_create_sketch(body_name=b, plane="XY",
    geometries=[{"type": "circle", "cx": 0, "cy": 0, "radius": 5}])
results["data"] = {"output": r.output}
""")
        assert result["ok"], result
        assert "Sketch origin" not in result["data"]["output"]


_STAR = [[40, 0], [12, 12], [0, 40], [-12, 12], [-40, 0], [-12, -12], [0, -40], [12, -12]]


class TestPolygonAndBSpline:
    def test_create_sketch_polygon_is_closed_and_pads(self, run_freecad_script):
        result = run_freecad_script(f"""
from freecad_ai.tools.freecad_tools import _handle_create_body, _handle_create_sketch, _handle_pad_sketch
b = _handle_create_body(label="B").data["name"]; doc.recompute()
r = _handle_create_sketch(body_name=b, plane="XY",
    geometries=[{{"type": "polygon", "points": {_STAR}}}])
doc.recompute()
sk = doc.getObject(r.data["name"])
p = _handle_pad_sketch(sketch_name=sk.Name, length=10)
doc.recompute()
body = doc.getObject(b)
results["data"] = {{"geo": sk.GeometryCount, "coincident": sum(c.Type == "Coincident" for c in sk.Constraints),
                    "pad_ok": p.success, "valid": body.Shape.isValid(), "volume": body.Shape.Volume}}
""")
        assert result["ok"], result
        d = result["data"]
        assert d["geo"] == 8 and d["coincident"] == 8
        assert d["pad_ok"] and d["valid"] and d["volume"] > 0

    def test_closed_bspline_pads_into_a_valid_solid(self, run_freecad_script):
        result = run_freecad_script("""
import math
from freecad_ai.tools.freecad_tools import _handle_create_body, _handle_create_sketch, _handle_pad_sketch
pts = [[50 * math.cos(math.radians(a)), 30 * math.sin(math.radians(a))] for a in range(0, 360, 15)]
b = _handle_create_body(label="B").data["name"]; doc.recompute()
r = _handle_create_sketch(body_name=b, plane="XY",
    geometries=[{"type": "bspline", "points": pts, "closed": True}])
doc.recompute()
p = _handle_pad_sketch(sketch_name=r.data["name"], length=10)
doc.recompute()
s = doc.getObject(b).Shape
results["data"] = {"ok": r.success, "out": r.output, "pad_ok": p.success, "valid": s.isValid(),
                   "volume": s.Volume, "ellipse": math.pi * 50 * 30 * 10}
""")
        assert result["ok"], result
        d = result["data"]
        assert d["ok"] and d["pad_ok"] and d["valid"], d
        assert abs(d["volume"] - d["ellipse"]) / d["ellipse"] < 0.01

    def test_edit_sketch_adds_an_open_bspline_through_the_points(self, run_freecad_script):
        result = run_freecad_script("""
from freecad_ai.tools.freecad_tools import _handle_create_body, _handle_create_sketch, _handle_edit_sketch
b = _handle_create_body(label="B").data["name"]; doc.recompute()
sk = _handle_create_sketch(body_name=b, plane="XY").data["name"]
r = _handle_edit_sketch(sketch_name=sk, add_geometries=[
    {"type": "bspline", "points": [[0, 0], [10, 8], [20, 0], [30, -8]]}])
doc.recompute()
g = doc.getObject(sk).Geometry[-1]
results["data"] = {"ok": r.success, "type": g.TypeId,
                   "start": [round(c, 3) for c in g.StartPoint], "end": [round(c, 3) for c in g.EndPoint],
                   "dist_mid": round(g.toShape().distToShape(Part.Vertex(App.Vector(10, 8, 0)))[0], 6)}
""")
        assert result["ok"], result
        d = result["data"]
        assert d["ok"] and d["type"] == "Part::GeomBSplineCurve"
        assert d["start"] == [0, 0, 0] and d["end"] == [30, -8, 0]
        assert d["dist_mid"] < 1e-6

    def test_too_few_points_is_a_clean_error(self, run_freecad_script):
        result = run_freecad_script("""
from freecad_ai.tools.freecad_tools import _handle_create_body, _handle_create_sketch
b = _handle_create_body(label="B").data["name"]; doc.recompute()
r = _handle_create_sketch(body_name=b, plane="XY",
    geometries=[{"type": "polygon", "points": [[0, 0], [10, 0]]}])
results["data"] = {"ok": r.success, "error": r.error, "sketches": len(doc.getObjectsByLabel("Sketch"))}
""")
        assert result["ok"], result
        d = result["data"]
        assert not d["ok"] and "at least 3 points" in d["error"]
        assert d["sketches"] == 0  # the step was rolled back
