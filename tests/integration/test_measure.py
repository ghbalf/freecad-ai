"""Distances between real FreeCAD shapes in temporary documents."""

import math

import pytest

pytestmark = pytest.mark.integration


def test_box_distances(run_freecad_script):
    result = run_freecad_script("""
from freecad_ai.tools.freecad_tools import MEASURE
a = doc.addObject("Part::Box", "First")
b = doc.addObject("Part::Box", "Second")
for box in (a, b):
    box.Length = box.Width = box.Height = 10
for x in (15, 10, 7):
    b.Placement = App.Placement(App.Vector(x, 0, 0), App.Rotation())
    doc.recompute()
    for mode in ("distance", "minimum_distance"):
        r = MEASURE.handler(mode, a.Name, b.Name)
        assert r.success, r.error
        results["data"][f"{mode}_{x}"] = r.data[mode]
""")
    assert result["ok"], result["error"]
    assert result["data"] == pytest.approx({
        "distance_15": 15, "minimum_distance_15": 5,
        "distance_10": 10, "minimum_distance_10": 0,
        "distance_7": 7, "minimum_distance_7": 0,
    }, abs=1e-7)


def test_full_containment_in_either_order(run_freecad_script):
    result = run_freecad_script("""
from freecad_ai.tools.freecad_tools import MEASURE
outer = doc.addObject("Part::Feature", "Outer")
inner = doc.addObject("Part::Feature", "Inner")
inner.Shape = Part.makeBox(2, 2, 2, App.Vector(4, 4, 4))
solid = Part.makeBox(10, 10, 10)
for shape in (solid, Part.makeCompound([solid])):
    outer.Shape = shape
    doc.recompute()
    for a, b in ((outer, inner), (inner, outer)):
        r = MEASURE.handler("minimum_distance", a.Name, b.Name)
        assert r.success, r.error
        assert r.data["minimum_distance"] == 0, r
""")
    assert result["ok"], result["error"]


def test_mixed_compound_uses_the_closest_child(run_freecad_script):
    result = run_freecad_script("""
from freecad_ai.tools.freecad_tools import MEASURE
a = doc.addObject("Part::Feature", "Mixed")
a.Shape = Part.makeCompound([Part.makeBox(1, 1, 1), Part.Vertex(App.Vector(8, 0, 0))])
b = doc.addObject("Part::Feature", "Box")
b.Shape = Part.makeBox(1, 1, 1, App.Vector(10, 0, 0))
doc.recompute()
r = MEASURE.handler("minimum_distance", a.Name, b.Name)
assert r.success, r.error
results["data"] = r.data
""")
    assert result["ok"], result["error"]
    assert result["data"]["minimum_distance"] == pytest.approx(2)


def test_rotated_box_in_translated_part(run_freecad_script):
    result = run_freecad_script("""
from freecad_ai.tools.freecad_tools import MEASURE
a = doc.addObject("Part::Box", "First")
parent = doc.addObject("App::Part", "Parent")
b = parent.newObject("Part::Box", "Second")
for box in (a, b):
    box.Length = box.Width = box.Height = 10
parent.Placement = App.Placement(App.Vector(10, 0, 0), App.Rotation())
b.Placement = App.Placement(App.Vector(7, 9, 0), App.Rotation(App.Vector(0, 0, 1), 45))
doc.recompute()
before = b.Placement
r = MEASURE.handler("minimum_distance", a.Name, b.Name)
assert r.success, r.error
assert b.Placement == before
results["data"] = r.data
""")
    assert result["ok"], result["error"]
    # The bounding boxes overlap. The nearest point to (10, 10) is (13, 13)
    # on the rotated box's edge x + y = 26.
    assert result["data"]["minimum_distance"] == pytest.approx(math.sqrt(18))


def test_unusable_geometry(run_freecad_script):
    result = run_freecad_script("""
from freecad_ai.tools.freecad_tools import MEASURE
box = doc.addObject("Part::Box", "Box")
group = doc.addObject("App::DocumentObjectGroup", "Group")
empty = doc.addObject("Part::Feature", "Empty")
bad = doc.addObject("Part::Feature", "Bad")
bad.Shape = Part.Solid(Part.Shell(Part.makeBox(10, 10, 10).Faces[:-1]))
doc.recompute()
for obj in (group, empty, bad):
    r = MEASURE.handler("minimum_distance", box.Name, obj.Name)
    assert not r.success and obj.Name in r.error, r
""")
    assert result["ok"], result["error"]
