import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from plasticity_zbrush_bridge.zplugin_install import install_zplugin_2026_python


class ZPlugin2026PythonInstallTests(unittest.TestCase):
    def test_install_writes_python_plugin_config_dll_and_plugin_path_without_2022_txt(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            public = root / "Public"
            plugin_dir = root / "Maxon ZBrush 2026" / "PythonPlugins" / "PlasticityZBrushBridge2026"
            bridge = root / "bridge2026"

            with mock.patch.dict(os.environ, {"PUBLIC": str(public), "ZBRUSH_PLUGIN_PATH": str(plugin_dir), "PYTHONPATH": ""}):
                result = install_zplugin_2026_python(
                    plugin_dir,
                    bridge,
                    server="localhost:8980",
                    quality="high",
                    update_user_env=False,
                )

            plugin_path = Path(result.plugin_source_path)
            config_path = Path(result.config_path)
            rust_dll_path = Path(result.rust_dll_path)
            self.assertEqual(plugin_path.name, "plasticity_zbrush_bridge_2026.py")
            self.assertTrue(plugin_path.exists())
            self.assertTrue(config_path.exists())
            self.assertTrue(rust_dll_path.exists())
            self.assertEqual(result.zbrush_plugin_path, "")
            self.assertIn(str(plugin_dir), result.pythonpath)
            self.assertTrue((plugin_dir / "init.py").exists())
            self.assertFalse((plugin_dir / "PlasticityZBrushBridge.txt").exists())
            self.assertFalse((plugin_dir / "PlasticityZBrushBridge_Import.txt").exists())
            self.assertTrue((bridge / "results").exists())

            config = json.loads(config_path.read_text(encoding="utf-8"))
            self.assertEqual(config["server"], "localhost:8980")
            self.assertEqual(config["quality"], "high")
            self.assertEqual(Path(config["bridge_dir"]), bridge)
            self.assertEqual(Path(config["rust_dll_path"]), rust_dll_path)
            self.assertEqual(config["zbrush_plugin_path_env"], "ZBRUSH_PLUGIN_PATH")
            self.assertEqual(config["pythonpath_env"], "PYTHONPATH")

            plugin_text = plugin_path.read_text(encoding="utf-8")
            self.assertIn('PLUGIN_ROOT = "ZPlugin"', plugin_text)
            self.assertIn('PLUGIN_PALETTE = f"{PLUGIN_ROOT}:Plasticity Bridge 2026"', plugin_text)
            self.assertIn("add_subpalette(PLUGIN_PALETTE, 0)", plugin_text)
            self.assertIn("pzb_import_from_plasticity", plugin_text)
            self.assertIn("import_from_plasticity_2026.json", plugin_text)

    def test_install_appends_to_existing_plugin_path_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            plugin_dir = root / "plugin"
            bridge = root / "bridge"
            existing = str(root / "existing")

            with mock.patch.dict(os.environ, {"ZBRUSH_PLUGIN_PATH": str(plugin_dir), "PYTHONPATH": existing}):
                first = install_zplugin_2026_python(plugin_dir, bridge, update_user_env=False)
                second = install_zplugin_2026_python(plugin_dir, bridge, update_user_env=False)

            self.assertEqual(first.zbrush_plugin_path, "")
            self.assertEqual(second.zbrush_plugin_path, "")
            self.assertEqual(first.pythonpath, f"{existing};{plugin_dir}")
            self.assertEqual(second.pythonpath, first.pythonpath)


if __name__ == "__main__":
    unittest.main()