from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

APP_NAME = "PlasticityZBrushBridge"
PROJECT_NAME = "Default"
OWNED_OBJECT_PREFIX = "PZB_"
INVALID_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')


@dataclass(frozen=True)
class GoZPaths:
    pixologic_dir: Path
    app_dir: Path
    gozbrush_dir: Path
    project_dir: Path

    @property
    def object_list_path(self) -> Path:
        return self.gozbrush_dir / "GoZ_ObjectList.txt"

    @property
    def application_path(self) -> Path:
        return self.gozbrush_dir / "GoZ_Application.txt"

    @property
    def project_path_file(self) -> Path:
        return self.gozbrush_dir / "GoZ_ProjectPath.txt"

    @property
    def zbrush_config_path(self) -> Path:
        return self.gozbrush_dir / "GoZ_Config.txt"

    @property
    def app_info_path(self) -> Path:
        return self.app_dir / "GoZ_Info.txt"

    @property
    def app_config_path(self) -> Path:
        return self.app_dir / "GoZ_Config.txt"

    @property
    def app_icon_path(self) -> Path:
        return self.app_dir / "GoZBrush.xpm"

    @property
    def receiver_cmd_path(self) -> Path:
        return self.app_dir / "import-goz-to-plasticity.cmd"


def default_public_dir() -> Path:
    return Path(os.environ.get("PUBLIC", "C:/Users/Public"))


def default_pixologic_dir() -> Path:
    return default_public_dir() / "Pixologic"


def default_goz_paths(pixologic_dir: Path | None = None) -> GoZPaths:
    root = pixologic_dir or default_pixologic_dir()
    return GoZPaths(
        pixologic_dir=root,
        app_dir=root / "GoZApps" / APP_NAME,
        gozbrush_dir=root / "GoZBrush",
        project_dir=root / "GoZProjects" / PROJECT_NAME,
    )


def ensure_goz_dirs(paths: GoZPaths) -> None:
    paths.app_dir.mkdir(parents=True, exist_ok=True)
    paths.gozbrush_dir.mkdir(parents=True, exist_ok=True)
    paths.project_dir.mkdir(parents=True, exist_ok=True)


def sanitize_object_name(name: str) -> str:
    cleaned = INVALID_FILENAME_CHARS.sub("_", name).strip(" ._")
    return cleaned or "mesh"


def owned_object_name(name: str) -> str:
    cleaned = sanitize_object_name(name)
    return cleaned if cleaned.startswith(OWNED_OBJECT_PREFIX) else f"{OWNED_OBJECT_PREFIX}{cleaned}"


def object_base_path(paths: GoZPaths, object_name: str) -> Path:
    return paths.project_dir / owned_object_name(object_name)


def goz_path_text(path: Path, trailing_slash: bool = False) -> str:
    text = path.resolve(strict=False).as_posix()
    if trailing_slash and not text.endswith("/"):
        text += "/"
    return text
