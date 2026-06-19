from __future__ import annotations

import filecmp
import json
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from .goz_paths import default_goz_paths, goz_path_text
from .paths import default_bridge_dir_for_zplugs64, ensure_bridge_dir

DEFAULT_ZBRUSH_ZPLUGS64_DIR = Path("C:/Program Files/Pixologic/ZBrush 2022/ZStartup/ZPlugs64")
PLUGIN_NAME = "PlasticityZBrushBridge"
RUST_DLL_NAME = f"{PLUGIN_NAME}.dll"
DEFAULT_RUST_DLL_PATH = f"{PLUGIN_NAME}\\{RUST_DLL_NAME}"
LEGACY_RUST_DLL_PATH = f"ZBRUSH_ZSTARTUP\\ZPlugs64\\{PLUGIN_NAME}\\{RUST_DLL_NAME}"


@dataclass
class ZPluginInstallResult:
    plugin_source_path: str
    config_path: str
    helper_python: str
    helper_launcher: str
    import_script_path: str


def install_zplugin(
    zplugs64_dir: Path | None = None,
    bridge_dir: Path | None = None,
    python_exe: Path | None = None,
    server: str = "localhost:8980",
) -> ZPluginInstallResult:
    target_dir = zplugs64_dir or DEFAULT_ZBRUSH_ZPLUGS64_DIR
    if not target_dir.exists():
        raise FileNotFoundError(f"ZBrush ZPlugs64 directory not found: {target_dir}")

    project_zbrush_dir = Path(__file__).resolve().parents[2] / "zbrush"
    source = project_zbrush_dir / f"{PLUGIN_NAME}.txt"
    if not source.exists():
        raise FileNotFoundError(f"ZPlugin source not found: {source}")

    _archive_legacy_plugin_files(target_dir)

    bridge = ensure_bridge_dir(bridge_dir or default_bridge_dir_for_zplugs64(target_dir))
    helper = python_exe or Path(sys.executable)
    launcher = bridge / "bridge_helper.cmd"
    invocation_log = bridge / "bridge_helper_invocations.log"
    launcher.write_text(
        f'@echo off\r\n'
        f'echo %DATE% %TIME% cwd=%CD% args=%*>> "{invocation_log}"\r\n'
        f'start "" /B "{helper}" -m plasticity_zbrush_bridge %* 1>> "{bridge / "bridge_helper_stdout.log"}" 2>> "{bridge / "bridge_helper_stderr.log"}"\r\n'
        f'exit /b 0\r\n',
        encoding="utf-8",
    )

    _install_rust_dll(project_zbrush_dir, target_dir)
    rust_dll_path = DEFAULT_RUST_DLL_PATH
    import_script = _install_import_script(project_zbrush_dir, bridge, rust_dll_path)

    target = target_dir / f"{PLUGIN_NAME}.txt"
    plugin_text = _replace_zscript_placeholders(source.read_text(encoding="utf-8"), bridge, rust_dll_path)
    plugin_text = plugin_text.replace(
        r"C:\Users\Public\Documents\ZBrushData2022\ZPluginData\PlasticityZBrushBridge\bridge_helper.cmd",
        str(launcher),
    )
    plugin_text = plugin_text.replace(
        r"C:\Users\Public\Documents\ZBrushData2022\ZPluginData\PlasticityZBrushBridge\PlasticityZBrushBridge_Import.txt",
        str(import_script),
    )
    plugin_text = plugin_text.replace('[VarDef,server,"localhost:8980"]', f'[VarDef,server,"{server}"]')
    target.write_text(plugin_text, encoding="utf-8")

    commands_dir = bridge / "commands"
    commands_dir.mkdir(parents=True, exist_ok=True)
    for stale_command in commands_dir.glob("*.cmd"):
        stale_command.unlink()
    _write_open_log_wrapper(commands_dir, bridge)
    (bridge / "results").mkdir(parents=True, exist_ok=True)
    config = {
        "helper_python": str(helper),
        "helper_launcher": str(launcher),
        "helper_module": "plasticity_zbrush_bridge",
        "server": server,
        "bridge_dir": str(bridge),
        "plugin_source_path": str(target),
        "import_script_path": str(import_script),
    }
    config_path = bridge / "plugin_config.json"
    config_path.write_text(json.dumps(config, indent=2), encoding="utf-8")
    return ZPluginInstallResult(str(target), str(config_path), str(helper), str(launcher), str(import_script))


def _replace_bridge_placeholders(text: str, bridge: Path) -> str:
    return text.replace(
        r"C:\Users\Public\Documents\ZBrushData2022\ZPluginData\PlasticityZBrushBridge",
        str(bridge),
    )


def _replace_zscript_placeholders(text: str, bridge: Path, rust_dll_path: str) -> str:
    text = _replace_bridge_placeholders(text, bridge)
    text = _replace_goz_path_placeholders(text)
    return text.replace(LEGACY_RUST_DLL_PATH, rust_dll_path).replace(DEFAULT_RUST_DLL_PATH, rust_dll_path)


def _replace_goz_path_placeholders(text: str) -> str:
    paths = default_goz_paths()
    replacements = {
        "C:\\Users\\Public\\Pixologic\\GoZProjects\\Default\\": goz_path_text(paths.project_dir, trailing_slash=True),
        "C:\\Users\\Public\\Pixologic\\GoZBrush\\": goz_path_text(paths.gozbrush_dir, trailing_slash=True),
    }
    for old, new in replacements.items():
        text = text.replace(old, new)
    return text


def _install_rust_dll(project_zbrush_dir: Path, zplugs64_dir: Path) -> Path | None:
    crate_dir = project_zbrush_dir.parent / "native" / "zbrush_bridge_dll"
    dll_name = RUST_DLL_NAME
    release_dll = crate_dir / "target" / "release" / dll_name
    if not release_dll.exists() and (crate_dir / "Cargo.toml").exists():
        subprocess.run(["cargo", "build", "--release"], cwd=crate_dir, check=True)
    if not release_dll.exists():
        return None
    plugin_resources = zplugs64_dir / PLUGIN_NAME
    plugin_resources.mkdir(parents=True, exist_ok=True)
    target = plugin_resources / dll_name
    try:
        shutil.copy2(release_dll, target)
        return target
    except PermissionError as error:
        if target.exists() and filecmp.cmp(release_dll, target, shallow=False):
            return target
        raise RuntimeError(
            f"Failed to install Rust DLL because ZBrush is using a different target DLL: {target}. "
            "Close ZBrush, then rerun install-zplugin."
        ) from error


def _write_open_log_wrapper(commands_dir: Path, bridge: Path) -> None:
    path = commands_dir / "open_log.cmd"
    log_path = bridge / "bridge.log"
    path.write_text(
        f'@echo off\r\n'
        f'start "" notepad.exe "{log_path}"\r\n',
        encoding="utf-8",
    )


def _install_import_script(project_zbrush_dir: Path, bridge: Path, rust_dll_path: str) -> Path:
    txt = project_zbrush_dir / "PlasticityZBrushBridge_Import.txt"
    zsc = project_zbrush_dir / "PlasticityZBrushBridge_Import.zsc"
    source = txt if txt.exists() else zsc
    if not source.exists():
        raise FileNotFoundError(f"ZBrush import script source not found: {source}")
    target = bridge / source.name
    script_text = _replace_zscript_placeholders(source.read_text(encoding="utf-8"), bridge, rust_dll_path)
    target.write_text(script_text, encoding="utf-8")
    return target


def _archive_legacy_plugin_files(target_dir: Path) -> None:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    for name in ("ZBrushPlasticityBridge.txt", "PlasticityZBrushBridge.zsc"):
        path = target_dir / name
        if path.exists():
            path.rename(target_dir / f"{path.name}.bak-{stamp}")


def install_result_json(result: ZPluginInstallResult) -> str:
    return json.dumps(asdict(result), indent=2)
