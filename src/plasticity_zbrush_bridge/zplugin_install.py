from __future__ import annotations

import filecmp
import json
import os
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass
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

    _delete_stale_plugin_files(target_dir)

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
    import_script = _install_import_script(project_zbrush_dir, target_dir / PLUGIN_NAME, bridge, rust_dll_path)

    target = target_dir / f"{PLUGIN_NAME}.txt"
    plugin_text = _replace_zscript_placeholders(source.read_text(encoding="utf-8"), bridge, rust_dll_path)
    plugin_text = plugin_text.replace(
        r"C:\Users\Public\Documents\ZBrushData2022\ZPluginData\PlasticityZBrushBridge\bridge_helper.cmd",
        str(launcher),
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


def _install_import_script(project_zbrush_dir: Path, plugin_resources: Path, bridge: Path, rust_dll_path: str) -> Path:
    source = project_zbrush_dir / "PlasticityZBrushBridge_Import.txt"
    if not source.exists():
        raise FileNotFoundError(f"ZBrush import script source not found: {source}")
    plugin_resources.mkdir(parents=True, exist_ok=True)
    target = plugin_resources / source.name
    script_text = _replace_zscript_placeholders(source.read_text(encoding="utf-8"), bridge, rust_dll_path)
    target.write_text(script_text, encoding="utf-8")
    stale_zsc = plugin_resources / "PlasticityZBrushBridge_Import.zsc"
    if stale_zsc.exists():
        stale_zsc.unlink()
    return target


def _delete_stale_plugin_files(target_dir: Path) -> None:
    for name in ("ZBrushPlasticityBridge.txt", "PlasticityZBrushBridge.zsc"):
        path = target_dir / name
        if path.exists():
            path.unlink()
    for pattern in ("ZBrushPlasticityBridge.txt.bak-*", "PlasticityZBrushBridge.zsc.bak-*"):
        for path in target_dir.glob(pattern):
            if path.is_file():
                path.unlink()


DEFAULT_ZBRUSH_2026_INSTALL_ROOT = Path("C:/Program Files/Maxon ZBrush 2026")
PYTHON_2026_PLUGIN_SOURCE = "plasticity_zbrush_bridge_2026.py"
PYTHON_2026_INIT_SOURCE = "init.py"
PYTHON_2026_CONFIG_NAME = "plasticity_zbrush_bridge_2026_config.json"
PYTHON_2026_PLUGIN_DIR_NAME = "PlasticityZBrushBridge2026"
ZBRUSH_PLUGIN_PATH_ENV = "ZBRUSH_PLUGIN_PATH"
PYTHONPATH_ENV = "PYTHONPATH"


@dataclass
class ZPlugin2026PythonInstallResult:
    plugin_source_path: str
    config_path: str
    rust_dll_path: str
    bridge_dir: str
    zbrush_plugin_path: str
    pythonpath: str


def _default_zbrush_2026_python_plugin_dir() -> Path:
    appdata = os.environ.get("APPDATA")
    if appdata:
        maxon_root = Path(appdata) / "Maxon"
        for profile in sorted(maxon_root.glob("Maxon ZBrush 2026*")):
            if profile.is_dir():
                return profile / "ZStartup" / "PythonPlugins" / PYTHON_2026_PLUGIN_DIR_NAME
    return DEFAULT_ZBRUSH_2026_INSTALL_ROOT / "ZData" / "Python" / "Plugins" / PYTHON_2026_PLUGIN_DIR_NAME


def _read_user_environment_variable(name: str) -> str:
    if os.name != "nt":
        return os.environ.get(name, "")
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
            value, _value_type = winreg.QueryValueEx(key, name)
            return str(value)
    except FileNotFoundError:
        return os.environ.get(name, "")


def _set_user_environment_variable(name: str, value: str) -> None:
    os.environ[name] = value
    if os.name != "nt":
        return
    import ctypes
    import winreg

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
        value_type = winreg.REG_EXPAND_SZ if "%" in value else winreg.REG_SZ
        winreg.SetValueEx(key, name, 0, value_type, value)

    hwnd_broadcast = 0xFFFF
    wm_settingchange = 0x001A
    smto_abort_if_hung = 0x0002
    result = ctypes.c_ulong()
    ctypes.windll.user32.SendMessageTimeoutW(
        hwnd_broadcast,
        wm_settingchange,
        0,
        "Environment",
        smto_abort_if_hung,
        1000,
        ctypes.byref(result),
    )


def _same_env_path(left: str, right: Path) -> bool:
    try:
        return Path(os.path.expandvars(left.strip('"'))).resolve() == right.resolve()
    except OSError:
        return left.strip('"').casefold() == str(right).casefold()


def _read_env_path(name: str, update_user_env: bool) -> str:
    return _read_user_environment_variable(name) if update_user_env else os.environ.get(name, "")


def _write_env_path(name: str, value: str, update_user_env: bool) -> None:
    if update_user_env:
        _set_user_environment_variable(name, value)
    else:
        os.environ[name] = value


def _ensure_env_path(name: str, plugin_dir: Path, update_user_env: bool) -> str:
    existing = _read_env_path(name, update_user_env)
    parts = [part for part in existing.split(";") if part]
    if not any(_same_env_path(part, plugin_dir) for part in parts):
        parts.append(str(plugin_dir))
    value = ";".join(parts)
    _write_env_path(name, value, update_user_env)
    return value


def _remove_env_path(name: str, plugin_dir: Path, update_user_env: bool) -> str:
    existing = _read_env_path(name, update_user_env)
    parts = [part for part in existing.split(";") if part and not _same_env_path(part, plugin_dir)]
    value = ";".join(parts)
    _write_env_path(name, value, update_user_env)
    return value


def _copy_python_2026_plugin_files(source_dir: Path, target_dir: Path) -> Path:
    source = source_dir / PYTHON_2026_PLUGIN_SOURCE
    if not source.exists():
        raise FileNotFoundError(f"ZBrush 2026 Python plugin source not found: {source}")

    init_source = source_dir / PYTHON_2026_INIT_SOURCE
    if not init_source.exists():
        raise FileNotFoundError(f"ZBrush 2026 Python init source not found: {init_source}")

    target = target_dir / PYTHON_2026_PLUGIN_SOURCE
    shutil.copy2(source, target)
    shutil.copy2(init_source, target_dir / PYTHON_2026_INIT_SOURCE)
    return target


def install_zplugin_2026_python(
    plugin_dir: Path | None = None,
    bridge_dir: Path | None = None,
    server: str = "localhost:8980",
    quality: str = "normal",
    update_user_env: bool = True,
) -> ZPlugin2026PythonInstallResult:
    target_dir = plugin_dir or _default_zbrush_2026_python_plugin_dir()
    target_dir.mkdir(parents=True, exist_ok=True)

    project_root = Path(__file__).resolve().parents[2]
    source_dir = project_root / "zbrush2026_python"

    bridge = ensure_bridge_dir(bridge_dir or default_bridge_dir_for_zplugs64(target_dir))
    (bridge / "results").mkdir(parents=True, exist_ok=True)

    rust_dll = _install_rust_dll(source_dir, target_dir)
    if rust_dll is None:
        raise FileNotFoundError("Rust DLL build output not found after cargo build")

    target = _copy_python_2026_plugin_files(source_dir, target_dir)

    config = {
        "server": server,
        "quality": quality,
        "bridge_dir": str(bridge),
        "rust_dll_path": str(rust_dll),
        "plugin_source_path": str(target),
        "zbrush_plugin_path_env": ZBRUSH_PLUGIN_PATH_ENV,
        "pythonpath_env": PYTHONPATH_ENV,
    }
    config_path = target_dir / PYTHON_2026_CONFIG_NAME
    config_path.write_text(json.dumps(config, indent=2), encoding="utf-8")
    pythonpath = _ensure_env_path(PYTHONPATH_ENV, target_dir, update_user_env)
    zbrush_plugin_path = _remove_env_path(ZBRUSH_PLUGIN_PATH_ENV, target_dir, update_user_env)
    return ZPlugin2026PythonInstallResult(str(target), str(config_path), str(rust_dll), str(bridge), zbrush_plugin_path, pythonpath)


def install_result_json(result: ZPluginInstallResult | ZPlugin2026PythonInstallResult) -> str:
    return json.dumps(asdict(result), indent=2)
