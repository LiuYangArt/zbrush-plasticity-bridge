# ZBrush SubTool folder dialog workaround

## Symptom

`Tool:SubTool:New Folder` can create a SubTool folder, but ZBrush 2022 always opens `Please enter Folder title` and waits for manual confirmation.

## Root cause

The ZScript button path exposes the official folder creation command, but not a stable parameter for the folder name. ZFileUtils references are useful as a pattern (`RenameSetNext` before pressing a UI button), not because its disk `MakeFolder` API creates SubTool folders.

## Fix

Added Rust DLL export `pzb_prepare_text_dialog`:

1. ZScript calls it with `Plasticity` before pressing `Tool:SubTool:New Folder`.
2. Rust waits for the ZBrush-owned title popup.
3. Rust fills the edit control through clipboard paste, then confirms via OK/IDOK/Enter.

## Verification

Manual ZBrush 2022 test: `Create Plasticity Folder` creates a `Plasticity` SubTool folder without user input.

## Next check

Validate whether GoZ imports after folder creation are inserted into that folder. If yes, move this routine into `PZBImportGoZ`; if not, find the minimal ZScript command sequence for moving imported SubTools into the folder.

## 2026-06-18 Import abort after first object

### Symptom

After the first Plasticity object is imported, ZBrush stops with `Ambiguous input` at `pzbMoveFound`, so only one object appears.

### Root cause

`PZBMoveActiveIntoPlasticity` reused `pzbMoveFound` as both routine output and caller-side state. ZScript 2022 can parse that unqualified routine variable ambiguously inside nested `[If]` checks.

### Fix

Use a formal routine output `pzbMoveResult` and a separate caller variable `pzbMoveIntoResult`. This keeps the move result explicit across `[RoutineCall]` and avoids reading the ambiguous symbol directly.

### Verification

Run compile, unit tests, and reinstall the source plugin. Final confirmation still requires ZBrush reload and multi-object import retest.
