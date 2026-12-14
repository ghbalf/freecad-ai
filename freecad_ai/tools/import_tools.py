"""import_dxf: bring a DXF drawing into the active document (#184).

Wraps FreeCAD's own DXF importer (``importDXF``, part of Draft) with what an
agent needs and the plain importer doesn't do:

- In the GUI the importer opens a modal "DXF Import" options dialog, which
  would block the call until someone clicks it. Its ``dxfShowDialog``
  preference is switched off for the import and restored afterwards.
- It makes the target document active; the tool puts back the one that was.
- It says what arrived (lines, circles, arcs, … and the overall size), so a
  dropped entity or a wrong scale is visible at once.
- ``mode="sketch"`` turns the drawing into one sketch, optionally inside a
  Body on one of its origin planes, ready for pad/pocket/create_hole.
"""

import os

from .registry import ToolDefinition, ToolParam, ToolResult

_DRAFT_PREFS = "User parameter:BaseApp/Preferences/Mod/Draft"


def _curve_kind(edge) -> str:
    name = edge.Curve.__class__.__name__
    if name in ("Line", "LineSegment"):
        return "line"
    if name == "Circle":
        return "circle" if edge.isClosed() else "arc"
    if name == "Ellipse":
        return "ellipse" if edge.isClosed() else "elliptic arc"
    if name in ("BSplineCurve", "BezierCurve"):
        return "spline"
    return name.lower()


def _summary(edges) -> str:
    counts = {}
    for e in edges:
        k = _curve_kind(e)
        counts[k] = counts.get(k, 0) + 1
    order = ["line", "circle", "arc", "ellipse", "elliptic arc", "spline"]
    keys = [k for k in order if k in counts] + sorted(k for k in counts if k not in order)
    return ", ".join(f"{counts[k]} {k}{'s' if counts[k] != 1 else ''}" for k in keys)


class _DialogOff:
    """Switch the importer's options dialog off, restoring the user's setting."""

    def __enter__(self):
        import FreeCAD as App
        self.pref = App.ParamGet(_DRAFT_PREFS)
        self.had = "dxfShowDialog" in self.pref.GetBools()
        self.value = self.pref.GetBool("dxfShowDialog", True)
        self.pref.SetBool("dxfShowDialog", False)
        return self

    def __exit__(self, *exc):
        if self.had:
            self.pref.SetBool("dxfShowDialog", self.value)
        else:
            self.pref.RemBool("dxfShowDialog")
        return False


def _handle_import_dxf(
    filepath: str,
    mode: str = "shapes",
    body_name: str = "",
    plane: str = "XY",
    label: str = "",
) -> ToolResult:
    """Import a DXF file into the active document."""
    from ..core.active_document import refresh_gui_for_document
    from .freecad_tools import _get_object, _suggest_similar, _with_undo

    path = os.path.abspath(os.path.expanduser(filepath))
    if not os.path.isfile(path):
        return ToolResult(success=False, output="", error=f"DXF file not found: {path}")
    if mode not in ("shapes", "sketch"):
        return ToolResult(success=False, output="",
                          error=f"mode must be 'shapes' or 'sketch', not {mode!r}")
    plane = (plane or "XY").upper()
    if plane not in ("XY", "XZ", "YZ"):
        return ToolResult(success=False, output="",
                          error=f"plane must be XY, XZ or YZ, not {plane!r}")
    if body_name and mode != "sketch":
        return ToolResult(success=False, output="",
                          error="body_name needs mode='sketch': a Body holds sketches, "
                                "not imported shapes")

    def do(doc):
        body = None
        if body_name:
            body = _get_object(doc, body_name)
            if body is None:
                hint = _suggest_similar(doc, body_name, "Body")
                return ToolResult(success=False, output="", error=f"Body '{body_name}' not found.{hint}")

        before = {o.Name for o in doc.Objects}
        import importDXF
        try:
            with _DialogOff():
                importDXF.insert(path, doc.Name)
        finally:
            refresh_gui_for_document(doc)  # the importer activates its target
        doc.recompute()

        new = [o for o in doc.Objects if o.Name not in before]
        shapes = [o for o in new
                  if o.isDerivedFrom("Part::Feature") and not o.Shape.isNull()
                  and o.Shape.Edges]
        if not shapes:
            return ToolResult(success=False, output="",
                              error=f"No geometry imported from '{os.path.basename(path)}' "
                                    "(empty drawing, or only entities the importer skips: "
                                    "text, dimensions, hatches)")
        edges = [e for o in shapes for e in o.Shape.Edges]
        box = shapes[0].Shape.BoundBox
        for o in shapes[1:]:
            box.add(o.Shape.BoundBox)
        size = f"{box.XLength:g} x {box.YLength:g} mm"
        summary = f"Imported '{os.path.basename(path)}': {_summary(edges)} ({size})"

        if mode == "shapes":
            return ToolResult(
                success=True,
                output=f"{summary}, as {len(shapes)} shape object(s) in '{doc.Label}'.",
                data={"objects": [o.Name for o in shapes], "document": doc.Name,
                      "edges": len(edges), "size": [box.XLength, box.YLength]},
            )

        import Draft
        sketch = Draft.make_sketch(shapes, autoconstraints=True)
        if label:
            sketch.Label = label
        for o in reversed(new):  # the shapes, Draft layers, helper points
            if o.Name != sketch.Name and doc.getObject(o.Name) is not None:
                try:
                    doc.removeObject(o.Name)
                except Exception:
                    pass
        where = f"'{doc.Label}'"
        if body is not None:
            body.addObject(sketch)
            origin_plane = next(f for f in body.Origin.OriginFeatures
                                if f.Role == f"{plane}_Plane")
            if hasattr(sketch, "AttachmentSupport"):
                sketch.AttachmentSupport = [(origin_plane, "")]
            else:  # FreeCAD 1.0
                sketch.Support = [(origin_plane, "")]
            sketch.MapMode = "FlatFace"
            where = f"body '{body.Label}' on its {plane} plane"
        doc.recompute()
        return ToolResult(
            success=True,
            output=(f"{summary}, as sketch '{sketch.Name}' ({len(sketch.Geometry)} "
                    f"geometries, {sketch.ConstraintCount} constraints) in {where}."),
            data={"name": sketch.Name, "label": sketch.Label, "document": doc.Name,
                  "edges": len(edges), "size": [box.XLength, box.YLength]},
        )

    return _with_undo("Import DXF", do)


IMPORT_DXF = ToolDefinition(
    name="import_dxf",
    description=(
        "Import a DXF drawing into the active document with FreeCAD's DXF importer. "
        "mode='shapes' (default) adds the drawing as shape objects; mode='sketch' turns "
        "it into one sketch, placed in a Body on its XY/XZ/YZ plane when body_name is "
        "given, ready for pad_sketch, pocket_sketch or create_hole. The result lists "
        "what was imported and the drawing's size: check them against the drawing. "
        "The active document stays the same."
    ),
    category="modeling",
    parameters=[
        ToolParam("filepath", "string", "Path of the .dxf file"),
        ToolParam("mode", "string", "Import as shape objects or as one sketch",
                  required=False, default="shapes", enum=["shapes", "sketch"]),
        ToolParam("body_name", "string", "Body to put the sketch in (mode='sketch' only)",
                  required=False, default=""),
        ToolParam("plane", "string", "Origin plane of the Body for the sketch",
                  required=False, default="XY", enum=["XY", "XZ", "YZ"]),
        ToolParam("label", "string", "Label for the sketch (mode='sketch')",
                  required=False, default=""),
    ],
    handler=_handle_import_dxf,
)

IMPORT_TOOLS = [IMPORT_DXF]
