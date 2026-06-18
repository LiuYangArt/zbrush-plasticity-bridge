# Rust Import GoZ Plan

## Goal

Replace the slow Python/ShellExecute Plasticity import path with a synchronous Rust DLL call from ZBrush.

The target product behavior remains one-shot transfer:

- no live link
- no persistent Connect state
- each Import/Send operation opens its own Plasticity WebSocket connection

## Current State

`Import From Plasticity` currently launches a Python helper through `[ShellExecute]`:

1. Python connects to Plasticity.
2. Python lists visible objects.
3. Python refacets only the first mesh object.
4. Python writes one `.GoZ`, one `.ztn`, and one-line `GoZ_ObjectList.txt`.
5. ZScript imports the written GoZ file as a Tool/SubTool.

This works, but `[ShellExecute]` adds about five seconds of fixed delay in ZBrush 2022.

`Send To Plasticity` already uses Rust DLL + `[FileExecute]`, which avoids that delay.

## UI Direction

Do not require a persistent `Connect` button. Blender needs `Connect` because its add-on has live link and a long-lived handler. This bridge is one-shot.

Current palette shape:

```text
Quality
Import From Plasticity
Send To Plasticity
Open Log
```

The old diagnostic buttons (`Import Written GoZ`, `Debug * Ping`) were useful during `[FileExecute]` bring-up but should not remain in the normal ZPlugin UI. A future diagnostic can be added as a single explicit `Check Bridge` action if needed. Import and Send should directly connect, do work, and close.

## Rust Import Responsibility

Add DLL export:

```text
pzb_import_from_plasticity
```

Input text format:

```text
<bridge_dir>|<server>|<quality>
```

Rust does:

1. connect to Plasticity
2. handshake
3. `LIST_VISIBLE_1`, fallback to `LIST_ALL_1`
4. select mesh objects: solid and sheet
5. `REFACET_SOME_1` for all visible mesh object ids
6. convert Plasticity Z-up to ZBrush GoZ coordinates
7. write one `.GoZ` and `.ztn` per mesh
8. write multi-line `GoZ_ObjectList.txt`
9. write `GoB_variables.zvr`
10. write `bridge_metadata.json`, `bridge.log`, and `results/import_from_plasticity_native.json`

ZScript remains responsible for ZBrush-owned operations:

1. call `[FileExecute]`
2. if result is positive, run `PZBImportGoZ`
3. ZBrush imports every line in `GoZ_ObjectList.txt` as SubTools

## Multi Object Behavior

First Rust version imports all visible Plasticity mesh objects as separate SubTools.

Object identity and naming:

```text
SubTool display name: <Plasticity object name sanitized for ZBrush>
GoZ file stem / SubTool display name: PZB_<stable id>_<sanitized display name>
```

Rules:

- Do not use Plasticity/ZBrush visible names as identity; both apps allow duplicate names.
- ZBrush displays the GoZ file stem in the SubTool list. Because GoZ files in one directory cannot have duplicate names, the first stable implementation keeps `PZB_<stable_id>_` in the stem/display name.
- Replace `.` and Windows path-invalid characters with `_` for ZBrush display names. ZBrush treats dots like extension separators in manual rename flows and may truncate names such as `aaaa.001` to `aaaa`.
- Store identity in metadata: `stable_id`, `version_id`, sanitized display name, original Plasticity name, GoZ path, and import order. Exact duplicate UI names are deferred until a ZScript post-import rename path is validated.

GoZ files stay under:

```text
%PUBLIC%/Pixologic/GoZProjects/Default/
```

The object list contains one base path per line.

## Folder / Incremental Update Scope

SubTool folder creation has now been validated in ZBrush 2022 as a separate step.

Validated behavior:

- ZScript still calls the official `Tool:SubTool:New Folder` button.
- That button always opens ZBrush's folder title dialog; no direct ZScript folder-name parameter has been found.
- The Rust DLL export `pzb_prepare_text_dialog` works around the dialog by preparing the title, waiting for the ZBrush-owned popup, filling `Plasticity`, and confirming it.
- Manual validation: clicking `Create Plasticity Folder` creates a SubTool folder named `Plasticity` without user input.

Current scope remains conservative:

1. keep the folder creation path as a temporary explicit test button
2. next validate whether newly imported GoZ SubTools land inside the current/new folder
3. only then fold folder creation into `PZBImportGoZ`

True incremental update is still later. It needs per-object metadata and a reliable way to map Plasticity stable ids to existing ZBrush SubTools.

## Direct Mesh Construction

Rust DLL should not try to directly construct a ZBrush SubTool mesh.

`[FileExecute]` gives ZScript a synchronous native call, not access to ZBrush internal mesh APIs. The stable path is:

```text
Rust writes GoZ -> ZScript calls Tool:Import
```

OBJ remains possible, but GoZ is preferred for multi-object import and existing ZBrush import behavior.

## Verification

Minimum automated checks:

```powershell
cargo build --release --manifest-path native/zbrush_bridge_dll/Cargo.toml
.\.venv\Scripts\python -m compileall -q src
.\.venv\Scripts\python -m unittest discover -s tests -v
.\.venv\Scripts\python -m plasticity_zbrush_bridge install-zplugin
```

Manual checks:

1. reload `PlasticityZBrushBridge.txt` in ZBrush 2022
2. click `Import From Plasticity`
3. confirm `results/import_from_plasticity_native.json`
4. confirm multi-line `%PUBLIC%/Pixologic/GoZBrush/GoZ_ObjectList.txt` when Plasticity has multiple visible mesh objects
5. confirm ZBrush imports them as SubTools