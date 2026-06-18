
import tempfile
import unittest
from pathlib import Path

from plasticity_zbrush_bridge.goz_install import install_goz_app


class GoZInstallTests(unittest.TestCase):
    def test_install_writes_required_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = install_goz_app(Path(tmp), python_exe=Path("C:/Python/python.exe"))
            self.assertTrue(paths.app_info_path.exists())
            self.assertTrue(paths.app_config_path.exists())
            self.assertTrue(paths.app_icon_path.exists())
            self.assertEqual(paths.application_path.read_text(encoding="utf-8"), "PlasticityZBrushBridge")
            self.assertIn("GoZProjects/Default/", paths.project_path_file.read_text(encoding="utf-8"))
            self.assertIn("IMPORT_AS_SUBTOOL = TRUE", paths.zbrush_config_path.read_text(encoding="utf-8"))
            self.assertIn("SHOW_HELP_WINDOW = FALSE", paths.zbrush_config_path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
