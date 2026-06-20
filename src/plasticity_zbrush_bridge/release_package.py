from __future__ import annotations

import json
import shutil
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from .zplugin_install import DEFAULT_ZBRUSH_ZPLUGS64_DIR, PLUGIN_NAME, RUST_DLL_NAME

IMPORT_SCRIPT_NAME = f"{PLUGIN_NAME}_Import.zsc"
MANIFEST_NAME = "release_manifest.json"


@dataclass
class ReleasePackageResult:
    package_dir: str
    manifest_path: str
    source_zplugs64_dir: str
    copied_files: list[str]


def default_release_output_root() -> Path:
    return Path(__file__).resolve().parents[2] / ".dist" / "releases"


def package_zplugin_release(
    zplugs64_dir: Path | None = None,
    output_root: Path | None = None,
    package_name: str | None = None,
) -> ReleasePackageResult:
    source_dir = zplugs64_dir or DEFAULT_ZBRUSH_ZPLUGS64_DIR
    if not source_dir.exists():
        raise FileNotFoundError(f"ZBrush ZPlugs64 directory not found: {source_dir}")

    required = _required_release_files(source_dir)
    missing = [path for path in required if not path.exists()]
    if missing:
        missing_text = "\n".join(str(path) for path in missing)
        raise FileNotFoundError(
            "Compiled ZBrush release artifact missing. Compile the plugin in ZBrush 2022 first, then rerun package-release. "
            f"Missing:\n{missing_text}"
        )

    root = output_root or default_release_output_root()
    name = package_name or f"{PLUGIN_NAME}-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    package_dir = root / name
    if package_dir.exists():
        raise FileExistsError(f"Release package directory already exists: {package_dir}")

    resource_dir = package_dir / PLUGIN_NAME
    resource_dir.mkdir(parents=True)

    copied_files = [
        _copy_release_file(source_dir / f"{PLUGIN_NAME}.zsc", package_dir, package_dir),
        _copy_release_file(source_dir / PLUGIN_NAME / RUST_DLL_NAME, resource_dir, package_dir),
        _copy_release_file(source_dir / PLUGIN_NAME / IMPORT_SCRIPT_NAME, resource_dir, package_dir),
    ]
    manifest_path = package_dir / MANIFEST_NAME
    manifest = {
        "plugin_name": PLUGIN_NAME,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "source_zplugs64_dir": str(source_dir),
        "package_dir": str(package_dir),
        "copy_contents_to": "ZBrush ZStartup/ZPlugs64",
        "copied_files": copied_files,
        "excluded_source_files": [
            f"{PLUGIN_NAME}.txt",
            f"{PLUGIN_NAME}/{PLUGIN_NAME}_Import.txt",
        ],
    }
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return ReleasePackageResult(str(package_dir), str(manifest_path), str(source_dir), copied_files)


def release_package_result_json(result: ReleasePackageResult) -> str:
    return json.dumps(asdict(result), indent=2)


def _required_release_files(zplugs64_dir: Path) -> list[Path]:
    return [
        zplugs64_dir / f"{PLUGIN_NAME}.zsc",
        zplugs64_dir / PLUGIN_NAME / RUST_DLL_NAME,
        zplugs64_dir / PLUGIN_NAME / IMPORT_SCRIPT_NAME,
    ]


def _copy_release_file(source: Path, target_dir: Path, package_dir: Path) -> str:
    target = target_dir / source.name
    shutil.copy2(source, target)
    return target.relative_to(package_dir).as_posix()

