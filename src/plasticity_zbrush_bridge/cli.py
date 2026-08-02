from __future__ import annotations

import argparse
import json
import logging
import os
import struct
import subprocess
import time
from datetime import datetime
from pathlib import Path

from .axis_conversion import plasticity_to_zbrush_mesh, zbrush_to_plasticity_mesh
from .goz_binary import read_goz, write_goz
from .goz_install import DEFAULT_ZBRUSH_EXE, install_goz_app
from .goz_paths import APP_NAME, OWNED_OBJECT_PREFIX, default_goz_paths, goz_path_text, object_base_path
from .helper_commands import (
    HelperResult,
    fetch_plasticity_mesh,
    helper_import_from_plasticity,
    helper_send_to_plasticity,
    put_mesh,
    run_with_result,
)
from .metadata import BridgeMetadata, load_metadata, save_metadata
from .obj_io import MeshData
from .paths import ensure_bridge_dir
from .release_package import package_zplugin_release, release_package_result_json
from .zplugin_install import install_result_json, install_zplugin, install_zplugin_2026_python

DEFAULT_IMPORT_SCALE = 1.0
DEFAULT_EXPORT_SCALE = 1.0


def main() -> None:
    raise SystemExit(run_main())


def run_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="plasticity-zbrush-bridge")
    parser.add_argument("--server", default="localhost:8980")
    parser.add_argument("--bridge-dir", type=Path, default=None)
    sub = parser.add_subparsers(dest="command", required=True)

    import_cmd = sub.add_parser("import-from-plasticity")
    add_command_server_arg(import_cmd)
    import_cmd.add_argument("--quality", choices=["low", "medium", "normal", "high", "ultra", "extreme"], default="medium")
    import_cmd.add_argument("--tri-or-ngon", choices=["tri", "ngon"], default="tri")

    send_cmd = sub.add_parser("send-to-plasticity")
    add_command_server_arg(send_cmd)
    send_cmd.add_argument("--obj", type=Path, default=None)

    helper_import_cmd = sub.add_parser("helper-import-from-plasticity")
    add_command_server_arg(helper_import_cmd)
    helper_import_cmd.add_argument("--quality", choices=["low", "medium", "normal", "high", "ultra", "extreme"], default="medium")
    helper_import_cmd.add_argument("--tri-or-ngon", choices=["tri", "ngon"], default="tri")
    helper_import_cmd.add_argument("--import-as", choices=["tool", "subtool"], default="tool")

    helper_goz_import_cmd = sub.add_parser("helper-import-from-plasticity-goz")
    add_command_server_arg(helper_goz_import_cmd)
    helper_goz_import_cmd.add_argument("--quality", choices=["low", "medium", "normal", "high", "ultra", "extreme"], default="medium")
    helper_goz_import_cmd.add_argument("--zbrush-exe", type=Path, default=DEFAULT_ZBRUSH_EXE)
    helper_goz_import_cmd.add_argument("--script", type=Path, default=None)
    helper_goz_import_cmd.add_argument("--plasticity-to-zbrush-scale", type=float, default=DEFAULT_IMPORT_SCALE)
    helper_goz_import_cmd.add_argument("--no-launch-zbrush", action="store_true")

    helper_send_cmd = sub.add_parser("helper-send-to-plasticity")
    add_command_server_arg(helper_send_cmd)
    helper_send_cmd.add_argument("--obj", type=Path, default=None)

    install_zplugin_cmd = sub.add_parser("install-zplugin")
    add_command_server_arg(install_zplugin_cmd)
    install_zplugin_cmd.add_argument("--zplugs64-dir", type=Path, default=None)
    install_zplugin_cmd.add_argument("--python-exe", type=Path, default=None)
    install_zplugin_2026_cmd = sub.add_parser("install-zplugin-2026-python")
    add_command_server_arg(install_zplugin_2026_cmd)
    install_zplugin_2026_cmd.add_argument("--plugin-dir", type=Path, default=None)
    install_zplugin_2026_cmd.add_argument("--quality", choices=["low", "medium", "normal", "high", "ultra", "extreme"], default="normal")

    package_release_cmd = sub.add_parser("package-release")
    package_release_cmd.add_argument("--zplugs64-dir", type=Path, default=None)
    package_release_cmd.add_argument("--output-root", type=Path, default=None)
    package_release_cmd.add_argument("--package-name", default=None)

    sub.add_parser("open-log")
    sub.add_parser("debug-ping")

    install_cmd = sub.add_parser("install-goz-app")
    add_command_server_arg(install_cmd)
    install_cmd.add_argument("--pixologic-dir", type=Path, default=None)
    install_cmd.add_argument("--zbrush-exe", type=Path, default=None)

    goz_import_cmd = sub.add_parser("import-from-plasticity-goz")
    add_command_server_arg(goz_import_cmd)
    goz_import_cmd.add_argument("--quality", choices=["low", "medium", "normal", "high", "ultra", "extreme"], default="medium")
    goz_import_cmd.add_argument("--zbrush-exe", type=Path, default=DEFAULT_ZBRUSH_EXE)
    goz_import_cmd.add_argument("--script", type=Path, default=None)
    goz_import_cmd.add_argument("--plasticity-to-zbrush-scale", type=float, default=DEFAULT_IMPORT_SCALE)
    goz_import_cmd.add_argument("--no-launch-zbrush", action="store_true")

    goz_send_cmd = sub.add_parser("import-goz-to-plasticity")
    add_command_server_arg(goz_send_cmd)
    goz_send_cmd.add_argument("--zbrush-to-plasticity-scale", type=float, default=DEFAULT_EXPORT_SCALE)
    goz_send_cmd.add_argument("args", nargs=argparse.REMAINDER)

    parse_cmd = sub.add_parser("parse-goz")
    parse_cmd.add_argument("--path", type=Path, required=True)

    args = parser.parse_args(argv)
    server = getattr(args, "command_server", None) or args.server
    bridge_dir = ensure_bridge_dir(args.bridge_dir) if args.bridge_dir is not None else None
    if args.command not in {"install-zplugin", "install-zplugin-2026-python", "package-release"}:
        bridge_dir = ensure_bridge_dir(bridge_dir)
    if args.command == "package-release":
        logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(message)s", force=True)
    else:
        configure_logging(bridge_dir or ensure_bridge_dir())
    logging.info("command=%s server=%s bridge_dir=%s", args.command, server, bridge_dir)

    if args.command == "helper-import-from-plasticity":
        return run_with_result(
            bridge_dir,
            "import_from_plasticity",
            lambda: helper_import_from_plasticity(bridge_dir, server, args.quality, args.tri_or_ngon, args.import_as),
        )
    if args.command == "helper-import-from-plasticity-goz":
        return run_with_result(
            bridge_dir,
            "import_from_plasticity_goz",
            lambda: import_from_plasticity_goz(
                server,
                bridge_dir,
                args.quality,
                args.zbrush_exe,
                args.script,
                args.plasticity_to_zbrush_scale,
                not args.no_launch_zbrush,
            ),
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
            result = install_zplugin(args.zplugs64_dir, args.bridge_dir, args.python_exe, server)
            print(install_result_json(result))
        elif args.command == "install-zplugin-2026-python":
            result = install_zplugin_2026_python(args.plugin_dir, args.bridge_dir, server, args.quality)
            print(install_result_json(result))
        elif args.command == "package-release":
            result = package_zplugin_release(args.zplugs64_dir, args.output_root, args.package_name)
            print(release_package_result_json(result))
        elif args.command == "open-log":
            open_log(bridge_dir)
        elif args.command == "debug-ping":
            debug_ping(bridge_dir)
        elif args.command == "install-goz-app":
            paths = install_goz_app(args.pixologic_dir, server=server, zbrush_exe=args.zbrush_exe)
            print(f"Installed GoZ app: {paths.app_dir}")
        elif args.command == "import-from-plasticity-goz":
            result = import_from_plasticity_goz(
                server,
                bridge_dir,
                args.quality,
                args.zbrush_exe,
                args.script,
                args.plasticity_to_zbrush_scale,
                not args.no_launch_zbrush,
            )
            print(result.message)
        elif args.command == "import-goz-to-plasticity":
            import_goz_to_plasticity(server, bridge_dir, args.zbrush_to_plasticity_scale)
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


def debug_ping(bridge_dir: Path) -> None:
    now = datetime.now().astimezone().isoformat(timespec="milliseconds")
    result = {
        "ok": True,
        "operation": "debug_ping",
        "python_observed_at": now,
        "pid": os.getpid(),
        "cwd": os.getcwd(),
        "bridge_dir": str(bridge_dir),
        "log_path": str(bridge_dir / "bridge.log"),
    }
    result_path = bridge_dir / "results" / "debug_ping.json"
    result_path.parent.mkdir(parents=True, exist_ok=True)
    result_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    logging.info("debug_ping python_observed_at=%s pid=%s cwd=%s", now, os.getpid(), os.getcwd())
    print(f"debug_ping ok {now}")


def open_log(bridge_dir: Path) -> None:
    log_path = bridge_dir / "bridge.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    if not log_path.exists():
        log_path.write_text("", encoding="utf-8")
    if os.name == "nt":
        os.startfile(log_path)  # type: ignore[attr-defined]
    else:
        subprocess.Popen(["xdg-open", str(log_path)])


def import_from_plasticity_goz(
    server: str,
    bridge_dir: Path,
    quality: str,
    zbrush_exe: Path,
    script: Path | None,
    plasticity_to_zbrush_scale: float = DEFAULT_IMPORT_SCALE,
    launch_zbrush: bool = True,
) -> HelperResult:
    total_start = time.perf_counter()
    last_tick = total_start

    def bench(step: str) -> None:
        nonlocal last_tick
        now = time.perf_counter()
        logging.info("bench import_goz step=%s delta_ms=%.1f total_ms=%.1f", step, (now - last_tick) * 1000, (now - total_start) * 1000)
        last_tick = now

    logging.info("bench import_goz start quality=%s launch_zbrush=%s server=%s", quality, launch_zbrush, server)
    ready_path = bridge_dir / "import_from_plasticity_goz.ready"
    ready_path.unlink(missing_ok=True)
    bench("clear_ready")
    lock = _GoZImportLock(bridge_dir / "import_from_plasticity_goz.lock")
    with lock:
        bench("lock_acquired")
        paths = install_goz_app(server=server, zbrush_exe=zbrush_exe)
        bench("install_goz_app")
        _cleanup_owned_goz_artifacts(paths.project_dir)
        bench("cleanup_owned_artifacts")
        result = fetch_plasticity_mesh(server, quality, "tri")
        bench("fetch_plasticity_mesh")
        converted = _scale_mesh(plasticity_to_zbrush_mesh(result.mesh), plasticity_to_zbrush_scale)
        bench("axis_scale_convert")
        base_path = object_base_path(paths, converted.name)
        goz_path = _append_suffix(base_path, ".GoZ")
        ztn_path = _append_suffix(base_path, ".ztn")
        object_list_text = goz_path_text(base_path) + "\n"

        _atomic_write_goz(goz_path, converted)
        bench("write_goz")
        _atomic_write_text(ztn_path, goz_path_text(base_path))
        _write_gob_variables(paths.project_dir)
        _atomic_write_text(paths.object_list_path, object_list_text)
        bench("write_goz_sidecars")
        _require_nonempty(goz_path)
        _require_nonempty(ztn_path)
        _require_nonempty(paths.object_list_path)
        bench("verify_artifacts")

        script_path = script or _default_import_script()
        if launch_zbrush:
            _launch_zbrush(zbrush_exe, script_path)
        else:
            logging.info("skipped ZBrush launch; current ZPlugin will import written GoZ artifacts")

        metadata_path = bridge_dir / "bridge_metadata.json"
        save_metadata(
            metadata_path,
            BridgeMetadata(
                plasticity_filename=result.filename,
                plasticity_stable_id=result.stable_id,
                plasticity_version_id=result.version_id,
                last_operation="import_from_plasticity_goz",
                goz_application=APP_NAME,
                goz_project_path=goz_path_text(paths.project_dir, trailing_slash=True),
                last_goz_object=goz_path_text(goz_path),
            ),
        )
        vertex_count = len(converted.positions) // 3
        face_count = len(converted.sizes)
        logging.info(
            "fetch ok filename=%s stable_id=%s version_id=%s quality=%s",
            result.filename,
            result.stable_id,
            result.version_id,
            quality,
        )
        logging.info(
            "wrote goz=%s ztn=%s object_list=%s vertices=%s faces=%s bbox=%s axis=plasticity_z_up_to_zbrush_minus_y scale=%s script=%s",
            goz_path,
            ztn_path,
            paths.object_list_path,
            vertex_count,
            face_count,
            _bbox(converted),
            plasticity_to_zbrush_scale,
            script_path,
        )
        ready_path.write_text(goz_path_text(goz_path), encoding="utf-8")
        bench("write_ready")
        logging.info("bench import_goz complete total_ms=%.1f", (time.perf_counter() - total_start) * 1000)
        message = "Wrote GoZ and launched ZBrush import" if launch_zbrush else "Wrote GoZ for current ZPlugin import"
        return HelperResult(
            ok=True,
            operation="import_from_plasticity_goz",
            obj_path=goz_path_text(goz_path),
            message=message,
            log_path=str(bridge_dir / "bridge.log"),
        )


def import_goz_to_plasticity(server: str, bridge_dir: Path, zbrush_to_plasticity_scale: float = DEFAULT_EXPORT_SCALE) -> None:
    paths = default_goz_paths()
    metadata_path = bridge_dir / "bridge_metadata.json"
    metadata = load_metadata(metadata_path)
    object_bases = _read_goz_object_bases(paths.object_list_path)
    if not object_bases:
        raise RuntimeError(f"GoZ object list is empty: {paths.object_list_path}")

    last_goz = ""
    for index, base in enumerate(object_bases):
        goz_path = base if base.suffix.lower() == ".goz" else _append_suffix(base, ".GoZ")
        mesh = _scale_mesh(zbrush_to_plasticity_mesh(read_goz(goz_path)), zbrush_to_plasticity_scale)
        existing_id = metadata.plasticity_stable_id if index == 0 else 0
        stable_id, version_id = put_mesh(server, mesh, metadata.plasticity_filename or "ZBrush", existing_id)
        metadata.plasticity_filename = metadata.plasticity_filename or "ZBrush"
        metadata.plasticity_stable_id = stable_id
        metadata.plasticity_version_id = version_id
        metadata.zbrush_tool_name = mesh.name
        metadata.last_operation = "import_goz_to_plasticity"
        metadata.goz_application = APP_NAME
        metadata.goz_project_path = goz_path_text(paths.project_dir, trailing_slash=True)
        metadata.last_goz_object = goz_path_text(goz_path)
        last_goz = str(goz_path)
        logging.info(
            "read goz=%s vertices=%s faces=%s bbox=%s axis=zbrush_minus_y_to_plasticity_z_up scale=%s",
            goz_path,
            len(mesh.positions) // 3,
            len(mesh.sizes),
            _bbox(mesh),
            zbrush_to_plasticity_scale,
        )
    save_metadata(metadata_path, metadata)
    logging.info("imported GoZ to Plasticity last_goz=%s metadata=%s", last_goz, metadata_path)


def _append_suffix(path: Path, suffix: str) -> Path:
    return Path(str(path) + suffix)


def _read_goz_object_bases(path: Path) -> list[Path]:
    if not path.exists():
        raise FileNotFoundError(f"GoZ object list not found: {path}")
    return [Path(line.strip()) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _default_import_script() -> Path:
    zbrush_dir = Path(__file__).resolve().parents[2] / "zbrush"
    txt = zbrush_dir / "PlasticityZBrushBridge_Import.txt"
    zsc = zbrush_dir / "PlasticityZBrushBridge_Import.zsc"
    if txt.exists():
        return txt
    if zsc.exists():
        return zsc
    raise FileNotFoundError(
        "ZBrush import script not found. "
        f"Expected {txt} or {zsc}; pass --script with a verified import script path."
    )


def _launch_zbrush(zbrush_exe: Path, script: Path) -> None:
    if not zbrush_exe.exists():
        raise FileNotFoundError(f"ZBrush executable not found: {zbrush_exe}")
    if not script.exists():
        raise FileNotFoundError(f"ZBrush import script not found: {script}")
    subprocess.Popen([str(zbrush_exe), str(script)])
    logging.info("launched ZBrush exe=%s script=%s", zbrush_exe, script)


def _write_gob_variables(project_dir: Path) -> None:
    values = [".GoZ", ".bmp", "_diff", "_norm", "_disp", "PlasticityZBrushBridge 1.2.0", goz_path_text(project_dir, trailing_slash=True)]
    payload = bytearray(struct.pack("<4B", 0xE9, 0x03, 0x00, 0x00))
    payload.extend(struct.pack("<B", len(values)))
    payload.extend(struct.pack("<2B", 0x00, 0x00))
    for value in values:
        payload.extend(struct.pack("<2B", 0x00, 0x53))
        payload.extend(value.encode("utf-8"))
    payload.extend(struct.pack("<B", 0x00))
    _atomic_write_bytes(project_dir / "GoB_variables.zvr", bytes(payload))


def _cleanup_owned_goz_artifacts(project_dir: Path) -> None:
    for pattern in (
        f"{OWNED_OBJECT_PREFIX}*.GoZ",
        f"{OWNED_OBJECT_PREFIX}*.ztn",
        f"{OWNED_OBJECT_PREFIX}*.GoZ.tmp",
        f"{OWNED_OBJECT_PREFIX}*.ztn.tmp",
    ):
        for path in project_dir.glob(pattern):
            path.unlink()
            logging.info("removed owned stale GoZ artifact=%s", path)


def _atomic_write_goz(path: Path, mesh: MeshData) -> None:
    tmp = Path(str(path) + ".tmp")
    write_goz(tmp, mesh)
    os.replace(tmp, path)


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(str(path) + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _atomic_write_bytes(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(str(path) + ".tmp")
    tmp.write_bytes(payload)
    os.replace(tmp, path)


def _require_nonempty(path: Path) -> None:
    if not path.exists():
        raise FileNotFoundError(f"Required GoZ artifact missing: {path}")
    if path.stat().st_size <= 0:
        raise RuntimeError(f"Required GoZ artifact is empty: {path}")


def _scale_mesh(mesh: MeshData, scale: float) -> MeshData:
    if scale == 1.0:
        return mesh
    return MeshData(
        name=mesh.name,
        positions=[value * scale for value in mesh.positions],
        indices=list(mesh.indices),
        sizes=list(mesh.sizes),
    )


def _bbox(mesh: MeshData) -> dict[str, list[float]]:
    if not mesh.positions:
        return {"min": [], "max": []}
    xs = mesh.positions[0::3]
    ys = mesh.positions[1::3]
    zs = mesh.positions[2::3]
    return {"min": [min(xs), min(ys), min(zs)], "max": [max(xs), max(ys), max(zs)]}


class _GoZImportLock:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.fd: int | None = None

    def __enter__(self) -> "_GoZImportLock":
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self.fd = os.open(str(self.path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(self.fd, str(os.getpid()).encode("ascii"))
        except FileExistsError as error:
            raise RuntimeError(f"Another GoZ import helper is running or stale lock exists: {self.path}") from error
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None
        self.path.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
