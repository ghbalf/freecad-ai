"""One rule for every angle a tool takes.

A plain number is in degrees, unless the call passes ``angle_unit="rad"``.
A string with its own unit ("90 deg", "90°", "1.5708 rad") always wins.
FreeCAD itself mixes units (Revolution.Angle in degrees, Part.ArcOfCircle and
Sketcher Angle constraints in radians), so handlers convert through here and
never pass a model's number straight through.
"""

import math
import re

from .registry import ToolParam

ANGLE_UNIT_PARAM = ToolParam(
    "angle_unit", "string",
    "Unit of the plain-number angles in this call: 'deg' (default) or 'rad'. "
    "An angle given as a string with its own unit ('90 deg', '90°', '1.5708 rad') "
    "always uses that unit.",
    required=False, enum=["deg", "rad"], default="deg",
)

_UNITS = {
    "deg": "deg", "degree": "deg", "degrees": "deg", "°": "deg",
    "rad": "rad", "radian": "rad", "radians": "rad",
}
_VALUE = re.compile(r"^\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)\s*([^\d\s.+-][^\s]*)?\s*$")


def _unit(unit) -> str:
    if unit is None:
        return "deg"
    u = _UNITS.get(str(unit).strip().lower())
    if u is None:
        raise ValueError(f"angle_unit must be 'deg' or 'rad', not {unit!r}")
    return u


def to_degrees(value, unit="deg") -> float:
    """Return *value* in degrees; see the module docstring for the rule."""
    call_unit = _unit(unit)
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise ValueError(f"not an angle: {value!r}")
    if isinstance(value, str):
        m = _VALUE.match(value)
        if not m:
            raise ValueError(f"not an angle: {value!r} (use e.g. 90, '90 deg' or '1.57 rad')")
        number, own = float(m.group(1)), m.group(2)
        u = _unit(own) if own else call_unit
    else:
        number, u = float(value), call_unit
    return math.degrees(number) if u == "rad" else number


def to_radians(value, unit="deg") -> float:
    """Return *value* in radians; see the module docstring for the rule."""
    return math.radians(to_degrees(value, unit))
