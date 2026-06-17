import json
import tempfile
import unittest
from pathlib import Path

from plasticity_zbrush_bridge.zplugin_install import install_zplugin


class ZPluginInstallTests(unittest.TestCase):
    def test_install_writes_plugin_and_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            zplugs = root / "ZPlugs64"
            bridge = root / "bridge"
            zplugs.mkdir()
            (zplugs / "ZBrushPlasticityBridge.txt").write_text("legacy", encoding="utf-8")
            (zplugs / "PlasticityZBrushBridge.zsc").write_text("invalid", encoding="utf-8")
            result = install_zplugin(zplugs, bridge, python_exe=Path("C:/Python/python.exe"), server="localhost:8980")
            plugin_path = Path(result.plugin_source_path)
            config_path = Path(result.config_path)
            self.assertTrue(plugin_path.exists())
            self.assertEqual(plugin_path.name, "PlasticityZBrushBridge.txt")
            config = json.loads(config_path.read_text(encoding="utf-8"))
            self.assertEqual(config["server"], "localhost:8980")
            self.assertTrue((bridge / "commands").exists())
            self.assertTrue((bridge / "results").exists())
            self.assertFalse((zplugs / "ZBrushPlasticityBridge.txt").exists())
            self.assertFalse((zplugs / "PlasticityZBrushBridge.zsc").exists())
            self.assertEqual(len(list(zplugs.glob("ZBrushPlasticityBridge.txt.bak-*"))), 1)
            self.assertEqual(len(list(zplugs.glob("PlasticityZBrushBridge.zsc.bak-*"))), 1)


if __name__ == "__main__":
    unittest.main()
