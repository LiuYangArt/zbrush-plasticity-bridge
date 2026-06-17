---
name: zbrush-zscript-ui
description: Use when editing or debugging this project's ZBrush 2022 ZScript/ZPlugin UI, including IButton/ISlider/ISwitch layout, control overlap, .txt reload workflow, .zsc installation behavior, or ZPlugin palette rendering issues.
---

# ZBrush ZScript UI

Use this before changing `zbrush/PlasticityZBrushBridge.txt` or related ZPlugin install/reload code.

## Workflow

1. Read `../../docs/zscript-ui-guidelines.md`.
2. Check the official ZScript command reference before changing UI command signatures.
3. Make the smallest ZScript change that fixes the layout or behavior.
4. Prefer `.txt` source install/reload for iteration; do not invent a `.zsc` precompile step.
5. Run the project verification commands from the guidelines.
6. If the issue required more than one debug pass, update the matching postmortem or add a new one.

## Project rules to preserve

- Target ZBrush 2022 only.
- Use `[PD]` after each top-level palette control.
- Use explicit no-op callbacks for optional slider/switch handlers.
- Keep `IEnable` after control definitions.
- Keep Plasticity server default as `localhost:8980` unless the user changes it.
