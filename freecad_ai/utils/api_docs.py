"""Offline search over the Python API sources shipped with FreeCAD.

The agent writes raw FreeCAD Python for workbenches the structured tools do
not cover (Arch/BIM, Draft, FEM, ...). Training data is stale — in FreeCAD
1.1.4 the Arch module lives in ``Mod/BIM`` — so this module indexes the
sources of the running install and returns the exact signature and docstring
for the version that is actually loaded.

The sources sit inside the AppImage mount (``/tmp/.mount_*``) and differ per
run, so the index is built on first use and cached for the process lifetime.
"""

from __future__ import annotations

import ast
import logging
import os
import re
from dataclasses import dataclass

log = logging.getLogger(__name__)

# Workbenches the model most often needs to script by hand.
DEFAULT_MODULES = ("BIM", "Part", "PartDesign", "Sketcher", "Draft")

# A generated or vendored file larger than this is almost never API surface;
# skip it rather than pay the parse cost.
_MAX_FILE_BYTES = 2_000_000

_DOC_EXCERPT_CHARS = 300


@dataclass(frozen=True)
class ApiEntry:
    """One documented Python function or class from a module source."""

    module: str
    name: str
    signature: str
    doc: str
    path: str
    lineno: int


def resolve_module_roots() -> dict[str, str]:
    """Map module name -> source directory for the running FreeCAD.

    Returns an empty dict when no FreeCAD install is importable (the unit
    tests run outside FreeCAD and pass explicit roots instead).
    """
    mod_dir = _freecad_mod_dir()
    if not mod_dir:
        return {}
    roots = {}
    for name in DEFAULT_MODULES:
        path = os.path.join(mod_dir, name)
        if os.path.isdir(path):
            roots[name] = path
    return roots


def _freecad_mod_dir() -> str:
    # In FreeCAD 1.x ``Arch`` resolves to the BIM workbench module, whose
    # path gives us the sibling Mod directory for every bundled workbench.
    try:
        import Arch  # noqa: F401

        return os.path.dirname(os.path.dirname(Arch.__file__))
    except Exception:
        pass
    try:
        import FreeCAD

        return os.path.join(os.path.dirname(FreeCAD.getResourceDir()), "Mod")
    except Exception:
        return ""


def build_index(roots: dict[str, str]) -> list[ApiEntry]:
    """Parse every ``.py`` under ``roots`` into :class:`ApiEntry` records."""
    entries: list[ApiEntry] = []
    for module, root in roots.items():
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(
                d for d in dirnames if not d.startswith((".", "__"))
            )
            for filename in sorted(filenames):
                if filename.endswith(".py"):
                    entries.extend(
                        _parse_file(module, os.path.join(dirpath, filename))
                    )
    return entries


def _parse_file(module: str, path: str) -> list[ApiEntry]:
    try:
        if os.path.getsize(path) > _MAX_FILE_BYTES:
            log.warning("skipping oversized API source %s", path)
            return []
        with open(path, encoding="utf-8", errors="replace") as handle:
            source = handle.read()
        tree = ast.parse(source, filename=path)
    except OSError as exc:
        log.warning("cannot read API source %s: %s", path, exc)
        return []
    except SyntaxError as exc:
        log.warning("skipping unparseable API source %s: %s", path, exc)
        return []

    entries: list[ApiEntry] = []
    for node in tree.body:
        entries.extend(_walk_node(module, path, node, prefix=""))
    return entries


def _walk_node(module: str, path: str, node: ast.AST, prefix: str) -> list[ApiEntry]:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        name = prefix + node.name
        return [
            ApiEntry(
                module=module,
                name=name,
                signature=_signature(node),
                doc=ast.get_docstring(node) or "",
                path=path,
                lineno=node.lineno,
            )
        ]
    if isinstance(node, ast.ClassDef):
        name = prefix + node.name
        entries = [
            ApiEntry(
                module=module,
                name=name,
                signature="",
                doc=ast.get_docstring(node) or "",
                path=path,
                lineno=node.lineno,
            )
        ]
        for child in node.body:
            entries.extend(_walk_node(module, path, child, prefix=name + "."))
        return entries
    return []


def _signature(node: ast.AST) -> str:
    args = node.args
    positional = list(getattr(args, "posonlyargs", [])) + list(args.args)
    defaults = [None] * (len(positional) - len(args.defaults)) + list(args.defaults)
    parts = [_format_arg(arg, default) for arg, default in zip(positional, defaults)]
    if args.vararg:
        parts.append("*" + args.vararg.arg)
    elif args.kwonlyargs:
        parts.append("*")
    for arg, default in zip(args.kwonlyargs, args.kw_defaults):
        parts.append(_format_arg(arg, default))
    if args.kwarg:
        parts.append("**" + args.kwarg.arg)
    return "(" + ", ".join(parts) + ")"


def _format_arg(arg: ast.arg, default: ast.AST | None) -> str:
    text = arg.arg
    if default is not None:
        try:
            text += "=" + ast.unparse(default)
        except Exception:  # pragma: no cover - ast.unparse is robust
            text += "=..."
    return text


def search(
    entries: list[ApiEntry],
    query: str,
    module: str | None = None,
    limit: int = 10,
) -> list[ApiEntry]:
    """Return the best entries for ``query``, best first."""
    tokens = _tokenize(query)
    if not tokens:
        return []
    scored = []
    for entry in entries:
        if module and entry.module.lower() != module.lower():
            continue
        score = _score(entry, tokens)
        if score > 0:
            scored.append((score, entry))
    scored.sort(key=lambda item: (-item[0], item[1].module, item[1].name))
    return [entry for _, entry in scored[:limit]]


def _tokenize(query: str) -> list[str]:
    tokens: list[str] = []
    for word in re.split(r"[^A-Za-z0-9]+", query):
        if not word:
            continue
        tokens.append(word.lower())
        # Split camelCase and snake_case so ``makeWindowPreset`` also matches
        # ``make`` / ``window`` / ``preset``.
        for part in re.findall(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[0-9]+", word):
            tokens.append(part.lower())
    return tokens


def _score(entry: ApiEntry, tokens: list[str]) -> int:
    name = entry.name.lower()
    leaf = name.rsplit(".", 1)[-1]
    doc = entry.doc.lower()
    module = entry.module.lower()
    score = 0
    for token in tokens:
        if leaf == token:
            score += 100
        elif leaf.startswith(token):
            score += 40
        elif token in leaf:
            score += 25
        if token in module:
            score += 5
        if token in doc:
            score += 3
    return score


_INDEX_CACHE: dict[tuple, list[ApiEntry]] = {}


def get_index(roots: dict[str, str] | None = None) -> list[ApiEntry]:
    """Return the cached index for ``roots``, building it on first use."""
    roots = roots if roots is not None else resolve_module_roots()
    key = tuple(sorted(roots.items()))
    if key not in _INDEX_CACHE:
        _INDEX_CACHE[key] = build_index(roots)
    return _INDEX_CACHE[key]


def format_entries(entries: list[ApiEntry]) -> str:
    """Render entries as compact text for the model."""
    if not entries:
        return "No matching API found."
    lines = []
    for entry in entries:
        header = entry.module + "." + entry.name
        if entry.signature:
            header += entry.signature
        lines.append(header)
        if entry.doc:
            doc = " ".join(entry.doc.strip().split())
            lines.append("  " + doc[:_DOC_EXCERPT_CHARS])
        lines.append(f"  # {os.path.basename(entry.path)}:{entry.lineno}")
        lines.append("")
    return "\n".join(lines).rstrip()
