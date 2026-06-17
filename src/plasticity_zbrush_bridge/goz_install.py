
from __future__ import annotations

import sys
from pathlib import Path

from .goz_paths import APP_NAME, GoZPaths, default_goz_paths, ensure_goz_dirs, goz_path_text

DEFAULT_ZBRUSH_EXE = Path("C:/Program Files/Pixologic/ZBrush 2022/ZBrush.exe")


def install_goz_app(
    pixologic_dir: Path | None = None,
    python_exe: Path | None = None,
    server: str = "localhost:8980",
    zbrush_exe: Path | None = None,
) -> GoZPaths:
    paths = default_goz_paths(pixologic_dir)
    ensure_goz_dirs(paths)
    exe = python_exe or Path(sys.executable)
    _write_receiver_cmd(paths.receiver_cmd_path, exe, server)
    paths.app_info_path.write_text(_goz_info(), encoding="utf-8")
    paths.app_config_path.write_text(f'PATH = "{goz_path_text(paths.receiver_cmd_path)}"\n', encoding="utf-8")
    paths.app_icon_path.write_text(_placeholder_xpm(), encoding="utf-8")
    paths.application_path.write_text(APP_NAME, encoding="utf-8")
    paths.project_path_file.write_text(goz_path_text(paths.project_dir, trailing_slash=True), encoding="utf-8")

    zbrush = zbrush_exe or DEFAULT_ZBRUSH_EXE
    if zbrush.exists():
        paths.zbrush_config_path.write_text(
            f'PATH = "{goz_path_text(zbrush)}"\nIMPORT_AS_SUBTOOL = TRUE\nSHOW_HELP_WINDOW = TRUE\n',
            encoding="utf-8",
        )
    return paths


def _write_receiver_cmd(path: Path, python_exe: Path, server: str) -> None:
    text = "@echo off\r\n" + f'"{python_exe}" -m plasticity_zbrush_bridge --server {server} import-goz-to-plasticity %*\r\n'
    path.write_text(text, encoding="utf-8")


def _goz_info() -> str:
    return (
        f'NAME\t\t\t=\t"{APP_NAME}"\n'
        'GOZ_VERSION\t\t=\t1\n'
        'EXTENSION\t\t=\t".GoZ"\n'
        'TAMPLATE\t\t=\t"GoZ Complete Binary.GoZ"\n\n'
        'EXPORT_FLIP_Y\t\t\t=\tFALSE\n'
        'EXPORT_FLIP_Z\t\t\t=\tFALSE\n'
        'IMPORT_FLIP_Y\t\t\t=\tFALSE\n'
        'IMPORT_FLIP_Z\t\t\t=\tFALSE\n\n'
        'NORMAL_MAP_FLIP_VERT\t\t=\tFALSE\t\t\t\n'
        'TEXTURE_MAP_FLIP_VERT\t\t=\tFALSE\n'
        'DISPLACEMENT_MAP_FLIP_VERT\t=\tFALSE\n'
    )


def _placeholder_xpm() -> str:
    return '''/* XPM */
static char * GoZBrush_xpm[] = {
"16 16 3 1",
"  c None",
". c #202020",
"+ c #58D1FF",
"................",
".++++++++++++++.",
".+............+.",
".+.++++++++++.+.",
".+.+........+.+.",
".+.+.++++++.+.+.",
".+.+.+....+.+.+.",
".+.+.+.++.+.+.+.",
".+.+.+.++.+.+.+.",
".+.+.+....+.+.+.",
".+.+.++++++.+.+.",
".+.+........+.+.",
".+.++++++++++.+.",
".+............+.",
".++++++++++++++.",
"................"};
'''
