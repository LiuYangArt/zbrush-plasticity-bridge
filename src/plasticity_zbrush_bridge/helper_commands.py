from __future__ import annotations

import json
import logging
import traceback
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable, TypeVar

from .axis_conversion import plasticity_to_zbrush_mesh, zbrush_obj_export_to_plasticity_mesh
from .metadata import BridgeMetadata, load_metadata, save_metadata
from .obj_io import read_obj, write_obj
from .plasticity_protocol import PlasticityClient, RefacetOptions, run

T = TypeVar("T")


@dataclass
class HelperResult:
    ok: bool
    operation: str
    obj_path: str = ""
    message: str = ""
    error: str = ""
    log_path: str = ""


def result_path(bridge_dir: Path, operation: str) -> Path:
    results_dir = bridge_dir / "results"
    results_dir.mkdir(parents=True, exist_ok=True)
    return results_dir / f"{operation}.json"


def write_result(bridge_dir: Path, result: HelperResult) -> Path:
    path = result_path(bridge_dir, result.operation)
    path.write_text(json.dumps(asdict(result), indent=2), encoding="utf-8")
    return path


def run_with_result(bridge_dir: Path, operation: str, action: Callable[[], HelperResult]) -> int:
    log_path = bridge_dir / "bridge.log"
    try:
        result = action()
        if not result.log_path:
            result.log_path = str(log_path)
        write_result(bridge_dir, result)
        print(result.message or f"{operation} ok")
        return 0
    except Exception as error:
        logging.exception("Helper command failed: %s", operation)
        with log_path.open("a", encoding="utf-8") as log:
            log.write("\n" + traceback.format_exc())
        write_result(
            bridge_dir,
            HelperResult(
                ok=False,
                operation=operation,
                error=str(error),
                log_path=str(log_path),
            ),
        )
        return 1


def helper_import_from_plasticity(bridge_dir: Path, server: str, quality: str, tri_or_ngon: str, import_as: str = "tool") -> HelperResult:
    obj_path = bridge_dir / "plasticity_to_zbrush.obj"
    metadata_path = bridge_dir / "bridge_metadata.json"
    obj_path.unlink(missing_ok=True)

    result = fetch_plasticity_mesh(server, quality, tri_or_ngon)
    write_obj(obj_path, plasticity_to_zbrush_mesh(result.mesh))
    save_metadata(
        metadata_path,
        BridgeMetadata(
            plasticity_filename=result.filename,
            plasticity_stable_id=result.stable_id,
            plasticity_version_id=result.version_id,
            last_operation="import_from_plasticity",
            last_obj_path=str(obj_path),
        ),
    )
    logging.info("wrote import obj=%s metadata=%s stable_id=%s version_id=%s import_as=%s", obj_path, metadata_path, result.stable_id, result.version_id, import_as)
    return HelperResult(
        ok=True,
        operation="import_from_plasticity",
        obj_path=str(obj_path),
        message="Imported 1 mesh from Plasticity",
    )


def helper_send_to_plasticity(bridge_dir: Path, server: str, obj_path: Path | None = None) -> HelperResult:
    source = obj_path or (bridge_dir / "zbrush_to_plasticity.obj")
    metadata_path = bridge_dir / "bridge_metadata.json"
    metadata = load_metadata(metadata_path)
    mesh = zbrush_obj_export_to_plasticity_mesh(read_obj(source))
    stable_id, version_id = put_mesh(server, mesh, metadata.plasticity_filename or "ZBrush", metadata.plasticity_stable_id)
    metadata.plasticity_filename = metadata.plasticity_filename or "ZBrush"
    metadata.plasticity_stable_id = stable_id
    metadata.plasticity_version_id = version_id
    metadata.zbrush_tool_name = mesh.name
    metadata.last_operation = "send_to_plasticity"
    metadata.last_obj_path = str(source)
    save_metadata(metadata_path, metadata)
    logging.info("sent obj=%s stable_id=%s version_id=%s metadata=%s", source, stable_id, version_id, metadata_path)
    return HelperResult(
        ok=True,
        operation="send_to_plasticity",
        obj_path=str(source),
        message="Sent 1 mesh to Plasticity",
    )


def fetch_plasticity_mesh(server: str, quality: str, tri_or_ngon: str):
    tolerance = {"low": 0.05, "medium": 0.01, "normal": 0.01, "high": 0.002, "ultra": 0.0005, "extreme": 0.0001}[quality]
    options = RefacetOptions(
        curve_chord_tolerance=tolerance,
        surface_plane_tolerance=tolerance,
        max_sides=3 if tri_or_ngon == "tri" else 128,
        plane_angle=0.7853981633974483 if tri_or_ngon == "ngon" else 0.0,
    )
    return run(PlasticityClient(server).import_first_visible_mesh(options))


def put_mesh(server: str, mesh, filename: str, stable_id: int) -> tuple[int, int]:
    return run(PlasticityClient(server).put_mesh(mesh, filename, stable_id))