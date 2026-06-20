---
name: zbrush-release-package
description: Package this project's compiled ZBrush release from the ZBrush 2022 ZPlugs64 folder. Use when preparing a distributable PlasticityZBrushBridge release package after manually compiling .zsc files in ZBrush 2022.
---

# ZBrush Release Package

## Workflow

1. Ensure ZBrush 2022 has compiled both required scripts:
   - `C:\Program Files\Pixologic\ZBrush 2022\ZStartup\ZPlugs64\PlasticityZBrushBridge.zsc`
   - `C:\Program Files\Pixologic\ZBrush 2022\ZStartup\ZPlugs64\PlasticityZBrushBridge\PlasticityZBrushBridge_Import.zsc`
2. Run:

```powershell
.\.venv\Scripts\python -m plasticity_zbrush_bridge package-release
```

3. Read the printed JSON. The `package_dir` contains the release contents to distribute.

## Output

Default output root:

```text
F:\CodeProjects\zbrush-plasticity-bridge\.dist\releases
```

Each package folder contains only the minimum user distribution files:

```text
PlasticityZBrushBridge.zsc
PlasticityZBrushBridge\PlasticityZBrushBridge.dll
PlasticityZBrushBridge\PlasticityZBrushBridge_Import.zsc
release_manifest.json
```

Do not distribute `.txt` ZScript source files. The package command intentionally excludes:

```text
PlasticityZBrushBridge.txt
PlasticityZBrushBridge\PlasticityZBrushBridge_Import.txt
```

## Options

Use a fixed output name when needed:

```powershell
.\.venv\Scripts\python -m plasticity_zbrush_bridge package-release --package-name PlasticityZBrushBridge-test
```

Use another source ZPlugs64 folder only when testing:

```powershell
.\.venv\Scripts\python -m plasticity_zbrush_bridge package-release --zplugs64-dir "C:\Program Files\Pixologic\ZBrush 2022\ZStartup\ZPlugs64"
```

## Failure Rule

If any compiled `.zsc` or DLL is missing, stop and tell the user to compile in ZBrush 2022 first. Do not silently fall back to `.txt` source files.