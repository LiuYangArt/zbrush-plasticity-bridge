from __future__ import annotations

import ctypes
import json
import os
import re
import subprocess
import sys
import traceback
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from zbrush import commands as zbc

PLUGIN_ROOT = "ZPlugin"
PLUGIN_PALETTE = f"{PLUGIN_ROOT}:Plasticity Bridge 2026"
PLUGIN_MAIN = f"{PLUGIN_PALETTE}:Main"
PLUGIN_SETTINGS = f"{PLUGIN_PALETTE}:Settings"
CONFIG_NAME = "plasticity_zbrush_bridge_2026_config.json"
OWNED_PREFIX = "PZB_"
QUALITY_BY_INDEX = {
    1: "low",
    2: "medium",
    3: "normal",
    4: "high",
    5: "ultra",
    6: "extreme",
}
STABLE_ID_RE = re.compile(r"\bPZB_(\d+)_")
CALLBACK_STATE = sys.modules.setdefault(
    "_plasticity_zbrush_bridge_2026_callback_state",
    type(sys)("_plasticity_zbrush_bridge_2026_callback_state"),
)


@dataclass(frozen=True)
class BridgeConfig:
    bridge_dir: Path
    server: str
    rust_dll_path: Path
    quality: str = "normal"


def _default_bridge_dir() -> Path:
    public = Path(os.environ.get("PUBLIC", "C:/Users/Public"))
    return public / "Documents" / "ZBrushData2026" / "ZPluginData" / "PlasticityZBrushBridge"


def _default_rust_dll_path() -> Path:
    return Path(__file__).resolve().parent / "PlasticityZBrushBridge" / "PlasticityZBrushBridge.dll"


def _load_config() -> BridgeConfig:
    path = Path(__file__).with_name(CONFIG_NAME)
    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
    else:
        data = {}
    bridge_dir = Path(data.get("bridge_dir") or _default_bridge_dir())
    return BridgeConfig(
        bridge_dir=bridge_dir,
        server=data.get("server") or "localhost:8980",
        rust_dll_path=Path(data.get("rust_dll_path") or _default_rust_dll_path()),
        quality=data.get("quality") or "normal",
    )


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _log(config: BridgeConfig, message: str) -> None:
    config.bridge_dir.mkdir(parents=True, exist_ok=True)
    with (config.bridge_dir / "bridge.log").open("a", encoding="utf-8") as handle:
        handle.write(f"python2026 {message}\n")


def _run_button(operation: str, func: Callable[[BridgeConfig], str]) -> None:
    config = _load_config()
    try:
        _log(config, f"{operation} start")
        message = func(config)
        _log(config, f"{operation} ok {message}")
        zbc.message_ok(message)
    except Exception as error:
        traceback_text = traceback.format_exc()
        _log(config, f"{operation} failed {traceback_text}")
        _write_json(
            config.bridge_dir / "results" / f"{operation}_2026.json",
            {"ok": False, "operation": operation, "error": str(error), "traceback": traceback_text},
        )
        zbc.message_ok(f"Plasticity Bridge 2026 failed: {error}\nCheck bridge.log/results.")
        raise


class RustBridge:
    def __init__(self, config: BridgeConfig) -> None:
        if not config.rust_dll_path.exists():
            raise FileNotFoundError(f"Rust DLL not found: {config.rust_dll_path}")
        self._dll = ctypes.CDLL(str(config.rust_dll_path))

    def call(self, export_name: str, text: str) -> float:
        routine = getattr(self._dll, export_name)
        routine.argtypes = [ctypes.c_char_p, ctypes.c_double, ctypes.c_void_p, ctypes.c_void_p]
        routine.restype = ctypes.c_float
        result = float(routine(text.encode("utf-8"), 0.0, None, None))
        if result < 0:
            raise RuntimeError(f"{export_name} failed with result {result}")
        return result


def _goz_object_list_path() -> Path:
    public = Path(os.environ.get("PUBLIC", "C:/Users/Public"))
    return public / "Pixologic" / "GoZBrush" / "GoZ_ObjectList.txt"


def _read_goz_object_bases() -> list[Path]:
    path = _goz_object_list_path()
    if not path.exists():
        return []
    return [Path(line.strip()) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _object_goz_path(base: Path) -> Path:
    return base if base.suffix.lower() == ".goz" else Path(str(base) + ".GoZ")


def _active_subtool_name() -> str:
    title = zbc.get_title("Tool:ItemInfo")
    return title.strip().rstrip("*").strip()


def _stable_id_from_name(name: str) -> int | None:
    match = STABLE_ID_RE.search(name)
    return int(match.group(1)) if match else None


def _scan_plasticity_subtools() -> dict[int, list[int]]:
    active = zbc.get_active_subtool_index()
    found: dict[int, list[int]] = {}
    count = max(0, zbc.get_subtool_count())
    try:
        for index in range(count):
            zbc.select_subtool(index)
            stable_id = _stable_id_from_name(_active_subtool_name())
            if stable_id is not None:
                found.setdefault(stable_id, []).append(index)
    finally:
        if active >= 0:
            zbc.select_subtool(active)
    return found


def _delete_matching_subtools(predicate: Callable[[str], bool]) -> int:
    deleted = 0
    while True:
        match_index = -1
        count = max(0, zbc.get_subtool_count())
        for index in range(count):
            zbc.select_subtool(index)
            if predicate(_active_subtool_name()):
                match_index = index
                break
        if match_index < 0:
            return deleted
        before = zbc.get_subtool_count()
        zbc.select_subtool(match_index)
        zbc.press_key("3", lambda: zbc.press("Tool:SubTool:Delete"))
        after = zbc.get_subtool_count()
        if after >= before:
            raise RuntimeError(f"SubTool delete did not reduce count at index {match_index}")
        deleted += 1


def _load_import_action_ids(config: BridgeConfig) -> tuple[str, list[int]]:
    path = config.bridge_dir / "results" / "import_subtool_actions.txt"
    if not path.exists():
        return "none", []
    lines = [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not lines:
        return "none", []
    return lines[0], [int(value) for value in lines[1:] if value.isdigit()]


def _apply_import_delete_actions(config: BridgeConfig) -> int:
    mode, ids = _load_import_action_ids(config)
    if mode == "none":
        return 0
    if mode == "delete_old_plasticity":
        return _delete_matching_subtools(lambda name: OWNED_PREFIX in name)
    if mode == "delete_stable_ids":
        targets = set(ids)
        return _delete_matching_subtools(lambda name: (_stable_id_from_name(name) or 0) in targets)
    if mode == "delete_subtool_ids":
        deleted = 0
        for subtool_id in ids:
            index = zbc.locate_subtool(subtool_id)
            if index >= 0:
                deleted += _delete_matching_subtools(lambda _name, target=index: zbc.get_active_subtool_index() == target)
        return deleted
    raise RuntimeError(f"Unknown import action mode: {mode}")


def _insert_placeholder_if_needed() -> None:
    if zbc.get_subtool_id() == 0:
        return
    zbc.press("Tool:SubTool:Insert")
    zbc.press("PopUp:PolyMesh3D")


def _import_goz(goz_path: Path) -> None:
    if not goz_path.exists():
        raise FileNotFoundError(f"GoZ file not found: {goz_path}")
    _insert_placeholder_if_needed()
    zbc.set_next_filename(str(goz_path))
    zbc.press("Tool:Import")
    if zbc.get_subtool_id() == 0:
        zbc.canvas_click(10, 10, 10, 20)
        zbc.press("Transform:Edit")


def _active_mesh_summary(stable_id: int, name: str) -> dict[str, Any]:
    try:
        points = int(zbc.query_mesh3d(0)[0])
        faces = int(zbc.query_mesh3d(1)[0])
        bbox = list(zbc.query_mesh3d(2, None))
    except Exception as error:
        raise RuntimeError(f"Failed to query imported mesh stable_id={stable_id} name={name}") from error
    return {
        "stable_id": stable_id,
        "name": name,
        "subtool_index": zbc.get_active_subtool_index(),
        "subtool_id": zbc.get_subtool_id(),
        "points": points,
        "faces": faces,
        "bbox": bbox,
    }


def _record_imported_subtool(config: BridgeConfig, stable_id: int, subtool_id: int) -> None:
    RustBridge(config).call("pzb_record_imported_subtool", f"{config.bridge_dir}|{stable_id}|{subtool_id}")


def import_from_plasticity(config: BridgeConfig) -> str:
    existing = _scan_plasticity_subtools()
    stable_ids = ",".join(str(value) for value in sorted(existing))
    has_existing = "1" if existing else "0"
    RustBridge(config).call(
        "pzb_import_from_plasticity",
        f"{config.bridge_dir}|{config.server}|{config.quality}|{has_existing}|{stable_ids}",
    )
    deleted = _apply_import_delete_actions(config)
    imported = []
    for base in _read_goz_object_bases():
        goz_path = _object_goz_path(base)
        _import_goz(goz_path)
        name = goz_path.stem
        stable_id = _stable_id_from_name(name) or 0
        if stable_id:
            _record_imported_subtool(config, stable_id, zbc.get_subtool_id())
        imported.append(_active_mesh_summary(stable_id, name))
    _write_json(
        config.bridge_dir / "results" / "import_from_plasticity_2026.json",
        {"ok": True, "operation": "import_from_plasticity_2026", "deleted": deleted, "imported": imported},
    )
    return f"Imported {len(imported)} mesh(es), deleted {deleted}."


def reimport_active_from_plasticity(config: BridgeConfig) -> str:
    name = _active_subtool_name()
    stable_id = _stable_id_from_name(name)
    subtool_id = zbc.get_subtool_id()
    if not stable_id or not subtool_id:
        raise RuntimeError(f"Active SubTool is not a Plasticity import: {name}")
    RustBridge(config).call(
        "pzb_reimport_active_from_plasticity",
        f"{config.bridge_dir}|{config.server}|{config.quality}|{stable_id}|{subtool_id}",
    )
    deleted = _apply_import_delete_actions(config)
    imported = []
    for base in _read_goz_object_bases():
        goz_path = _object_goz_path(base)
        _import_goz(goz_path)
        imported.append(_active_mesh_summary(stable_id, goz_path.stem))
        _record_imported_subtool(config, stable_id, zbc.get_subtool_id())
    _write_json(
        config.bridge_dir / "results" / "reimport_active_2026.json",
        {"ok": True, "operation": "reimport_active_2026", "stable_id": stable_id, "deleted": deleted, "imported": imported},
    )
    return f"Reimported stable_id {stable_id}."


def send_to_plasticity(config: BridgeConfig) -> str:
    obj_path = config.bridge_dir / "zbrush_to_plasticity.obj"
    obj_path.parent.mkdir(parents=True, exist_ok=True)
    zbc.set_next_filename(str(obj_path))
    zbc.press("Tool:Export")
    RustBridge(config).call("pzb_send_to_plasticity", f"{config.bridge_dir}|{config.server}")
    _write_json(
        config.bridge_dir / "results" / "send_to_plasticity_2026.json",
        {"ok": True, "operation": "send_to_plasticity_2026", "obj_path": str(obj_path)},
    )
    return "Sent active SubTool to Plasticity."


def open_log(config: BridgeConfig) -> str:
    log_path = config.bridge_dir / "bridge.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.touch(exist_ok=True)
    subprocess.Popen(["notepad.exe", str(log_path)])
    return str(log_path)


def _quality_to_slider_value(quality: str) -> int:
    for index, label in QUALITY_BY_INDEX.items():
        if label == quality:
            return index
    return 3


def _quality_from_slider_value(value: float) -> str:
    return QUALITY_BY_INDEX.get(round(value), "normal")


def _on_quality_change(_sender: str, value: float) -> None:
    path = Path(__file__).with_name(CONFIG_NAME)
    config = _load_config()
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    data["quality"] = _quality_from_slider_value(value)
    data.setdefault("bridge_dir", str(config.bridge_dir))
    data.setdefault("server", config.server)
    data.setdefault("rust_dll_path", str(config.rust_dll_path))
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _on_button(sender: str) -> None:
    if sender.endswith("Import From Plasticity"):
        _run_button("import_from_plasticity", import_from_plasticity)
    elif sender.endswith("Reimport Active"):
        _run_button("reimport_active", reimport_active_from_plasticity)
    elif sender.endswith("Send To Plasticity"):
        _run_button("send_to_plasticity", send_to_plasticity)
    elif sender.endswith("Open Log"):
        _run_button("open_log", open_log)
    else:
        raise RuntimeError(f"Unhandled Plasticity Bridge 2026 button: {sender}")


def install_ui() -> None:
    config = _load_config()
    config.bridge_dir.mkdir(parents=True, exist_ok=True)
    (config.bridge_dir / "results").mkdir(parents=True, exist_ok=True)
    if zbc.exists(PLUGIN_PALETTE):
        zbc.close(PLUGIN_PALETTE)
    CALLBACK_STATE.on_button = _on_button
    CALLBACK_STATE.on_quality_change = _on_quality_change
    zbc.add_subpalette(PLUGIN_PALETTE, 0)
    zbc.add_subpalette(PLUGIN_MAIN, title_mode=2)
    zbc.add_button(f"{PLUGIN_MAIN}:Import From Plasticity", "Import visible Plasticity meshes into ZBrush.", CALLBACK_STATE.on_button, width=1.0)
    zbc.add_button(f"{PLUGIN_MAIN}:Reimport Active", "Replace the active imported Plasticity SubTool.", CALLBACK_STATE.on_button, width=1.0)
    zbc.add_button(f"{PLUGIN_MAIN}:Send To Plasticity", "Export active SubTool and send it to Plasticity.", CALLBACK_STATE.on_button, width=1.0)
    zbc.add_button(f"{PLUGIN_MAIN}:Open Log", "Open bridge.log.", CALLBACK_STATE.on_button, width=1.0)
    zbc.add_subpalette(PLUGIN_SETTINGS)
    zbc.add_slider(
        f"{PLUGIN_SETTINGS}:Quality",
        _quality_to_slider_value(config.quality),
        1,
        1,
        6,
        "1 low, 2 medium, 3 normal, 4 high, 5 ultra, 6 extreme",
        CALLBACK_STATE.on_quality_change,
        width=1.0,
    )
    _log(config, "ui installed callbacks retained")


install_ui()