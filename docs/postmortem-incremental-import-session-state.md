# Postmortem: Incremental Import Skipped After ZBrush Restart

## Symptom

After restarting ZBrush and clicking `Import From Plasticity`, the plugin reported:

```text
No changed Plasticity meshes
```

No Plasticity SubTools were imported, even though Plasticity still had visible mesh objects.

## Root Cause

The incremental import diff used persisted `bridge_metadata.json` as the only source of prior import state.

After ZBrush restarts, the ZBrush scene may no longer contain the previously imported Plasticity SubTools, but the runtime metadata still contains matching `stable_id` and `version_id` values. Rust therefore classified every Plasticity object as `unchanged` and wrote an empty `GoZ_ObjectList.txt`.

## Fix

ZScript now checks whether the current ZBrush scene has any SubTool in the `Plasticity` folder and passes that flag to `pzb_import_from_plasticity`.

Rust now ignores previous import metadata and forces a full import when ZBrush reports no Plasticity SubTools in the active scene.

## Verification

Run:

```powershell
cargo test --manifest-path native/zbrush_bridge_dll/Cargo.toml
cargo build --release --manifest-path native/zbrush_bridge_dll/Cargo.toml
.\.venv\Scripts\python -m compileall -q src
.\.venv\Scripts\python -m unittest discover -s tests -v
.\.venv\Scripts\python -m plasticity_zbrush_bridge install-zplugin
```

Manual check:

1. Restart ZBrush 2022.
2. Reload `C:\Program Files\Pixologic\ZBrush 2022\ZStartup\ZPlugs64\PlasticityZBrushBridge.txt`.
3. Click `Import From Plasticity` in a scene without Plasticity SubTools.
4. Confirm Rust log contains `import forcing full import because ZBrush scene has no Plasticity SubTools`.
5. Confirm Plasticity meshes import as SubTools.
## Follow-up: changed objects duplicated as new SubTools

### Symptom

Second import skipped unchanged objects, but a changed Plasticity object appeared twice in the Plasticity folder.

### Root Cause

The incremental diff filtered GoZ output correctly, but ZBrush `Tool:Import` inserts imported GoZ as a new SubTool. Without deleting the old changed SubTool, changed objects accumulate duplicates.

### Fix

The bridge now records ZBrush `SubToolGetID` for each imported Plasticity stable ID. On later imports, Rust writes delete actions for changed/deleted old SubTool IDs; ZScript imports new GoZ, then deletes the old IDs. If older metadata has no SubTool IDs, the next import does a one-time full refresh and removes the previously existing Plasticity SubTools after new ones import.

## Follow-up: only the first object imported from a fresh ZBrush scene

### Symptom

In a new ZBrush file with no `Plasticity` folder, Plasticity had four visible objects, Rust wrote four GoZ items and `GoZ_ObjectList.txt` had four lines, but ZBrush imported only the first object.

### Root Cause

The ZScript GoZ import loop advanced `objectMemIndex` by the return value of `MemReadString`. In ZBrush 2022 that value does not reliably position the next read after CR/LF, so the next iteration can start on a newline and stop the loop after the first import.

### Fix

The ZScript importer now advances by `[StrLength,objectLineStr]` and explicitly skips CR/LF bytes before reading the next object path. The legacy import script source uses the same line-reading logic, and installer/CLI defaults now prefer the `.txt` source over stale compiled `.zsc`.

### Verification

Run:

```powershell
.\.venv\Scripts\python -m compileall -q src
.\.venv\Scripts\python -m unittest discover -s tests -v
cargo test --manifest-path native/zbrush_bridge_dll/Cargo.toml
.\.venv\Scripts\python -m plasticity_zbrush_bridge install-zplugin
```

Manual check: reload the installed `PlasticityZBrushBridge.txt`, import from a fresh ZBrush scene, and confirm every line in `GoZ_ObjectList.txt` becomes a SubTool.

## Follow-up: ZBrush scene state must drive missing-object reimport

### Symptom

If ZBrush imported only one Plasticity object, or the user manually deleted one Plasticity SubTool, later imports could treat metadata as authoritative and skip missing objects.

### Root Cause

The incremental plan compared Plasticity objects against persisted `bridge_metadata.json`, not against the actual current ZBrush SubTool set. Metadata can contain objects that no longer exist in the open ZBrush document.

### Fix

ZScript now scans current SubTools for `PZB_` stable IDs and passes that list to Rust. Rust filters previous metadata through the current ZBrush stable IDs before building the incremental plan, so any Plasticity object missing from ZBrush becomes `added` and is reimported.

Also, import no longer creates/moves objects into the `Plasticity` folder during the GoZ loop, because `New Folder` can interrupt the remaining ZScript loop in a fresh scene.
## Follow-up: button callback import loop stops after first object

### Symptom

Fresh ZBrush document still imported only one Plasticity object and did not create the `Plasticity` folder, while Rust output and `GoZ_ObjectList.txt` contained all objects.

### Root Cause

Running the multi-object `Tool:Import` loop directly inside the ZPlugin button callback is not reliable in ZBrush 2022. The callback can stop after the first import before folder grouping runs. GoB avoids this by loading a separate top-level import ZScript.

### Fix

`Import From Plasticity` now only asks Rust to write GoZ files, then loads `PlasticityZBrushBridge_Import.txt` as a separate top-level script. The standalone script imports every object, records SubTool IDs, then scans `PZB_` SubTools and moves them into the `Plasticity` folder. The installer now writes both the installed import script path and its installed DLL path.

### Verification

Run:

```powershell
.\.venv\Scripts\python -m compileall -q src
.\.venv\Scripts\python -m unittest discover -s tests -v
.\.venv\Scripts\python -m plasticity_zbrush_bridge install-zplugin
```

Manual check: reload `C:\Program Files\Pixologic\ZBrush 2022\ZStartup\ZPlugs64\PlasticityZBrushBridge.txt`, import from a fresh ZBrush scene, and confirm all `GoZ_ObjectList.txt` entries become SubTools inside `Plasticity`.

## Follow-up: stable-ID delete actions replace volatile SubTool IDs

### Symptom

On incremental import, changed Plasticity objects were imported again instead of replacing the old ZBrush SubTool. If an object was deleted in Plasticity, the matching ZBrush SubTool could remain.

### Root Cause

Rust wrote `import_subtool_actions.txt` with recorded ZBrush `SubToolGetID` values. ZScript then used `SubToolLocate` to delete those IDs before importing replacements. In practice those recorded SubTool IDs are not a reliable deletion key across ZBrush folder and GoZ import operations, while the SubTool names already carry the stable Plasticity identity as `PZB_<stable_id>_...`.

### Fix

Rust now writes `delete_stable_ids` actions for changed and deleted Plasticity stable IDs. ZScript scans current SubTools by the `PZB_<stable_id>_` prefix and deletes every matching old SubTool before loading the replacement GoZ list. This handles both changed objects and objects deleted in Plasticity, including any duplicates left by earlier failed replacement attempts.

### Verification

Run:

```powershell
cargo test --manifest-path native/zbrush_bridge_dll/Cargo.toml
cargo build --release --manifest-path native/zbrush_bridge_dll/Cargo.toml
.\.venv\Scripts\python -m compileall -q src
.\.venv\Scripts\python -m unittest discover -s tests -v
.\.venv\Scripts\python -m plasticity_zbrush_bridge install-zplugin
```

Manual check: reload `C:\Program Files\Pixologic\ZBrush 2022\ZStartup\ZPlugs64\PlasticityZBrushBridge.txt`, change one Plasticity object and delete one Plasticity object, then import. The changed object should have one ZBrush SubTool, and the deleted object should be gone.


## Follow-up: delete actions can stall inside the ZPlugin button callback

### Symptom

Second import flickered between two SubTools and never reached the replacement import script. The Rust log ended after writing the incremental GoZ object list, with no later `main_before_zscript_load` trace.

### Root Cause

The ZPlugin button callback still executed changed/deleted SubTool removal before loading the standalone import script. ZBrush 2022 can fail to reduce the SubTool count while this callback is deleting and scanning SubTools, so the loop keeps selecting the same remaining SubTools and never reaches `ZScript:Load`.

### Fix

The button callback no longer deletes SubTools. It only calls Rust, reads the action mode, and loads `PlasticityZBrushBridge_Import.txt` whenever there are imports or delete actions. The standalone import script now applies `delete_old_plasticity` / `delete_stable_ids` before GoZ import, logs every delete match, and exits a delete loop if `SubToolGetCount` does not decrease.

### Verification

Run:

```powershell
cargo test --manifest-path native/zbrush_bridge_dll/Cargo.toml
cargo build --release --manifest-path native/zbrush_bridge_dll/Cargo.toml
.\.venv\Scripts\python -m compileall -q src
.\.venv\Scripts\python -m unittest discover -s tests -v
.\.venv\Scripts\python -m plasticity_zbrush_bridge install-zplugin
```

Manual check: reload `C:\Program Files\Pixologic\ZBrush 2022\ZStartup\ZPlugs64\PlasticityZBrushBridge.txt`, then run an incremental import with changed and deleted Plasticity objects. The log should contain `main_before_zscript_load`, `delete_actions`, and `delete_stable` traces before import traces.

## Follow-up: ZBrush delete confirmation was not accepted

### Symptom

Incremental import produced the correct Rust plan, but changed or deleted Plasticity objects still remained as old ZBrush SubTools. `bridge.log` showed `delete_stable_failed_no_count_change` after matching the expected `PZB_<stable_id>_` SubTool.

### Root Cause

`Tool:SubTool:Delete` opens a ZBrush confirmation dialog. The old ZScript used `[IKeyPress,13,[IPress,"Tool:SubTool:Delete"]]`, but Enter did not reliably accept the confirmation, so `SubToolGetCount` did not decrease.

### Fix

Use ZScript's native confirmation shortcut: `[IKeyPress,'3',[IPress,"Tool:SubTool:Delete"]]`. For this delete dialog, key `3` chooses `Always OK`, removing the dialog for the current ZBrush session and avoiding Ryan's Tools or Win32 dialog automation.

### Verification

Run:

```powershell
cargo fmt --manifest-path native/zbrush_bridge_dll/Cargo.toml --check
cargo test --manifest-path native/zbrush_bridge_dll/Cargo.toml
cargo build --release --manifest-path native/zbrush_bridge_dll/Cargo.toml
.\.venv\Scripts\python -m compileall -q src
.\.venv\Scripts\python -m unittest discover -s tests -v
.\.venv\Scripts\python -m plasticity_zbrush_bridge install-zplugin
```

Manual check: reload `C:\Program Files\Pixologic\ZBrush 2022\ZStartup\ZPlugs64\PlasticityZBrushBridge.txt`, change one Plasticity object and delete one Plasticity object, then import. The log should no longer contain `delete_stable_failed_no_count_change`, and stale SubTools should be gone.

## Follow-up: Delete-only Import Opened Empty GoZ ObjectList

### Symptom

After deleting one Plasticity object, ZBrush import showed `Unable To Open File C:/Users/Public/Pixologic/GoZBrush/GoZ_ObjectList`.

### Root Cause

Rust wrote an empty `GoZ_ObjectList.txt` when the incremental plan had `import_count = 0` and `deleted > 0`. ZScript still tried to load that object list, and ZBrush treated the empty GoZ list as an open-file failure.

### Fix

`pzb_import_from_plasticity` now writes `GoZ_ObjectList.txt` only when there are meshes to import. Delete-only plans remove the object list, while `import_subtool_actions.txt` still drives the ZBrush-side deletion.

### Verification

- `cargo fmt --manifest-path native/zbrush_bridge_dll/Cargo.toml --check`
- `cargo test --manifest-path native/zbrush_bridge_dll/Cargo.toml`
- `cargo build --release --manifest-path native/zbrush_bridge_dll/Cargo.toml`
- `python -m plasticity_zbrush_bridge install-zplugin`

