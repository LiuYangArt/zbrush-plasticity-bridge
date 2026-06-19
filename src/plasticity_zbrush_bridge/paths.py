from pathlib import Path
import os
import re


PLUGIN_DATA_DIR = "ZPluginData"
PLUGIN_NAME = "PlasticityZBrushBridge"
DEFAULT_ZBRUSH_VERSION = "2022"


def zbrush_data_dir_name(version: str = DEFAULT_ZBRUSH_VERSION) -> str:
    return f"ZBrushData{version}"


def zbrush_version_from_zplugs64(zplugs64_dir: Path) -> str:
    for part in zplugs64_dir.parts:
        match = re.fullmatch(r"ZBrush\s+(\d{4})", part)
        if match:
            return match.group(1)
    return DEFAULT_ZBRUSH_VERSION


def default_bridge_dir(version: str = DEFAULT_ZBRUSH_VERSION) -> Path:
    public = os.environ.get("PUBLIC", "C:/Users/Public")
    return Path(public) / "Documents" / zbrush_data_dir_name(version) / PLUGIN_DATA_DIR / PLUGIN_NAME


def default_bridge_dir_for_zplugs64(zplugs64_dir: Path) -> Path:
    return default_bridge_dir(zbrush_version_from_zplugs64(zplugs64_dir))


def ensure_bridge_dir(path: Path | None = None) -> Path:
    bridge_dir = path or default_bridge_dir()
    bridge_dir.mkdir(parents=True, exist_ok=True)
    return bridge_dir
