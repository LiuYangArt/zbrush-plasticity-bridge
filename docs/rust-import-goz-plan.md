# Rust Import GoZ Plan

## Goal

Replace the slow Python/ShellExecute Plasticity import path with a synchronous Rust DLL call from ZBrush.

The target product behavior remains one-shot transfer:

- no live link
- no persistent Connect state
- each Import/Send operation opens its own Plasticity WebSocket connection

## Current State

`Import From Plasticity` now uses Rust DLL + `[FileExecute]`:

1. Rust connects to Plasticity.
2. Rust lists visible mesh objects.
3. Rust refacets all visible mesh objects.
4. Rust writes one `.GoZ` / `.ztn` pair per object and a multi-line `GoZ_ObjectList.txt`.
5. ZScript imports every listed GoZ file as SubTools.
6. ZScript keeps imported SubTools in the `Plasticity` SubTool folder.

This removes the old Python `[ShellExecute]` import delay and supports multi-object import.

`Send To Plasticity` also uses Rust DLL + `[FileExecute]`.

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

SubTool folder handling is now integrated into the import path.

Validated behavior:

- ZScript still calls the official `Tool:SubTool:New Folder` button when no `Plasticity` folder is reachable.
- That button always opens ZBrush's folder title dialog; no direct ZScript folder-name parameter has been found.
- The Rust DLL export `pzb_prepare_text_dialog` prepares the title, waits for the ZBrush-owned popup, fills `Plasticity`, and confirms it.
- After each GoZ import, ZScript moves the active imported SubTool into the `Plasticity` folder if needed.
- If the pre-import active SubTool was not already in `Plasticity`, ZScript moves it back out after import.
- Manual validation: multi-object import succeeded with imported SubTools grouped under `Plasticity`.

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
5. confirm ZBrush imports them as SubTools under the `Plasticity` folder
6. confirm the original active non-Plasticity SubTool is moved back out of the folder