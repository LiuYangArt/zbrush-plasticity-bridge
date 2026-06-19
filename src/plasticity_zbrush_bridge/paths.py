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
        match = re.fullmatch(r"(?:Maxon\s+)?ZBrush\s+(\d{4})(?:_.+)?", part)
        if match:
            return match.group(1)
    return DEFAULT_ZBRUSH_VERSION


def default_bridge_dir(version: str = DEFAULT_ZBRUSH_VERSION) -> Path:
    public = os.environ.get("PUBLIC", "C:/Users/Public")
    return Path(public) / "Documents" / zbrush_data_dir_name(version) / PLUGIN_DATA_DIR / PLUGIN_NAME


def maxon_profile_root_from_zplugs64(zplugs64_dir: Path) -> Path | None:
    parts = zplugs64_dir.parts
    for index, part in enumerate(parts[:-1]):
        if part != "Maxon":
            continue
        profile_dir = parts[index + 1]
        if re.fullmatch(r"(?:Maxon\s+)?ZBrush(?:\s+\d{4})?(?:_.+)?", profile_dir):
            return Path(*parts[: index + 2])
    return None


def default_bridge_dir_for_zplugs64(zplugs64_dir: Path) -> Path:
    maxon_profile_root = maxon_profile_root_from_zplugs64(zplugs64_dir)
    if maxon_profile_root is not None:
        return maxon_profile_root / "PluginData" / PLUGIN_NAME
    return default_bridge_dir(zbrush_version_from_zplugs64(zplugs64_dir))


def ensure_bridge_dir(path: Path | None = None) -> Path:
    bridge_dir = path or default_bridge_dir()
    bridge_dir.mkdir(parents=True, exist_ok=True)
    return bridge_dir
