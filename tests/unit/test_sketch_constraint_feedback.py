"""Sketch tools must say why a sketch doesn't solve, and document point numbers (#210, #211).

The solve() codes and the 1-based constraint lists below are what FreeCAD
1.1.4 and 1.0.2 return (probed 2026-12-26).
"""

from types import SimpleNamespace

from freecad_ai.tools.freecad_tools import _constraint_status
from freecad_ai.tools.setup import create_default_registry


def _sketch(code, dof=2, malformed=(), conflicting=(), redundant=()):
    return SimpleNamespace(
        solve=lambda: code, DoF=dof,
        MalformedConstraints=list(malformed),
        ConflictingConstraints=list(conflicting),
        RedundantConstraints=list(redundant))


class TestConstraintStatus:
    def test_malformed_names_constraints_zero_based_and_the_point_numbers(self):
        status = _constraint_status(_sketch(-5, malformed=[1, 2]))
        assert "Over-constrained" not in status
        assert "Malformed constraints: 0, 1" in status
        assert "3=centre" in status

    def test_conflicting_names_constraints(self):
        status = _constraint_status(_sketch(-3, conflicting=[1, 2]))
        assert "Conflicting constraints: 0, 1" in status
        assert "Over-constrained" not in status

    def test_redundant_names_constraints(self):
        status = _constraint_status(_sketch(-2, redundant=[2]))
        assert "Redundant constraints: 1" in status

    def test_solver_failure_is_not_called_over_constrained(self):
        status = _constraint_status(_sketch(-1))
        assert "Over-constrained" not in status
        assert "solver failed" in status.lower()

    def test_missing_lists_still_give_the_cause(self):
        sketch = SimpleNamespace(solve=lambda: -3, DoF=0)  # no list attributes
        assert "Conflicting constraints" in _constraint_status(sketch)

    def test_solved_sketches_unchanged(self):
        assert _constraint_status(_sketch(0, dof=0)) == " Fully constrained."
        assert _constraint_status(_sketch(0, dof=3)) == " Under-constrained (3 DOF remaining)."


def _param(tool, name):
    reg = create_default_registry()
    return next(p for p in reg.get(tool).parameters if p.name == name).description


class TestPointNumbersDocumented:
    def test_edit_sketch_documents_centre_and_origin(self):
        d = _param("edit_sketch", "add_constraints")
        assert "3=centre" in d
        assert "-1" in d and "origin" in d
        assert "second_pos:3" in d.replace(" ", "")

    def test_create_sketch_documents_centre_and_origin(self):
        d = _param("create_sketch", "constraints")
        assert "3=centre" in d
        assert "-1" in d and "origin" in d


class TestSketchToolDescriptions:
    """#213/#214/#215: what the model reads must match what the tools do."""

    def test_offset_names_each_plane_normal(self):
        d = _param("create_sketch", "offset")
        assert "XZ" in d and "-Y" in d and "YZ" in d and "+X" in d

    def test_face_sketches_point_to_the_reported_placement(self):
        reg = create_default_registry()
        desc = reg.get("create_sketch").description + _param("create_sketch", "face")
        assert "origin" in desc and "placement" in desc.lower()

    def test_polygon_and_bspline_documented_in_both_tools(self):
        for tool, param in (("create_sketch", "geometries"), ("edit_sketch", "add_geometries")):
            d = _param(tool, param)
            assert "polygon" in d and "bspline" in d and "points" in d and "closed" in d, tool
