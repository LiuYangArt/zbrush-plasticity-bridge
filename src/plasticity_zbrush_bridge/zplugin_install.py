from __future__ import annotations

import filecmp
import json
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from .paths import ensure_bridge_dir

DEFAULT_ZBRUSH_ZPLUGS64_DIR = Path("C:/Program Files/Pixologic/ZBrush 2022/ZStartup/ZPlugs64")
PLUGIN_NAME = "PlasticityZBrushBridge"
RUST_DLL_NAME = f"{PLUGIN_NAME}.dll"
DEFAULT_RUST_DLL_PATH = f"C:\\Users\\Public\\Documents\\PlasticityZBrushBridge\\{RUST_DLL_NAME}"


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

    bridge = ensure_bridge_dir(bridge_dir)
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

    import_script = _install_import_script(project_zbrush_dir, bridge)
    rust_dll = _install_rust_dll(project_zbrush_dir, target_dir)

    target = target_dir / f"{PLUGIN_NAME}.txt"
    plugin_text = source.read_text(encoding="utf-8").replace(
        "C:\\Users\\Public\\Documents\\PlasticityZBrushBridge\\bridge_helper.cmd",
        str(launcher),
    )
    plugin_text = plugin_text.replace(
        "C:\\Users\\Public\\Documents\\PlasticityZBrushBridge\\PlasticityZBrushBridge_Import.txt",
        str(import_script),
    )
    if rust_dll is not None:
        plugin_text = plugin_text.replace(
            f'[VarDef,rustDllPath,"{DEFAULT_RUST_DLL_PATH}"]',
            f'[VarDef,rustDllPath,"{rust_dll}"]',
        )
    plugin_text = plugin_text.replace('[VarDef,server,"localhost:8980"]', f'[VarDef,server,"{server}"]')
    target.write_text(plugin_text, encoding="utf-8")

    commands_dir = bridge / "commands"
    commands_dir.mkdir(parents=True, exist_ok=True)
    for stale_command in commands_dir.glob("*.cmd"):
        stale_command.unlink()
    _write_import_goz_wrappers(commands_dir, helper, server, import_script)
    _write_open_log_wrapper(commands_dir, bridge)
    _write_debug_ping_wrapper(commands_dir, bridge, helper)
    _write_debug_async_ping_wrapper(commands_dir, bridge, helper)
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


def _write_import_goz_wrappers(commands_dir: Path, helper: Path, server: str, import_script: Path) -> None:
    for quality in ("low", "medium", "high"):
        path = commands_dir / f"import_from_plasticity_goz_{quality}.cmd"
        path.write_text(
            f'@echo off\r\n'
            f'echo %DATE% %TIME% cwd=%CD% quality={quality}>> "{commands_dir.parent / "bridge_helper_invocations.log"}"\r\n'
            f'"{helper}" -m plasticity_zbrush_bridge helper-import-from-plasticity-goz --server {server} --quality {quality} --no-launch-zbrush --script "{import_script}" '
            f'1>> "{commands_dir.parent / "bridge_helper_stdout.log"}" 2>> "{commands_dir.parent / "bridge_helper_stderr.log"}"\r\n',
            encoding="utf-8",
        )


def _write_debug_ping_wrapper(commands_dir: Path, bridge: Path, helper: Path) -> None:
    path = commands_dir / "debug_ping.cmd"
    path.write_text(
        f'@echo off\r\n'
        f'>> "{bridge / "debug_ping_cmd.log"}" echo %DATE% %TIME% cmd_start debug-ping\r\n'
        f'"{helper}" -m plasticity_zbrush_bridge debug-ping '
        f'1>> "{bridge / "bridge_helper_stdout.log"}" 2>> "{bridge / "bridge_helper_stderr.log"}"\r\n'
        f'set pzb_debug_errorlevel=%ERRORLEVEL%\r\n'
        f'>> "{bridge / "debug_ping_cmd.log"}" echo %DATE% %TIME% cmd_end errorlevel=%pzb_debug_errorlevel%\r\n'
        f'exit /b 0\r\n',
        encoding="utf-8",
    )


def _write_debug_async_ping_wrapper(commands_dir: Path, bridge: Path, helper: Path) -> None:
    path = commands_dir / "debug_async_ping.cmd"
    path.write_text(
        f'@echo off\r\n'
        f'>> "{bridge / "debug_async_ping_cmd.log"}" echo %DATE% %TIME% cmd_start debug-async-ping\r\n'
        f'start "" /B "{helper}" -m plasticity_zbrush_bridge debug-ping '
        f'1>> "{bridge / "bridge_helper_stdout.log"}" 2>> "{bridge / "bridge_helper_stderr.log"}"\r\n'
        f'>> "{bridge / "debug_async_ping_cmd.log"}" echo %DATE% %TIME% cmd_launched\r\n'
        f'exit /b 0\r\n',
        encoding="utf-8",
    )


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
    except PermissionError as error:
        if target.exists() and filecmp.cmp(release_dll, target, shallow=False):
            return target
        raise RuntimeError(f"Failed to install Rust DLL because ZBrush is using a different DLL: {target}") from error
    return target


def _write_open_log_wrapper(commands_dir: Path, bridge: Path) -> None:
    path = commands_dir / "open_log.cmd"
    log_path = bridge / "bridge.log"
    path.write_text(
        f'@echo off\r\n'
        f'start "" notepad.exe "{log_path}"\r\n',
        encoding="utf-8",
    )


def _install_import_script(project_zbrush_dir: Path, bridge: Path) -> Path:
    zsc = project_zbrush_dir / "PlasticityZBrushBridge_Import.zsc"
    source = zsc if zsc.exists() else project_zbrush_dir / "PlasticityZBrushBridge_Import.txt"
    if not source.exists():
        raise FileNotFoundError(f"ZBrush import script source not found: {source}")
    target = bridge / source.name
    shutil.copy2(source, target)
    return target


def _archive_legacy_plugin_files(target_dir: Path) -> None:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    for name in ("ZBrushPlasticityBridge.txt", "PlasticityZBrushBridge.zsc"):
        path = target_dir / name
        if path.exists():
            path.rename(target_dir / f"{path.name}.bak-{stamp}")


def install_result_json(result: ZPluginInstallResult) -> str:
    return json.dumps(asdict(result), indent=2)
