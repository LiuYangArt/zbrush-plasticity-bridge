# ZBrush 2026 Python Bridge

This is the experimental ZBrush 2026 Python sidecar plugin. It does not replace the existing ZBrush 2022 ZScript plugin.

Install:

```powershell
.\.venv\Scripts\python -m plasticity_zbrush_bridge install-zplugin-2026-python
```

Installed files:

```text
init.py
plasticity_zbrush_bridge_2026.py
plasticity_zbrush_bridge_2026_config.json
PlasticityZBrushBridge\PlasticityZBrushBridge.dll
```

Runtime artifacts stay under the configured bridge directory, with 2026-specific results:

```text
results\import_from_plasticity_2026.json
results\reimport_active_2026.json
results\send_to_plasticity_2026.json
```

Loading notes:

- ZBrush 2026 loads `init.py` from directories in `PYTHONPATH`.
- Do not load this plugin through `ZBRUSH_PLUGIN_PATH`; a standalone `*.py` can create UI but lose live callbacks after startup.
- Use `Open Log` first when verifying a new install; it should append `python2026 open_log start`.

Known live-ZBrush checks:

1. Confirm ZBrush 2026 auto-loads the panel from the Python plugin directory.
2. Confirm button callbacks write `python2026 ... start` lines to `bridge.log`.
3. Confirm multi-GoZ import works inside a Python button callback.
4. Confirm `Tool:SubTool:Delete` confirmation accepts `press_key("3", ...)`.