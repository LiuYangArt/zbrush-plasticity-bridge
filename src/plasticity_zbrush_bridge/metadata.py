from dataclasses import dataclass, asdict
from pathlib import Path
import json


@dataclass
class BridgeMetadata:
    plasticity_filename: str = ""
    plasticity_stable_id: int = 0
    plasticity_version_id: int = 0
    zbrush_tool_name: str = ""


def load_metadata(path: Path) -> BridgeMetadata:
    if not path.exists():
        return BridgeMetadata()
    return BridgeMetadata(**json.loads(path.read_text(encoding="utf-8")))


def save_metadata(path: Path, metadata: BridgeMetadata) -> None:
    path.write_text(json.dumps(asdict(metadata), indent=2), encoding="utf-8")
