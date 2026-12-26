"""Real FreeCAD: the sketch status names the actual cause (#211), and the
documented centre/origin form works (#210)."""

import pytest

pytestmark = pytest.mark.integration

_SETUP = """
from freecad_ai.tools.freecad_tools import (
    _handle_create_body, _handle_create_sketch, _handle_edit_sketch)
body = _handle_create_body(label="Cam").data["name"]
doc.recompute()
sk = _handle_create_sketch(body_name=body, plane="XY", label="P",
    geometries=[{"type": "circle", "cx": 40, "cy": 0, "radius": 50}]).data["name"]
"""


class TestSketchConstraintFeedback:
    def test_malformed_circle_constraint_is_reported_as_malformed(self, run_freecad_script):
        # The exact call a model made in the cam test: no first_pos for the centre.
        result = run_freecad_script(_SETUP + """
r = _handle_edit_sketch(sketch_name=sk, add_constraints=[
    {"type": "DistanceX", "first": 0, "value": 40},
    {"type": "DistanceY", "first": 0, "value": 0},
    {"type": "Radius", "first": 0, "value": 50}])
results["data"] = {"output": r.output}
""")
        assert result["ok"], result
        out = result["data"]["output"]
        assert "Over-constrained" not in out
        assert "Malformed constraints: 0, 1" in out
        assert "3=centre" in out

    def test_documented_centre_form_fully_constrains_a_circle(self, run_freecad_script):
        result = run_freecad_script(_SETUP + """
r = _handle_edit_sketch(sketch_name=sk, add_constraints=[
    {"type": "DistanceX", "first": -1, "first_pos": 1, "second": 0, "second_pos": 3, "value": 40},
    {"type": "DistanceY", "first": -1, "first_pos": 1, "second": 0, "second_pos": 3, "value": 0},
    {"type": "Radius", "first": 0, "value": 50}])
results["data"] = {"output": r.output}
""")
        assert result["ok"], result
        assert "Fully constrained." in result["data"]["output"]

    def test_conflicting_constraints_are_named(self, run_freecad_script):
        result = run_freecad_script(_SETUP + """
r = _handle_edit_sketch(sketch_name=sk, add_constraints=[
    {"type": "Radius", "first": 0, "value": 50},
    {"type": "Diameter", "first": 0, "value": 60}])
results["data"] = {"output": r.output}
""")
        assert result["ok"], result
        assert "Conflicting constraints: 0, 1" in result["data"]["output"]
