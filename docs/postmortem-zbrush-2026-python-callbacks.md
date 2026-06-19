# ZBrush 2026 Python UI callback postmortem

## Symptoms

- ZBrush 2026 restarted and displayed `ZPlugin:Plasticity Bridge 2026`.
- Every button appeared clickable, but clicking did nothing.
- `bridge.log` only showed repeated `python2026 ui installed`; no `open_log start` or operation start line appeared.

## Root cause

The plugin was originally loaded as a standalone `*.py` via `ZBRUSH_PLUGIN_PATH`. ZBrush executed the file and kept the interface items, but the Python callback objects were not reliable after startup. The UI could survive while the callable references behind `add_button(...)` no longer fired.

## Fix

Use the official startup path for persistent Python plugins:

1. Install both `init.py` and `plasticity_zbrush_bridge_2026.py` into the 2026 Python plugin directory.
2. Add that directory to user `PYTHONPATH`.
3. Remove the same directory from user `ZBRUSH_PLUGIN_PATH` to avoid double loading.
4. Let `init.py` import or reload `plasticity_zbrush_bridge_2026`.
5. Store button and slider handlers in a stable module object before registering UI controls.

## Verification

- `python -m compileall -q src zbrush2026_python`
- `python -m unittest discover -s tests -v`
- `python -m plasticity_zbrush_bridge install-zplugin-2026-python`
- Real ZBrush 2026 restart: panel appears, `Open Log` opens Notepad, and `bridge.log` gets `python2026 open_log start`.

## Regression guard

- Installer tests assert `init.py` is copied.
- Installer tests assert `PYTHONPATH` contains the plugin directory.
- Installer tests assert the plugin directory is removed from `ZBRUSH_PLUGIN_PATH`.
- Manual smoke test starts with `Open Log`, because it proves the Python callback itself is alive before testing Plasticity or GoZ work.