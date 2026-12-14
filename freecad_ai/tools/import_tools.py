"""import_file: bring a CAD, mesh or 2D drawing file into the active document (#184).

The counterpart of export_model. The importer is picked by file extension;
each choice was probed on FreeCAD 1.0.1, 1.1.4 and 26.3:

- STEP: ``Import.insert``, which keeps the file's names and assembly
  structure (``Part.insert`` flattens them).
- IGES, BREP: ``Part.insert`` (``Import.insert`` imports nothing from IGES,
  without an error).
- STL, OBJ: ``Mesh.insert``: a mesh, not a solid, and the result says so.
- DXF, SVG: Draft's ``importDXF`` / ``importSVG``. ``mode="sketch"`` turns
  the drawing into one sketch, optionally in a Body on an origin plane,
  ready for pad/pocket/create_hole.

What the tool adds over calling an importer:

- In the GUI the DXF importer opens a modal "DXF Import" options dialog,
  which would block the call until someone clicks it. Its ``dxfShowDialog``
  preference is switched off for the import and restored afterwards. No
  other importer opens a dialog.
- The DXF and SVG importers make their target document active; the tool
  puts back the one that was.
- The result says what arrived (solids and volume, mesh facets, or lines,
  circles, arcs …) and the overall size, so a dropped entity or a wrong
  scale is visible at once.
"""

import os

from .registry import ToolDefinition, ToolParam, ToolResult

_DRAFT_PREFS = "User parameter:BaseApp/Preferences/Mod/Draft"

# extension -> (module, function)
_IMPORTERS = {
    ".step": ("Import", "insert"), ".stp": ("Import", "insert"),
    ".iges": ("Part", "insert"), ".igs": ("Part", "insert"),
    ".brep": ("Part", "insert"), ".brp": ("Part", "insert"),
    ".stl": ("Mesh", "insert"), ".obj": ("Mesh", "insert"),
    ".dxf": ("importDXF", "insert"), ".svg": ("importSVG", "insert"),
}
_DRAWINGS = (".dxf", ".svg")
_FORMATS = "STEP, IGES, BREP, STL, OBJ, DXF, SVG"
# Objects an importer creates around the geometry (a STEP App::Part's origin).
_SCAFFOLD = ("App::Origin", "App::Line", "App::Plane", "App::Point")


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


def _count(kinds) -> str:
    counts = {}
    for k in kinds:
        counts[k] = counts.get(k, 0) + 1
    order = ["line", "circle", "arc", "ellipse", "elliptic arc", "spline"]
    keys = [k for k in order if k in counts] + sorted(k for k in counts if k not in order)
    return ", ".join(f"{counts[k]} {k}{'s' if counts[k] != 1 else ''}" for k in keys)


def _size(boxes, flat: bool) -> str:
    box = boxes[0]
    for b in boxes[1:]:
        box.add(b)
    # 0.01 mm: in the GUI a curved face's box can come out as 11.9985 for 12.
    dims = [box.XLength, box.YLength] + ([] if flat else [box.ZLength])
    return " x ".join(f"{round(v, 2):g}" for v in dims) + " mm"


class _DialogOff:
    """Switch the DXF importer's options dialog off, restoring the user's setting."""

    def __enter__(self):
        import FreeCAD as App
        self.pref = App.ParamGet(_DRAFT_PREFS)
        self.had = "dxfShowDialog" in self.pref.GetBools()
        self.value = self.pref.GetBool("dxfShowDialog", True)
        self.pref.SetBool("dxfShowDialog", False)
        return self

    def __exit__(self, *_exc):
        if self.had:
            self.pref.SetBool("dxfShowDialog", self.value)
        else:
            self.pref.RemBool("dxfShowDialog")
        return False


def _run_importer(ext, path, doc):
    import importlib
    from contextlib import nullcontext
    from ..core.active_document import refresh_gui_for_document
    module, func = _IMPORTERS[ext]
    insert = getattr(importlib.import_module(module), func)
    try:
        with _DialogOff() if ext == ".dxf" else nullcontext():
            insert(path, doc.Name)
    finally:
        refresh_gui_for_document(doc)  # DXF/SVG importers activate their target


def _handle_import_file(
    filepath: str,
    mode: str = "shapes",
    body_name: str = "",
    plane: str = "XY",
    label: str = "",
) -> ToolResult:
    """Import a file into the active document."""
    from .freecad_tools import _get_object, _suggest_similar, _with_undo

    path = os.path.abspath(os.path.expanduser(filepath))
    ext = os.path.splitext(path)[1].lower()
    if ext not in _IMPORTERS:
        hint = " (use open_document for .FCStd files)" if ext in (".fcstd", ".fcbak") else ""
        return ToolResult(success=False, output="",
                          error=f"Can't import '{ext or path}' files{hint}; "
                                f"supported: {_FORMATS}")
    if not os.path.isfile(path):
        return ToolResult(success=False, output="", error=f"File not found: {path}")
    if mode not in ("shapes", "sketch"):
        return ToolResult(success=False, output="",
                          error=f"mode must be 'shapes' or 'sketch', not {mode!r}")
    if mode == "sketch" and ext not in _DRAWINGS:
        return ToolResult(success=False, output="",
                          error="mode='sketch' is for 2D drawings (DXF, SVG), "
                                f"not {ext[1:].upper()}")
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
        _run_importer(ext, path, doc)
        doc.recompute()
        new = [o for o in doc.Objects if o.Name not in before]
        name = os.path.basename(path)

        meshes = [o for o in new if o.isDerivedFrom("Mesh::Feature")]
        shapes = [o for o in new if o.isDerivedFrom("Part::Feature")
                  and not o.Shape.isNull()]
        if not meshes and not any(o.Shape.Edges for o in shapes):
            return ToolResult(success=False, output="",
                              error=f"Nothing imported from '{name}' (an empty file, or "
                                    "only content the importer skips, such as text, "
                                    "dimensions or hatches in a drawing)")
        data = {"document": doc.Name}

        if ext in _DRAWINGS:
            edges = [e for o in shapes for e in o.Shape.Edges]
            summary = (f"Imported '{name}': {_count(_curve_kind(e) for e in edges)} "
                       f"({_size([o.Shape.BoundBox for o in shapes], flat=True)})")
            data["edges"] = len(edges)
            if mode == "sketch":
                return _as_sketch(doc, new, shapes, body, plane, label, summary, data)
            data["objects"] = [o.Name for o in shapes]
            return ToolResult(success=True, data=data, output=(
                f"{summary}, as {len(shapes)} shape object(s) in '{doc.Label}'."))

        if meshes:
            facets = sum(o.Mesh.CountFacets for o in meshes)
            data["objects"] = [o.Name for o in meshes]
            return ToolResult(success=True, data=data, output=(
                f"Imported '{name}': {len(meshes)} mesh object(s), {facets} facets "
                f"({_size([o.Mesh.BoundBox for o in meshes], flat=False)}) in '{doc.Label}'. "
                "A mesh is not a solid: PartDesign features and booleans need one, so "
                "import a STEP file instead if there is one."))

        import Part
        solids = [s for o in shapes for s in o.Shape.Solids]
        top = [o for o in new if o.TypeId not in _SCAFFOLD
               and o.getParentGeoFeatureGroup() is None]
        data["objects"] = [o.Name for o in top]
        data["solids"] = len(solids)
        if solids:
            what = (f"{len(solids)} solid{'s' if len(solids) != 1 else ''}, "
                    f"{sum(s.Volume for s in solids):.2f} mm³")
        else:
            faces = sum(len(o.Shape.Faces) for o in shapes)
            what = f"no solids, {faces} faces (surfaces only)"
        boxes = [Part.getShape(o).BoundBox for o in top]
        return ToolResult(success=True, data=data, output=(
            f"Imported '{name}': {what} ({_size(boxes, flat=False)}), "
            f"as {', '.join(repr(o.Label) for o in top)} in '{doc.Label}'."))

    return _with_undo("Import File", do)


def _as_sketch(doc, new, shapes, body, plane, label, summary, data):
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
    data.update(name=sketch.Name, label=sketch.Label)
    return ToolResult(success=True, data=data, output=(
        f"{summary}, as sketch '{sketch.Name}' ({len(sketch.Geometry)} geometries, "
        f"{sketch.ConstraintCount} constraints) in {where}."))


IMPORT_FILE = ToolDefinition(
    name="import_file",
    description=(
        "Import a file into the active document (the counterpart of export_model): "
        "STEP/IGES/BREP as solids, STL/OBJ as meshes, DXF/SVG drawings as 2D shapes. "
        "For a drawing, mode='sketch' makes one sketch from it, placed in a Body on its "
        "XY/XZ/YZ plane when body_name is given, ready for pad_sketch, pocket_sketch or "
        "create_hole. The result lists what was imported and its size: check them "
        "against the file. The active document stays the same. To open a .FCStd file, "
        "use open_document."
    ),
    category="file",
    parameters=[
        ToolParam("filepath", "string", f"Path of the file ({_FORMATS})"),
        ToolParam("mode", "string", "For DXF/SVG: import as shape objects or as one sketch",
                  required=False, default="shapes", enum=["shapes", "sketch"]),
        ToolParam("body_name", "string", "Body to put the sketch in (mode='sketch' only)",
                  required=False, default=""),
        ToolParam("plane", "string", "Origin plane of the Body for the sketch",
                  required=False, default="XY", enum=["XY", "XZ", "YZ"]),
        ToolParam("label", "string", "Label for the sketch (mode='sketch')",
                  required=False, default=""),
    ],
    handler=_handle_import_file,
)

IMPORT_TOOLS = [IMPORT_FILE]
