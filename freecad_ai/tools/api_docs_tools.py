"""search_freecad_api: look up FreeCAD's own Python API for this install.

The model writes raw FreeCAD Python for workbenches the structured tools do
not cover. This tool returns the exact signature and docstring from the
sources shipped with the running FreeCAD, so the model does not have to rely
on stale training data (Arch moved to Mod/BIM in FreeCAD 1.x).
"""

from .registry import ToolParam, ToolDefinition, ToolResult


def _handle_search_freecad_api(query: str, module: str = "",
                               limit: int = 10) -> ToolResult:
    from ..utils import api_docs

    roots = api_docs.resolve_module_roots()
    if not roots:
        return ToolResult(
            success=False,
            output="",
            error=(
                "FreeCAD API sources were not found. This tool must run inside "
                "FreeCAD with the bundled workbench sources available."
            ),
        )

    entries = api_docs.get_index(roots)
    hits = api_docs.search(entries, query, module=module or None, limit=limit)
    if not hits:
        available = ", ".join(sorted(roots))
        return ToolResult(
            success=True,
            output=(
                f"No API match for {query!r} in {available}.\n"
                "Try a shorter name (e.g. makeWindowPreset, Wall, BBox) or "
                "drop the module filter."
            ),
            data={"count": 0, "modules": sorted(roots)},
        )

    return ToolResult(
        success=True,
        output=api_docs.format_entries(hits),
        data={"count": len(hits)},
    )


SEARCH_FREECAD_API = ToolDefinition(
    name="search_freecad_api",
    description=(
        "Search the FreeCAD Python API sources shipped with the running "
        "install for a function or class signature and docstring. Use it "
        "before writing raw Python for a workbench without dedicated tools "
        "(Arch/BIM, Draft, FEM, ...), so the code matches this FreeCAD version."
    ),
    category="query",
    parameters=[
        ToolParam(
            "query",
            "string",
            "Function or class name to look up, e.g. makeWindowPreset or Wall",
        ),
        ToolParam(
            "module",
            "string",
            "Optional module filter: BIM, Part, PartDesign, Sketcher, Draft",
            required=False,
            default="",
        ),
        ToolParam(
            "limit",
            "integer",
            "Maximum number of results",
            required=False,
            default=10,
        ),
    ],
    handler=_handle_search_freecad_api,
)
