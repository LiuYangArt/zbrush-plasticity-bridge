from __future__ import annotations

import argparse
import logging
from pathlib import Path

from .metadata import BridgeMetadata, load_metadata, save_metadata
from .obj_io import read_obj, write_obj
from .paths import ensure_bridge_dir
from .plasticity_protocol import PlasticityClient, RefacetOptions, run


def main() -> None:
    raise SystemExit(run_main())


def run_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="plasticity-zbrush-bridge")
    parser.add_argument("--server", default="127.0.0.1:8989")
    parser.add_argument("--bridge-dir", type=Path, default=None)
    sub = parser.add_subparsers(dest="command", required=True)

    import_cmd = sub.add_parser("import-from-plasticity")
    import_cmd.add_argument("--quality", choices=["low", "medium", "high"], default="medium")
    import_cmd.add_argument("--tri-or-ngon", choices=["tri", "ngon"], default="tri")

    send_cmd = sub.add_parser("send-to-plasticity")
    send_cmd.add_argument("--obj", type=Path, default=None)

    args = parser.parse_args(argv)
    bridge_dir = ensure_bridge_dir(args.bridge_dir)
    configure_logging(bridge_dir)
    logging.info("command=%s server=%s bridge_dir=%s", args.command, args.server, bridge_dir)

    try:
        if args.command == "import-from-plasticity":
            import_from_plasticity(args.server, bridge_dir, args.quality, args.tri_or_ngon)
        elif args.command == "send-to-plasticity":
            send_to_plasticity(args.server, bridge_dir, args.obj)
    except Exception:
        logging.exception("Bridge command failed: %s", args.command)
        return 1
    return 0


def configure_logging(bridge_dir: Path) -> None:
    logging.basicConfig(
        filename=bridge_dir / "bridge.log",
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        force=True,
    )


def import_from_plasticity(server: str, bridge_dir: Path, quality: str, tri_or_ngon: str) -> None:
    tolerance = {"low": 0.05, "medium": 0.01, "high": 0.002}[quality]
    options = RefacetOptions(
        curve_chord_tolerance=tolerance,
        surface_plane_tolerance=tolerance,
        max_sides=3 if tri_or_ngon == "tri" else 128,
        plane_angle=0.7853981633974483 if tri_or_ngon == "ngon" else 0.0,
    )
    client = PlasticityClient(server)
    result = run(client.import_first_visible_mesh(options))
    obj_path = bridge_dir / "plasticity_to_zbrush.obj"
    metadata_path = bridge_dir / "bridge_metadata.json"
    write_obj(obj_path, result.mesh)
    save_metadata(
        metadata_path,
        BridgeMetadata(
            plasticity_filename=result.filename,
            plasticity_stable_id=result.stable_id,
            plasticity_version_id=result.version_id,
        ),
    )
    logging.info("wrote import obj=%s metadata=%s stable_id=%s version_id=%s", obj_path, metadata_path, result.stable_id, result.version_id)


def send_to_plasticity(server: str, bridge_dir: Path, obj_path: Path | None) -> None:
    source = obj_path or (bridge_dir / "zbrush_to_plasticity.obj")
    metadata_path = bridge_dir / "bridge_metadata.json"
    metadata = load_metadata(metadata_path)
    mesh = read_obj(source)
    client = PlasticityClient(server)
    stable_id, version_id = run(client.put_mesh(mesh, metadata.plasticity_filename or "ZBrush", metadata.plasticity_stable_id))
    metadata.plasticity_filename = metadata.plasticity_filename or "ZBrush"
    metadata.plasticity_stable_id = stable_id
    metadata.plasticity_version_id = version_id
    metadata.zbrush_tool_name = mesh.name
    save_metadata(metadata_path, metadata)
    logging.info("sent obj=%s stable_id=%s version_id=%s metadata=%s", source, stable_id, version_id, metadata_path)


if __name__ == "__main__":
    main()