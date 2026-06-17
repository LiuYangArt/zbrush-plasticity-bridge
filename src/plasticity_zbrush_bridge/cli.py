from __future__ import annotations

import argparse
import logging
import os
import struct
import subprocess
from pathlib import Path

from .goz_binary import read_goz, write_goz
from .goz_install import DEFAULT_ZBRUSH_EXE, install_goz_app
from .goz_paths import APP_NAME, default_goz_paths, goz_path_text, object_base_path
from .helper_commands import (
    fetch_plasticity_mesh,
    helper_import_from_plasticity,
    helper_send_to_plasticity,
    put_mesh,
    run_with_result,
)
from .metadata import BridgeMetadata, load_metadata, save_metadata
from .paths import ensure_bridge_dir
from .zplugin_install import install_result_json, install_zplugin


def main() -> None:
    raise SystemExit(run_main())


def run_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="plasticity-zbrush-bridge")
    parser.add_argument("--server", default="localhost:8980")
    parser.add_argument("--bridge-dir", type=Path, default=None)
    sub = parser.add_subparsers(dest="command", required=True)

    import_cmd = sub.add_parser("import-from-plasticity")
    add_command_server_arg(import_cmd)
    import_cmd.add_argument("--quality", choices=["low", "medium", "high"], default="medium")
    import_cmd.add_argument("--tri-or-ngon", choices=["tri", "ngon"], default="tri")

    send_cmd = sub.add_parser("send-to-plasticity")
    add_command_server_arg(send_cmd)
    send_cmd.add_argument("--obj", type=Path, default=None)

    helper_import_cmd = sub.add_parser("helper-import-from-plasticity")
    add_command_server_arg(helper_import_cmd)
    helper_import_cmd.add_argument("--quality", choices=["low", "medium", "high"], default="medium")
    helper_import_cmd.add_argument("--tri-or-ngon", choices=["tri", "ngon"], default="tri")
    helper_import_cmd.add_argument("--import-as", choices=["tool", "subtool"], default="tool")

    helper_send_cmd = sub.add_parser("helper-send-to-plasticity")
    add_command_server_arg(helper_send_cmd)
    helper_send_cmd.add_argument("--obj", type=Path, default=None)

    install_zplugin_cmd = sub.add_parser("install-zplugin")
    add_command_server_arg(install_zplugin_cmd)
    install_zplugin_cmd.add_argument("--zplugs64-dir", type=Path, default=None)
    install_zplugin_cmd.add_argument("--python-exe", type=Path, default=None)

    sub.add_parser("open-log")

    install_cmd = sub.add_parser("install-goz-app")
    add_command_server_arg(install_cmd)
    install_cmd.add_argument("--pixologic-dir", type=Path, default=None)
    install_cmd.add_argument("--zbrush-exe", type=Path, default=None)

    goz_import_cmd = sub.add_parser("import-from-plasticity-goz")
    add_command_server_arg(goz_import_cmd)
    goz_import_cmd.add_argument("--quality", choices=["low", "medium", "high"], default="medium")
    goz_import_cmd.add_argument("--zbrush-exe", type=Path, default=DEFAULT_ZBRUSH_EXE)
    goz_import_cmd.add_argument("--script", type=Path, default=None)

    goz_send_cmd = sub.add_parser("import-goz-to-plasticity")
    add_command_server_arg(goz_send_cmd)
    goz_send_cmd.add_argument("args", nargs=argparse.REMAINDER)

    parse_cmd = sub.add_parser("parse-goz")
    parse_cmd.add_argument("--path", type=Path, required=True)

    args = parser.parse_args(argv)
    server = getattr(args, "command_server", None) or args.server
    bridge_dir = ensure_bridge_dir(args.bridge_dir)
    configure_logging(bridge_dir)
    logging.info("command=%s server=%s bridge_dir=%s", args.command, server, bridge_dir)

    if args.command == "helper-import-from-plasticity":
        return run_with_result(
            bridge_dir,
            "import_from_plasticity",
            lambda: helper_import_from_plasticity(bridge_dir, server, args.quality, args.tri_or_ngon, args.import_as),
        )
    if args.command == "helper-send-to-plasticity":
        return run_with_result(
            bridge_dir,
            "send_to_plasticity",
            lambda: helper_send_to_plasticity(bridge_dir, server, args.obj),
        )

    try:
        if args.command == "import-from-plasticity":
            helper_import_from_plasticity(bridge_dir, server, args.quality, args.tri_or_ngon)
        elif args.command == "send-to-plasticity":
            helper_send_to_plasticity(bridge_dir, server, args.obj)
        elif args.command == "install-zplugin":
            result = install_zplugin(args.zplugs64_dir, bridge_dir, args.python_exe, server)
            print(install_result_json(result))
        elif args.command == "open-log":
            open_log(bridge_dir)
        elif args.command == "install-goz-app":
            paths = install_goz_app(args.pixologic_dir, server=server, zbrush_exe=args.zbrush_exe)
            print(f"Installed GoZ app: {paths.app_dir}")
        elif args.command == "import-from-plasticity-goz":
            import_from_plasticity_goz(server, bridge_dir, args.quality, args.zbrush_exe, args.script)
        elif args.command == "import-goz-to-plasticity":
            import_goz_to_plasticity(server, bridge_dir)
        elif args.command == "parse-goz":
            mesh = read_goz(args.path)
            print(f"name={mesh.name} vertices={len(mesh.positions) // 3} faces={len(mesh.sizes)}")
    except Exception:
        logging.exception("Bridge command failed: %s", args.command)
        return 1
    return 0


def add_command_server_arg(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--server", dest="command_server", default=None)


def configure_logging(bridge_dir: Path) -> None:
    logging.basicConfig(
        filename=bridge_dir / "bridge.log",
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        force=True,
    )


def open_log(bridge_dir: Path) -> None:
    log_path = bridge_dir / "bridge.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    if not log_path.exists():
        log_path.write_text("", encoding="utf-8")
    if os.name == "nt":
        os.startfile(log_path)  # type: ignore[attr-defined]
    else:
        subprocess.Popen(["xdg-open", str(log_path)])


def import_from_plasticity_goz(server: str, bridge_dir: Path, quality: str, zbrush_exe: Path, script: Path | None) -> None:
    paths = default_goz_paths()
    install_goz_app(server=server, zbrush_exe=zbrush_exe)
    result = fetch_plasticity_mesh(server, quality, "tri")
    base_path = object_base_path(paths, result.mesh.name)
    goz_path = _append_suffix(base_path, ".GoZ")
    write_goz(goz_path, result.mesh)
    _append_suffix(base_path, ".ztn").write_text(goz_path_text(base_path), encoding="utf-8")
    paths.object_list_path.write_text(goz_path_text(base_path) + "\n", encoding="utf-8")
    _write_gob_variables(paths.project_dir)

    metadata_path = bridge_dir / "bridge_metadata.json"
    save_metadata(
        metadata_path,
        BridgeMetadata(
            plasticity_filename=result.filename,
            plasticity_stable_id=result.stable_id,
            plasticity_version_id=result.version_id,
            goz_application=APP_NAME,
            goz_project_path=goz_path_text(paths.project_dir, trailing_slash=True),
            last_goz_object=goz_path_text(goz_path),
        ),
    )
    _launch_zbrush(zbrush_exe, script or _default_import_script())
    logging.info("wrote goz=%s object_list=%s", goz_path, paths.object_list_path)


def import_goz_to_plasticity(server: str, bridge_dir: Path) -> None:
    paths = default_goz_paths()
    metadata_path = bridge_dir / "bridge_metadata.json"
    metadata = load_metadata(metadata_path)
    object_bases = _read_goz_object_bases(paths.object_list_path)
    if not object_bases:
        raise RuntimeError(f"GoZ object list is empty: {paths.object_list_path}")

    last_goz = ""
    for index, base in enumerate(object_bases):
        goz_path = base if base.suffix.lower() == ".goz" else _append_suffix(base, ".GoZ")
        mesh = read_goz(goz_path)
        existing_id = metadata.plasticity_stable_id if index == 0 else 0
        stable_id, version_id = put_mesh(server, mesh, metadata.plasticity_filename or "ZBrush", existing_id)
        metadata.plasticity_filename = metadata.plasticity_filename or "ZBrush"
        metadata.plasticity_stable_id = stable_id
        metadata.plasticity_version_id = version_id
        metadata.zbrush_tool_name = mesh.name
        metadata.goz_application = APP_NAME
        metadata.goz_project_path = goz_path_text(paths.project_dir, trailing_slash=True)
        metadata.last_goz_object = goz_path_text(goz_path)
        last_goz = str(goz_path)
    save_metadata(metadata_path, metadata)
    logging.info("imported GoZ to Plasticity last_goz=%s metadata=%s", last_goz, metadata_path)


def _append_suffix(path: Path, suffix: str) -> Path:
    return Path(str(path) + suffix)


def _read_goz_object_bases(path: Path) -> list[Path]:
    if not path.exists():
        raise FileNotFoundError(f"GoZ object list not found: {path}")
    return [Path(line.strip()) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _default_import_script() -> Path:
    zsc = Path(__file__).resolve().parents[2] / "zbrush" / "PlasticityZBrushBridge_Import.zsc"
    if not zsc.exists():
        raise FileNotFoundError(f"Compiled ZBrush import script not found: {zsc}")
    return zsc


def _launch_zbrush(zbrush_exe: Path, script: Path) -> None:
    if not zbrush_exe.exists():
        raise FileNotFoundError(f"ZBrush executable not found: {zbrush_exe}")
    if not script.exists():
        raise FileNotFoundError(f"ZBrush import script not found: {script}")
    subprocess.Popen([str(zbrush_exe), str(script)], shell=True)


def _write_gob_variables(project_dir: Path) -> None:
    values = [".GoZ", ".bmp", "_diff", "_norm", "_disp", "PlasticityZBrushBridge 0.1", goz_path_text(project_dir, trailing_slash=True)]
    payload = bytearray(struct.pack("<4B", 0xE9, 0x03, 0x00, 0x00))
    payload.extend(struct.pack("<B", len(values)))
    payload.extend(struct.pack("<2B", 0x00, 0x00))
    for value in values:
        payload.extend(struct.pack("<2B", 0x00, 0x53))
        payload.extend(value.encode("utf-8"))
    payload.extend(struct.pack("<B", 0x00))
    (project_dir / "GoB_variables.zvr").write_bytes(bytes(payload))


if __name__ == "__main__":
    main()
