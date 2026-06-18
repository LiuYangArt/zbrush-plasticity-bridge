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
