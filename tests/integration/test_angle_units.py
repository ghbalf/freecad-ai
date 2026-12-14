"""Every angle a tool takes: plain number = degrees, angle_unit='rad' switches,
a string with its own unit wins. Checked against what FreeCAD actually built.
Also: an unconstrained sketch must not be reported as fully constrained."""

import math

import pytest

pytestmark = pytest.mark.integration

_ARC = """
from freecad_ai.tools.freecad_tools import _handle_create_sketch
r = _handle_create_sketch(geometries=[{{"type": "arc", "cx": 0, "cy": 0, "radius": 10,
                                       "start_angle": {start}, "end_angle": {end}}}]{extra})
s = doc.getObject(r.data["name"])
g = s.Geometry[0]
results["data"] = {{"ok": r.success, "error": r.error,
                   "start": [g.StartPoint.x, g.StartPoint.y],
                   "end": [g.EndPoint.x, g.EndPoint.y]}}
"""


def _arc(run, start, end, extra=""):
    result = run(_ARC.format(start=start, end=end, extra=extra))
    assert result["ok"], result.get("error")
    d = result["data"]
    assert d["ok"], d["error"]
    return d


class TestSketchArcs:
    def test_create_sketch_arc_degrees(self, run_freecad_script):
        d = _arc(run_freecad_script, 0, 90)
        assert d["start"] == pytest.approx([10, 0], abs=1e-6)
        assert d["end"] == pytest.approx([0, 10], abs=1e-6)

    def test_create_sketch_arc_radians_by_call_unit(self, run_freecad_script):
        d = _arc(run_freecad_script, 0, math.pi / 2, extra=', angle_unit="rad"')
        assert d["end"] == pytest.approx([0, 10], abs=1e-6)

    def test_create_sketch_arc_string_units(self, run_freecad_script):
        d = _arc(run_freecad_script, '"0 deg"', '"1.5707963 rad"')
        assert d["end"] == pytest.approx([0, 10], abs=1e-5)

    def test_create_sketch_invalid_angle_fails(self, run_freecad_script):
        result = run_freecad_script("""
from freecad_ai.tools.freecad_tools import _handle_create_sketch
r = _handle_create_sketch(geometries=[{"type": "arc", "cx": 0, "cy": 0, "radius": 10,
                                       "start_angle": 0, "end_angle": "ninety"}])
results["data"] = {"ok": r.success, "error": r.error}
""")
        assert result["ok"], result.get("error")
        d = result["data"]
        assert d["ok"] is False
        assert "ninety" in d["error"]

    def test_edit_sketch_arc_degrees(self, run_freecad_script):
        result = run_freecad_script("""
from freecad_ai.tools.freecad_tools import _handle_create_sketch, _handle_edit_sketch
r = _handle_create_sketch(geometries=[{"type": "line", "x1": 0, "y1": 0, "x2": 5, "y2": 0}])
r2 = _handle_edit_sketch(sketch_name=r.data["name"], add_geometries=[
    {"type": "arc", "cx": 0, "cy": 0, "radius": 10, "start_angle": 90, "end_angle": 180}])
g = doc.getObject(r.data["name"]).Geometry[-1]
results["data"] = {"ok": r2.success, "error": r2.error,
                   "start": [g.StartPoint.x, g.StartPoint.y], "end": [g.EndPoint.x, g.EndPoint.y]}
""")
        assert result["ok"], result.get("error")
        d = result["data"]
        assert d["ok"], d["error"]
        assert d["start"] == pytest.approx([0, 10], abs=1e-6)
        assert d["end"] == pytest.approx([-10, 0], abs=1e-6)


_ANGLE_CON = """
from freecad_ai.tools.freecad_tools import _handle_create_sketch, _handle_edit_sketch
line = {{"type": "line", "x1": 0, "y1": 0, "x2": 10, "y2": 3}}
con = {{"type": "Angle", "first": 0, "value": {value}}}
{call}
c = [c for c in s.Constraints if c.Type == "Angle"][0]
results["data"] = {{"ok": r.success, "error": r.error, "value_rad": c.Value,
                   "output": r.output}}
"""
_CREATE = """r = _handle_create_sketch(geometries=[line], constraints=[con]{extra})
s = doc.getObject(r.data["name"])"""
_EDIT = """r0 = _handle_create_sketch(geometries=[line])
r = _handle_edit_sketch(sketch_name=r0.data["name"], add_constraints=[con]{extra})
s = doc.getObject(r0.data["name"])"""


class TestAngleConstraints:
    @pytest.mark.parametrize("call", [_CREATE, _EDIT], ids=["create", "edit"])
    def test_angle_constraint_degrees(self, run_freecad_script, call):
        result = run_freecad_script(_ANGLE_CON.format(value=30, call=call.format(extra="")))
        assert result["ok"], result.get("error")
        d = result["data"]
        assert d["ok"], d["error"]
        assert d["value_rad"] == pytest.approx(math.radians(30), abs=1e-9)
        assert "Angle = 30" in d["output"]          # reported in degrees

    @pytest.mark.parametrize("call", [_CREATE, _EDIT], ids=["create", "edit"])
    def test_angle_constraint_radians(self, run_freecad_script, call):
        result = run_freecad_script(_ANGLE_CON.format(
            value=0.5, call=call.format(extra=', angle_unit="rad"')))
        assert result["ok"], result.get("error")
        d = result["data"]
        assert d["ok"], d["error"]
        assert d["value_rad"] == pytest.approx(0.5, abs=1e-9)


class TestConstraintStatus:
    def test_unconstrained_line_is_not_fully_constrained(self, run_freecad_script):
        result = run_freecad_script("""
from freecad_ai.tools.freecad_tools import _handle_create_sketch, _handle_edit_sketch
r = _handle_create_sketch(geometries=[{"type": "line", "x1": 0, "y1": 0, "x2": 10, "y2": 3}])
r2 = _handle_edit_sketch(sketch_name=r.data["name"], label="L")
results["data"] = {"create": r.output, "edit": r2.output}
""")
        assert result["ok"], result.get("error")
        for key in ("create", "edit"):
            out = result["data"][key]
            assert "Fully constrained" not in out, out
            assert "Under-constrained (4 DOF" in out, out

    def test_constrained_rectangle_is_fully_constrained(self, run_freecad_script):
        result = run_freecad_script("""
from freecad_ai.tools.freecad_tools import _handle_create_sketch
r = _handle_create_sketch(geometries=[{"type": "rectangle", "x": 0, "y": 0, "width": 10, "height": 5}],
                          constraints=[{"type": "DistanceX", "first": -1, "first_pos": 1, "second": 0, "second_pos": 1, "value": 0},
                                       {"type": "DistanceY", "first": -1, "first_pos": 1, "second": 0, "second_pos": 1, "value": 0}])
results["data"] = {"out": r.output}
""")
        assert result["ok"], result.get("error")
        assert "Fully constrained" in result["data"]["out"], result["data"]["out"]


class TestFeatureAngles:
    def test_revolve_radians(self, run_freecad_script):
        result = run_freecad_script("""
from freecad_ai.tools.freecad_tools import _handle_create_body, _handle_create_sketch, _handle_revolve_sketch
body = _handle_create_body(label="Body").data["name"]
s = _handle_create_sketch(plane="XZ", body_name=body, geometries=[
    {"type": "rectangle", "x": 5, "y": 0, "width": 5, "height": 10}])
r = _handle_revolve_sketch(sketch_name=s.data["name"], axis="V_Axis", angle=1.5707963267948966,
                           angle_unit="rad")
results["data"] = {"ok": r.success, "error": r.error,
                   "angle": doc.getObject(r.data["name"]).Angle.Value if r.success else None}
""")
        assert result["ok"], result.get("error")
        d = result["data"]
        assert d["ok"], d["error"]
        assert d["angle"] == pytest.approx(90.0, abs=1e-4)

    @pytest.mark.parametrize("tool", ["transform_object", "duplicate_object"])
    def test_rotation_radians(self, run_freecad_script, tool):
        result = run_freecad_script(f"""
from freecad_ai.tools.freecad_tools import _handle_create_primitive, _handle_{tool}
_handle_create_primitive(shape_type="box", label="Box")
doc.recompute()
r = _handle_{tool}(object_name="Box", rotate_axis_z=1.0, rotate_angle={math.pi / 2!r}, angle_unit="rad")
doc.recompute()
name = r.data["name"] if r.data and "name" in r.data else "Box"
results["data"] = {{"ok": r.success, "error": r.error,
                   "angle": doc.getObject(name).Placement.Rotation.Angle}}
""")
        assert result["ok"], result.get("error")
        d = result["data"]
        assert d["ok"], d["error"]
        assert d["angle"] == pytest.approx(math.pi / 2, abs=1e-6)

    def test_polar_pattern_radians(self, run_freecad_script):
        result = run_freecad_script(f"""
from freecad_ai.tools.freecad_tools import _handle_create_primitive, _handle_polar_pattern
r1 = _handle_create_primitive(shape_type="box", length=10, width=10, height=10)
doc.recompute()
r = _handle_polar_pattern(feature_name=r1.data["name"], axis="Z", angle={math.pi!r},
                          occurrences=2, angle_unit="rad")
results["data"] = {{"ok": r.success, "error": r.error,
                   "angle": doc.getObject(r.data["name"]).Angle.Value}}
""")
        assert result["ok"], result.get("error")
        d = result["data"]
        assert d["ok"], d["error"]
        assert d["angle"] == pytest.approx(180.0, abs=1e-4)

    def test_multi_transform_polar_step_radians(self, run_freecad_script):
        result = run_freecad_script("""
from freecad_ai.tools.freecad_tools import _handle_create_primitive, _handle_multi_transform
r1 = _handle_create_primitive(shape_type="box", length=10, width=10, height=10)
doc.recompute()
r = _handle_multi_transform(feature_names=[r1.data["name"]], transformations=[
    {"type": "polar_pattern", "axis": "Z", "angle": 3.141592653589793, "occurrences": 2}],
    angle_unit="rad")
m = doc.getObject(r.data["name"])
results["data"] = {"ok": r.success, "error": r.error,
                   "angle": m.Transformations[0].Angle.Value}
""")
        assert result["ok"], result.get("error")
        d = result["data"]
        assert d["ok"], d["error"]
        assert d["angle"] == pytest.approx(180.0, abs=1e-4)
