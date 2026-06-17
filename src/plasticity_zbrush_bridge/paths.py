from pathlib import Path
import os


def default_bridge_dir() -> Path:
    public = os.environ.get("PUBLIC", "C:/Users/Public")
    return Path(public) / "Documents" / "PlasticityZBrushBridge"


def ensure_bridge_dir(path: Path | None = None) -> Path:
    bridge_dir = path or default_bridge_dir()
    bridge_dir.mkdir(parents=True, exist_ok=True)
    return bridge_dir
