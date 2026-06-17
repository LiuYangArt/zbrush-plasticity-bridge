from __future__ import annotations

import json
import sys
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from .paths import ensure_bridge_dir

DEFAULT_ZBRUSH_ZPLUGS64_DIR = Path("C:/Program Files/Pixologic/ZBrush 2022/ZStartup/ZPlugs64")


@dataclass
class ZPluginInstallResult:
    plugin_source_path: str
    config_path: str
    helper_python: str
    helper_launcher: str


def install_zplugin(
    zplugs64_dir: Path | None = None,
    bridge_dir: Path | None = None,
    python_exe: Path | None = None,
    server: str = "localhost:8980",
) -> ZPluginInstallResult:
    target_dir = zplugs64_dir or DEFAULT_ZBRUSH_ZPLUGS64_DIR
    if not target_dir.exists():
        raise FileNotFoundError(f"ZBrush ZPlugs64 directory not found: {target_dir}")

    source = Path(__file__).resolve().parents[2] / "zbrush" / "PlasticityZBrushBridge.txt"
    if not source.exists():
        raise FileNotFoundError(f"ZPlugin source not found: {source}")

    _archive_legacy_plugin_files(target_dir)

    bridge = ensure_bridge_dir(bridge_dir)
    helper = python_exe or Path(sys.executable)
    launcher = bridge / "bridge_helper.cmd"
    launcher.write_text(f'@echo off\r\n"{helper}" -m plasticity_zbrush_bridge %*\r\n', encoding="utf-8")

    target = target_dir / "PlasticityZBrushBridge.txt"
    plugin_text = source.read_text(encoding="utf-8").replace(
        "C:\\Users\\Public\\Documents\\PlasticityZBrushBridge\\bridge_helper.cmd",
        str(launcher),
    )
    plugin_text = plugin_text.replace('[VarDef,server,"localhost:8980"]', f'[VarDef,server,"{server}"]')
    target.write_text(plugin_text, encoding="utf-8")

    (bridge / "commands").mkdir(parents=True, exist_ok=True)
    (bridge / "results").mkdir(parents=True, exist_ok=True)
    config = {
        "helper_python": str(helper),
        "helper_launcher": str(launcher),
        "helper_module": "plasticity_zbrush_bridge",
        "server": server,
        "bridge_dir": str(bridge),
        "plugin_source_path": str(target),
    }
    config_path = bridge / "plugin_config.json"
    config_path.write_text(json.dumps(config, indent=2), encoding="utf-8")
    return ZPluginInstallResult(str(target), str(config_path), str(helper), str(launcher))


def _archive_legacy_plugin_files(target_dir: Path) -> None:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    for name in ("ZBrushPlasticityBridge.txt", "PlasticityZBrushBridge.zsc"):
        path = target_dir / name
        if path.exists():
            path.rename(target_dir / f"{path.name}.bak-{stamp}")


def install_result_json(result: ZPluginInstallResult) -> str:
    return json.dumps(asdict(result), indent=2)
