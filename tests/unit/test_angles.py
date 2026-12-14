"""Angles: a plain number is degrees unless the call says angle_unit='rad';
a value with its own unit ('90 deg', '90°', '1.57 rad') always wins."""

import math

import pytest

from freecad_ai.tools.angles import ANGLE_UNIT_PARAM, to_degrees, to_radians


class TestToDegrees:
    @pytest.mark.parametrize("value, expected", [
        (90, 90.0),
        (12.5, 12.5),
        ("45", 45.0),
        (-30, -30.0),
        (0, 0.0),
    ])
    def test_plain_number_is_degrees_by_default(self, value, expected):
        assert to_degrees(value) == pytest.approx(expected)

    def test_plain_number_with_rad_unit(self):
        assert to_degrees(math.pi / 2, "rad") == pytest.approx(90.0)

    @pytest.mark.parametrize("value", [
        "90 deg", "90deg", "90°", "90 °", " 90 Deg ", "90 degrees", "90 degree",
        "1.5707963 rad", "1.5707963rad", "1.5707963 radians",
    ])
    def test_value_with_unit(self, value):
        assert to_degrees(value) == pytest.approx(90.0, abs=1e-5)

    def test_own_unit_overrides_call_unit(self):
        assert to_degrees("90 deg", "rad") == pytest.approx(90.0)
        assert to_degrees("3.14159265 rad", "deg") == pytest.approx(180.0, abs=1e-5)

    @pytest.mark.parametrize("value", ["", "abc", "90 mm", "rad", None, True, [90]])
    def test_invalid_value_raises(self, value):
        with pytest.raises(ValueError):
            to_degrees(value)

    @pytest.mark.parametrize("unit", ["grad", "turns", ""])
    def test_invalid_call_unit_raises(self, unit):
        with pytest.raises(ValueError):
            to_degrees(90, unit)

    def test_none_unit_means_degrees(self):
        assert to_degrees(90, None) == pytest.approx(90.0)


class TestToRadians:
    def test_degrees_default(self):
        assert to_radians(180) == pytest.approx(math.pi)

    def test_rad_unit_passes_through(self):
        assert to_radians(1.25, "rad") == pytest.approx(1.25)

    def test_string_with_unit(self):
        assert to_radians("90°") == pytest.approx(math.pi / 2)


class TestAngleUnitParam:
    def test_shape(self):
        assert ANGLE_UNIT_PARAM.name == "angle_unit"
        assert ANGLE_UNIT_PARAM.enum == ["deg", "rad"]
        assert ANGLE_UNIT_PARAM.required is False
        assert ANGLE_UNIT_PARAM.default == "deg"


ANGLE_TOOLS = {
    "create_sketch", "edit_sketch", "revolve_sketch", "transform_object",
    "duplicate_object", "polar_pattern", "multi_transform", "create_hole",
}


def _registry():
    from freecad_ai.tools.setup import create_default_registry
    return create_default_registry()


def test_every_angle_tool_offers_angle_unit():
    reg = _registry()
    for name in sorted(ANGLE_TOOLS):
        tool = reg.get(name)
        assert tool is not None, name
        params = {p.name for p in tool.resolve_params()}
        assert "angle_unit" in params, name


def test_no_tool_with_an_angle_lacks_angle_unit():
    """A new tool with an angle parameter must join the convention."""
    reg = _registry()
    for tool in reg.list_tools():
        params = tool.resolve_params()
        text = " ".join(
            f"{p.name} {p.description} {p.items or ''}" for p in params
        ).lower()
        if "angle" in text.replace("angle_unit", "") and tool.name not in ANGLE_TOOLS:
            pytest.fail(f"{tool.name} has an angle but is not in ANGLE_TOOLS")
