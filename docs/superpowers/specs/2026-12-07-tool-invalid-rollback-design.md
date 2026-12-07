# Modeling tools roll back steps that leave the document broken (#174)

**Status:** approved 2026-12-06 · small change

## Intent

When a modeling tool leaves the document broken, it must say so on the step that
broke it, and must not leave the half-built feature behind. Today `_with_undo()`
(`freecad_ai/tools/freecad_tools.py`, 38 handlers) commits unless the handler raises.
In #168 the cycle error only surfaced a step later, with no visible cause.

## Goals / non-goals

- Goal: a step that newly leaves an object `Invalid`, or whose handler returns
  `success=False`, is undone and reported as a failure, with FreeCAD's own reason.
- Non-goal: catching console-only errors that leave no object `Invalid` (none found).
- Anti-goal: any tool that works today behaving differently. Only results that
  are already broken change.

## Facts (probed on FreeCAD 1.0.1, 1.1.4 and 26.3, 2026-12-06)

- `App.Console` has no `AddObserver` in GUI or console mode, so console text
  can't be captured in-process.
- #168's cycle (a Sketch attached to its own Body) leaves the Sketch
  `['Touched', 'Invalid']`. A Pad with no profile leaves the Pad `['Touched', 'Invalid']`.
- `obj.getStatusString()` returns the reason (`No planar face in
  AttachEngine3D::calculateAttachedPlacement()!`, `No object linked`); a healthy
  object returns `Valid`.

## Approaches

- **A. Report and roll back** (chosen by the user): abort the transaction and
  return `success=False`, the same as when a handler raises today. The document
  stays clean and the model retries from a known state.
- B. Report and keep the feature: the model would have to clean up. Broken
  features pile up, as in #168.
- C. Warning only: safest, but models tend to read past warnings.

## Design

1. Before the handler runs, record the names of objects whose `State` already
   contains `Invalid` or `Touched`. They are never blamed on this step.
2. Run the handler, then `doc.recompute()`.
3. If the result has `success=False`: abort the transaction, recompute, and
   return the handler's result unchanged.
4. Otherwise, any object not in that set whose `State` contains `Invalid` →
   abort, recompute, and return `success=False` with
   `"<Label> is invalid: <getStatusString()>"` per object, plus a note that the
   step was undone.
5. Otherwise commit, as today.

## Calls made by the builder (Claude)

- The trigger is the `Invalid` state only. The sandbox's null-/invalid-shape
  checks need an allow-list against false positives, and a false positive costs
  far more here, because it undoes a good step.
- The cost is one pass over `obj.State` before and one after the step; shapes
  aren't scanned.
- Tests: failing-first unit tests with a fake doc (handler failure, a new
  Invalid object, a pre-existing Invalid object ignored, success); one real-
  FreeCAD integration test (Pad without a profile). CHANGELOG under Unreleased → Fixed.

## Revision after the final review (user decision 2026-12-07)

The review found that the strict rule refused steps that work today:
over-constrained sketches, and edits that break an existing downstream
object. The user chose **new objects only**:

- Rollback only when an object **created** by the step is Invalid. Exception:
  a new sketch whose `solve() < 0` (a constraint problem, which
  create_sketch/edit_sketch already report with 0-based numbers; FreeCAD's own
  message counts from 1). Probed: an over-constrained sketch is Invalid with
  `solve() == -2`.
- An **existing** object newly Invalid: commit, and append
  `Warning: this step left existing objects invalid:` plus one line per object.
  This covers the forced `delete_object`; the `allow_invalid` flag is gone.
- The baseline also excuses everything in `InListRecursive` of an
  Invalid/Touched object. FreeCAD marks only the edited object Touched.
- `UndoMode` 0 makes `abortTransaction` a no-op (1.0.1/1.1.4 console
  default). The step now runs with UndoMode 1 and restores it afterwards.
  Probed: the abort then removes the object, and restoring 0 leaves
  `UndoCount == 0`.
