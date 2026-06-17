from __future__ import annotations

import json
from dataclasses import asdict, dataclass, fields
from pathlib import Path


@dataclass
class BridgeMetadata:
    plasticity_filename: str = ""
    plasticity_stable_id: int = 0
    plasticity_version_id: int = 0
    zbrush_tool_name: str = ""
    last_operation: str = ""
    last_obj_path: str = ""
    goz_application: str = ""
    goz_project_path: str = ""
    last_goz_object: str = ""


def load_metadata(path: Path) -> BridgeMetadata:
    if not path.exists():
        return BridgeMetadata()
    data = json.loads(path.read_text(encoding="utf-8"))
    allowed = {field.name for field in fields(BridgeMetadata)}
    return BridgeMetadata(**{key: value for key, value in data.items() if key in allowed})


def save_metadata(path: Path, metadata: BridgeMetadata) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(metadata), indent=2), encoding="utf-8")
