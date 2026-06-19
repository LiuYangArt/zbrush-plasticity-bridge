---
name: zbrush-rust-dll
description: Use when adding, changing, debugging, or installing native Rust DLL routines called from ZBrush ZScript `[FileExecute]`, especially for replacing slow `[ShellExecute]` helper paths, validating exported symbols, or managing ZBrush plugin resource DLL placement.
---

# ZBrush Rust DLL

Use this with `skills/zbrush-zscript-ui` when a ZScript button or routine changes.

## Workflow

1. Confirm the operation is performance-sensitive. If it is launched through `[ShellExecute]`, expect a fixed ZBrush 2022 delay of about 5 seconds.
2. Prefer Rust DLL + `[FileExecute]` for fast synchronous native work. Do not switch to a Rust exe if the caller would still be `[ShellExecute]`.
3. Keep ZBrush-owned operations in ZScript. Example: current Tool/SubTool OBJ export still belongs in ZScript; the DLL processes the exported file.
4. Build the DLL from `native/zbrush_bridge_dll`.
5. Install the DLL into the ZBrush plugin resource folder, not the runtime bridge folder:
   `ZBRUSH_ZSTARTUP\ZPlugs64\PlasticityZBrushBridge\PlasticityZBrushBridge.dll`
6. Keep runtime files in `%PUBLIC%/Documents/ZBrushData2022/ZPluginData/PlasticityZBrushBridge`: OBJ, metadata, logs, results.
7. Verify the installed DLL export table contains the requested routine before asking for ZBrush testing.

## ABI Pattern

Export routines with the ZBrush-compatible signature:

```rust
#[no_mangle]
pub extern "C" fn routine_name(
    optional_text_input: *const c_char,
    optional_number_input: c_double,
    input_memory_block: *mut c_char,
    output_memory_block: *mut c_char,
) -> c_float
```

Return positive values for success and negative values for failure. Write detailed error/result files because ZBrush only sees a numeric result.

## ZScript Call Pattern

```zscript
[VarSet,result,[FileExecute,rustDllPath,"routine_name",textInput,0]]
[If,result > 0,
    [Note,"Native routine ok",,2]
,
    [Note,"Native routine failed. Check bridge.log/results.",,3]
]
```

## Validation

Run:

```powershell
cargo build --release --manifest-path native/zbrush_bridge_dll/Cargo.toml
.\.venv\Scripts\python -m compileall -q src
.\.venv\Scripts\python -m unittest discover -s tests -v
.\.venv\Scripts\python -m plasticity_zbrush_bridge install-zplugin
```

Then verify:

- Installed plugin text points `rustDllPath` to `ZBRUSH_ZSTARTUP/ZPlugs64/PlasticityZBrushBridge/PlasticityZBrushBridge.dll`.
- Installed DLL exports the expected routine name.
- ZBrush reloads the `.txt` plugin source and the button reports a positive result.

## Known Pitfalls

- ZBrush locks loaded DLLs. If copying over the installed DLL fails, close ZBrush or install before reload.
- A stale DLL causes ZBrush “routine not found” even when the source Rust crate exports the function.
- `%PUBLIC%/Documents/ZBrushData2022/ZPluginData/PlasticityZBrushBridge` is for runtime artifacts, not plugin DLLs.
- `[FileExecute]` is synchronous; long mesh processing will still block ZBrush for real work time.
