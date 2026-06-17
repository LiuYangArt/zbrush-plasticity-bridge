from pathlib import Path
import argparse
import logging

from .metadata import BridgeMetadata, load_metadata, save_metadata
from .obj_io import read_obj, write_obj
from .paths import ensure_bridge_dir
from .plasticity_protocol import PlasticityClient, RefacetOptions, run


def main() -> None:
    parser = argparse.ArgumentParser(prog="plasticity-zbrush-bridge")
    parser.add_argument("--server", default="127.0.0.1:8989")
    parser.add_argument("--bridge-dir", type=Path, default=None)
    sub = parser.add_subparsers(dest="command", required=True)

    import_cmd = sub.add_parser("import-from-plasticity")
    import_cmd.add_argument("--quality", choices=["low", "medium", "high"], default="medium")
    import_cmd.add_argument("--tri-or-ngon", choices=["tri", "ngon"], default="tri")

    send_cmd = sub.add_parser("send-to-plasticity")
    send_cmd.add_argument("--obj", type=Path, default=None)

    args = parser.parse_args()
    bridge_dir = ensure_bridge_dir(args.bridge_dir)
    logging.basicConfig(filename=bridge_dir / "bridge.log", level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    if args.command == "import-from-plasticity":
        import_from_plasticity(args.server, bridge_dir, args.quality, args.tri_or_ngon)
    elif args.command == "send-to-plasticity":
        send_to_plasticity(args.server, bridge_dir, args.obj)


def import_from_plasticity(server: str, bridge_dir: Path, quality: str, tri_or_ngon: str) -> None:
    tolerance = {"low": 0.05, "medium": 0.01, "high": 0.002}[quality]
    options = RefacetOptions(
        curve_chord_tolerance=tolerance,
        surface_plane_tolerance=tolerance,
        max_sides=3 if tri_or_ngon == "tri" else 128,
    )
    client = PlasticityClient(server)
    mesh = run(client.import_first_visible_mesh(options))
    write_obj(bridge_dir / "plasticity_to_zbrush.obj", mesh)
    save_metadata(bridge_dir / "bridge_metadata.json", BridgeMetadata(plasticity_filename="Plasticity"))


def send_to_plasticity(server: str, bridge_dir: Path, obj_path: Path | None) -> None:
    source = obj_path or (bridge_dir / "zbrush_to_plasticity.obj")
    metadata_path = bridge_dir / "bridge_metadata.json"
    metadata = load_metadata(metadata_path)
    mesh = read_obj(source)
    client = PlasticityClient(server)
    stable_id, version_id = run(client.put_mesh(mesh, "ZBrush", metadata.plasticity_stable_id))
    metadata.plasticity_stable_id = stable_id
    metadata.plasticity_version_id = version_id
    metadata.zbrush_tool_name = mesh.name
    save_metadata(metadata_path, metadata)


if __name__ == "__main__":
    main()
