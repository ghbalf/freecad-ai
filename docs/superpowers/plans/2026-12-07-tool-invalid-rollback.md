# Roll back modeling steps that leave objects Invalid (#174) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `_with_undo()` undoes a step, and reports it as a failure, when the handler returns `success=False` or the step newly leaves an object `Invalid`.

**Architecture:** One change in `_with_undo()` (`freecad_ai/tools/freecad_tools.py`): take a set of already-`Invalid`/`Touched` object names before the handler runs; after `recompute()`, abort on handler failure or on any other object now `Invalid`, reporting each one's `getStatusString()`. All 38 `_with_undo` callers (36 in `freecad_tools.py`, 2 in `parameter_tools.py`) get it for free.

**Tech Stack:** Python 3.11, FreeCAD document API (`openTransaction`/`commitTransaction`/`abortTransaction`, `obj.State`, `obj.getStatusString()`), pytest.

**Spec:** `docs/superpowers/specs/2026-12-07-tool-invalid-rollback-design.md`

## Global Constraints

- The trigger is the `Invalid` entry in `obj.State` only. No null/invalid-shape checks.
- Objects whose `State` contains `Invalid` or `Touched` before the handler runs are never blamed.
- Error text per object: `"<Label> is invalid: <getStatusString()>"`, followed by a note that the step was undone.
- Handler `success=False` → abort + recompute, and return the handler's own result unchanged.
- Tools that work today must behave the same: the success path still commits and returns the handler's result object unchanged.
- Run tests with `env PYTHONPATH= .venv/bin/pytest …` and `--ignore=tests/unit/test_document_attach.py`.

## Review Focus

1. A pre-existing `Touched` object that goes `Invalid` during *our* recompute must not roll back the step. Covered by `test_preexisting_touched_object_is_not_blamed`.
2. Cascades (a Sketch goes Invalid, then the Pad on it goes Invalid too) must name every new Invalid object, not just the first. Covered by `test_reports_every_new_invalid_object`.
3. `getStatusString()` raising or missing (old/scripted objects) must not crash the tool. Fall back to `"Invalid"`. Covered by `test_status_string_failure_falls_back`.
4. A handler that raises must keep today's exception path (abort, error = `str(e)`). Covered by `test_handler_exception_path_unchanged`.
5. A handler that deletes an object present in the baseline must not crash the after-walk. Covered by `test_deleted_object_is_fine`.

---

### Task 1: Rollback logic in `_with_undo()`

**Files:**
- Modify: `freecad_ai/tools/freecad_tools.py` (`_with_undo`, near the top of the module)
- Test (create): `tests/unit/test_with_undo_rollback.py`

**Interfaces:**
- Produces: `_with_undo(label: str, func) -> ToolResult`, same signature as today. New private helper `_invalid_names(doc, skip: set[str]) -> list[obj]` and `_baseline_names(doc) -> set[str]` (the names are the implementer's call; keep them module-private).

- [ ] **Step 1: Write the failing tests** in `tests/unit/test_with_undo_rollback.py`.

Fakes: `FakeObj(name, label, state=["Up-to-date"], status="Valid")` with `.Name`, `.Label`, `.State`, `getStatusString()`. `FakeDoc(objects, on_recompute=None)` records calls in `doc.calls` (`"open"`, `"commit"`, `"abort"`, `"recompute"`), and `recompute()` runs `on_recompute(doc)` if given (so a test can flip states the way FreeCAD would). Patch `freecad_ai.core.active_document.get_synced_active_document` to return the fake doc (`_with_undo` imports it inside the function).

```python
def test_success_commits_and_returns_handler_result(...):
    # handler adds a healthy object; result object identity preserved
    assert r is handler_result and doc.calls[-1] == "commit" and "abort" not in doc.calls

def test_handler_failure_rolls_back(...):
    # handler adds obj then returns ToolResult(success=False, output="", error="bad radius")
    assert r.error == "bad radius" and "abort" in doc.calls and "commit" not in doc.calls

def test_new_invalid_object_rolls_back_with_reason(...):
    # handler adds Sketch; on_recompute sets its State ["Touched","Invalid"],
    # status "No planar face in AttachEngine3D::calculateAttachedPlacement()!"
    assert not r.success and "abort" in doc.calls
    assert "Sketch is invalid: No planar face in AttachEngine3D" in r.error
    assert "undone" in r.error

def test_previously_healthy_object_now_invalid_rolls_back(...)

def test_preexisting_invalid_object_is_not_blamed(...)   # Invalid before → commit
def test_preexisting_touched_object_is_not_blamed(...)   # Touched before, Invalid after → commit
def test_reports_every_new_invalid_object(...)           # Sketch + Pad both named in r.error
def test_status_string_failure_falls_back(...)           # getStatusString raises → "Pad is invalid: Invalid"
def test_handler_exception_path_unchanged(...)           # raises ValueError("x") → r.error == "x", abort
def test_deleted_object_is_fine(...)                     # handler removes a baseline object → commit, no crash
```

- [ ] **Step 2: Run to verify they fail**

Run: `env PYTHONPATH= .venv/bin/pytest tests/unit/test_with_undo_rollback.py -v`
Expected: the success, exception, deleted-object and pre-existing tests PASS (today's behaviour). The handler-failure, new-invalid, previously-healthy, every-new and status-fallback tests FAIL (commit instead of abort).

- [ ] **Step 3: Implement in `_with_undo()`**

Baseline before `openTransaction`: names whose `State` contains `"Invalid"` or `"Touched"` (wrap each `State` read in try/except, treating an error as "skip"). After `func(doc)` and `doc.recompute()`:
- `getattr(result, "success", True) is False` → abort path, return `result`.
- else collect objects not in the baseline whose `State` contains `"Invalid"` → if any: abort path, return `ToolResult(success=False, output="", error=...)`. The error is the per-object lines joined by `"\n"`, plus a final line: `"The step was undone; the document is as it was before this call."`
- else commit, return `result`.
Factor the existing abort+recompute (exceptions swallowed) into one local helper shared by all three abort paths.

- [ ] **Step 4: Run to verify they pass**

Run: `env PYTHONPATH= .venv/bin/pytest tests/unit/test_with_undo_rollback.py -v`
Expected: 10 passed.

- [ ] **Step 5: Run the full unit suite**

Run: `env PYTHONPATH= .venv/bin/pytest -q tests/unit --ignore=tests/unit/test_document_attach.py`
Expected: all pass, 10 more tests than on master. If a test that fakes a doc for `_with_undo` now fails because its fake lacks `.Objects`/`.State`, give that fake an `Objects = []`; don't weaken the guard.

- [ ] **Step 6: Commit**

```bash
git add freecad_ai/tools/freecad_tools.py tests/unit/test_with_undo_rollback.py
git commit -m "fix(tools): roll back steps that leave objects Invalid (#174)"
```

### Task 2: Real-FreeCAD regression test and CHANGELOG

**Files:**
- Test (create): `tests/integration/test_with_undo_rollback_integration.py`
- Modify: `CHANGELOG.md` (`## [Unreleased]` → `### Fixed`; create the heading if absent, after `### Changed`)

**Interfaces:**
- Consumes: `_with_undo` from Task 1; the `run_freecad_script` fixture (`tests/integration/conftest.py`), which provides `doc` and a `results` dict.

- [ ] **Step 1: Write the integration tests** (`pytestmark = pytest.mark.integration`)

```python
def test_pad_without_profile_is_rolled_back(run_freecad_script):
    # script: create Body; r = _with_undo("Pad", lambda d: (add PartDesign::Pad "Pad" to body, ToolResult(True, "ok"))[-1])
    # results["data"] = {"success": r.success, "error": r.error, "pad_exists": doc.getObject("Pad") is not None}
    assert not d["success"] and "No object linked" in d["error"] and d["pad_exists"] is False

def test_sketch_attached_to_own_body_is_rolled_back(run_freecad_script):
    # #168's cycle: body + AdditiveBox, recompute; then _with_undo adds Sketch to body,
    # AttachmentSupport=[(body,"")], MapMode="FlatFace"
    assert not d["success"] and "No planar face" in d["error"] and d["sketch_exists"] is False

def test_healthy_box_still_commits(run_freecad_script):
    # _handle_create_primitive(shape_type="box", label="B", length=10, width=10, height=10)
    assert d["success"] and d["exists"]
```

- [ ] **Step 2: Run against the default FreeCAD**

Run: `env PYTHONPATH= .venv/bin/pytest -m integration tests/integration/test_with_undo_rollback_integration.py -v`
Expected: 3 passed. (Before Task 1 they'd fail; this is the regression proof on real FreeCAD.)

- [ ] **Step 3: Add the CHANGELOG entry** under Unreleased → Fixed, saying: modeling tools that leave a feature in FreeCAD's `Invalid` state (a cycle like #168, or a Pad with no profile), or whose handler reports a failure, now undo the step and return FreeCAD's own reason on that step, instead of reporting success and leaving the broken feature for the next step to trip over. Objects that were already broken or pending a recompute are never blamed. Close with `(#174)`.

- [ ] **Step 4: Run the whole integration file plus the existing PartDesign integration tests**

Run: `env PYTHONPATH= .venv/bin/pytest -m integration tests/integration -q`
Expected: all pass. The existing workflows (enclosure, pocket, sketch attachment) prove that healthy multi-step builds don't trip the guard.

- [ ] **Step 5: Commit**

```bash
git add tests/integration/test_with_undo_rollback_integration.py CHANGELOG.md
git commit -m "test(tools): real-FreeCAD regression for the #174 rollback"
```
