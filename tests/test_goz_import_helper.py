import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from plasticity_zbrush_bridge.cli import import_from_plasticity_goz
from plasticity_zbrush_bridge.goz_binary import read_goz
from plasticity_zbrush_bridge.obj_io import MeshData
from plasticity_zbrush_bridge.plasticity_protocol import ImportResult


class GoZImportHelperTests(unittest.TestCase):
    def test_import_helper_writes_prefixed_atomic_artifacts_and_scales_axis(self):
        result = ImportResult(MeshData("box", [1, 2, 3], [0, 0, 0], [3]), "box", 10, 20)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bridge_dir = root / "bridge"
            pixologic_dir = root / "Pixologic"
            zbrush_exe = root / "ZBrush.exe"
            script = root / "Import.txt"
            zbrush_exe.write_text("exe", encoding="utf-8")
            script.write_text("script", encoding="utf-8")
            old_foreign = pixologic_dir / "GoZProjects" / "Default" / "BlenderMesh.GoZ"
            old_foreign.parent.mkdir(parents=True)
            old_foreign.write_text("keep", encoding="utf-8")
            old_owned = old_foreign.parent / "PZB_old.GoZ"
            old_owned.write_text("stale", encoding="utf-8")

            with patch("plasticity_zbrush_bridge.cli.default_goz_paths", side_effect=lambda: __import__("plasticity_zbrush_bridge.goz_paths", fromlist=["default_goz_paths"]).default_goz_paths(pixologic_dir)), \
                 patch("plasticity_zbrush_bridge.goz_install.default_goz_paths", side_effect=lambda _pixologic_dir=None: __import__("plasticity_zbrush_bridge.goz_paths", fromlist=["default_goz_paths"]).default_goz_paths(pixologic_dir)), \
                 patch("plasticity_zbrush_bridge.cli.fetch_plasticity_mesh", return_value=result), \
                 patch("plasticity_zbrush_bridge.cli.subprocess.Popen") as popen:
                helper = import_from_plasticity_goz("localhost:8980", bridge_dir, "medium", zbrush_exe, script, 2.0)

            object_list = pixologic_dir / "GoZBrush" / "GoZ_ObjectList.txt"
            base = Path(object_list.read_text(encoding="utf-8").strip())
            self.assertEqual(base.name, "PZB_box")
            self.assertFalse(old_owned.exists())
            self.assertTrue(old_foreign.exists())
            self.assertTrue((Path(str(base) + ".ztn")).exists())
            mesh = read_goz(Path(str(base) + ".GoZ"))
            self.assertEqual(mesh.positions, [2, -6, 4])
            self.assertTrue(helper.ok)
            popen.assert_called_once_with([str(zbrush_exe), str(script)])


if __name__ == "__main__":
    unittest.main()
