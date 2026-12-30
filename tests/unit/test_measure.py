"""Tests for the measure tool without FreeCAD."""

import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from freecad_ai.tools.freecad_tools import MEASURE
from freecad_ai.tools.registry import ToolRegistry


@pytest.fixture
def objects(monkeypatch):
    objects = {}
    for name in ("First", "Second"):
        shape = Mock(ShapeType="Solid")
        shape.isNull.return_value = False
        shape.isValid.return_value = True
        objects[name] = SimpleNamespace(Label=name, Shape=shape)
    doc = SimpleNamespace(getObject=objects.get, Objects=list(objects.values()))
    app = SimpleNamespace(ActiveDocument=doc, Vector=lambda center: center)
    monkeypatch.setitem(sys.modules, "FreeCAD", app)
    return objects


def test_distance_modes_in_schema():
    registry = ToolRegistry()
    registry.register(MEASURE)
    params = registry.to_openai_schema()[0]["function"]["parameters"]
    assert {"distance", "minimum_distance"} <= set(params["properties"]["measure_type"]["enum"])
    assert "target2" not in params["required"]


def test_minimum_distance_preserves_precision(objects):
    measure = objects["First"].Shape.distToShape
    measure.return_value = (0.000123456789, [], [])
    result = MEASURE.handler("minimum_distance", "First", "Second")
    assert result.success, result.error
    assert result.data == {"minimum_distance": 0.000123456789}
    assert "0.000123457 mm" in result.output
    measure.assert_called_once_with(objects["Second"].Shape)


def test_distance_still_uses_bounding_box_centers(objects):
    first, second = objects["First"].Shape, objects["Second"].Shape
    first.BoundBox.Center.distanceToPoint.return_value = 15.0
    result = MEASURE.handler("distance", "First", "Second")
    assert result.success, result.error
    assert result.output == "Distance between centers of 'First' and 'Second': 15.000mm"
    assert result.data == {"distance": 15.0}
    first.BoundBox.Center.distanceToPoint.assert_called_once_with(second.BoundBox.Center)
    first.distToShape.assert_not_called()


@pytest.mark.parametrize("a, b, message", [
    ("", "Second", "target"),
    ("First", "", "target2"),
    ("Missing", "Second", "Missing"),
    ("First", "Missing", "Missing"),
])
def test_missing_targets(objects, a, b, message):
    result = MEASURE.handler("minimum_distance", a, b)
    assert not result.success and message in result.error


@pytest.mark.parametrize("problem", ["missing", "null", "invalid", "empty", "broken"])
def test_rejects_unusable_geometry(objects, problem):
    obj = objects["Second"]
    if problem == "missing":
        del obj.Shape
    elif problem == "null":
        obj.Shape.isNull.return_value = True
    elif problem == "invalid":
        obj.Shape.isValid.return_value = False
    elif problem == "empty":
        obj.Shape.ShapeType = "Compound"
        obj.Shape.childShapes.return_value = []
    else:
        obj.State = ["Invalid"]
    result = MEASURE.handler("minimum_distance", "First", "Second")
    assert not result.success and "Second" in result.error
    objects["First"].Shape.distToShape.assert_not_called()


def test_kernel_failure_keeps_context(objects):
    objects["First"].Shape.distToShape.side_effect = RuntimeError("OCC failed")
    result = MEASURE.handler("minimum_distance", "First", "Second")
    assert not result.success
    assert all(text in result.error for text in ("First", "Second", "OCC failed"))


@pytest.mark.parametrize("gap", [float("nan"), float("inf"), -1.0])
def test_invalid_kernel_result(objects, gap):
    objects["First"].Shape.distToShape.return_value = (gap, [], [])
    result = MEASURE.handler("minimum_distance", "First", "Second")
    assert not result.success and "Invalid distance" in result.error
