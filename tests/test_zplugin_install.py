import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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
            (zplugs / "PlasticityZBrushBridge.zsc.bak-old").write_text("old backup", encoding="utf-8")
            result = install_zplugin(zplugs, bridge, python_exe=Path("C:/Python/python.exe"), server="localhost:8980")
            plugin_path = Path(result.plugin_source_path)
            config_path = Path(result.config_path)
            self.assertTrue(plugin_path.exists())
            self.assertEqual(plugin_path.name, "PlasticityZBrushBridge.txt")
            config = json.loads(config_path.read_text(encoding="utf-8"))
            self.assertEqual(config["server"], "localhost:8980")
            self.assertTrue((bridge / "commands").exists())
            self.assertTrue((bridge / "results").exists())
            self.assertTrue((zplugs / "PlasticityZBrushBridge" / "PlasticityZBrushBridge.dll").exists())
            import_script_path = zplugs / "PlasticityZBrushBridge" / "PlasticityZBrushBridge_Import.txt"
            self.assertTrue(import_script_path.exists())
            import_script_text = import_script_path.read_text(encoding="utf-8")
            self.assertIn("PZBDeleteSubToolsByStableIDSet", import_script_text)
            self.assertIn("delete_stable_set_start", import_script_text)
            self.assertIn("delete_stable_set_done", import_script_text)
            self.assertIn("delete_old_prefix_scan_start", import_script_text)
            self.assertNotIn("PZBDeleteSubToolsByStableID,", import_script_text)
            self.assertFalse((zplugs / "PlasticityZBrushBridge" / "PlasticityZBrushBridge_Import.zsc").exists())
            self.assertFalse((bridge / "PlasticityZBrushBridge_Import.txt").exists())
            self.assertFalse((bridge / "PlasticityZBrushBridge_Import.zsc").exists())
            self.assertTrue((bridge / "commands" / "open_log.cmd").exists())
            launcher = bridge / "bridge_helper.cmd"
            self.assertTrue(launcher.exists())
            launcher_text = launcher.read_text(encoding="utf-8")
            self.assertIn("python.exe", launcher_text)
            self.assertIn("start ", launcher_text)
            self.assertIn("/B", launcher_text)
            self.assertIn("bridge_helper_invocations.log", launcher_text)
            self.assertIn("bridge_helper_stderr.log", launcher_text)
            self.assertIn("-m plasticity_zbrush_bridge %*", launcher_text)
            plugin_text = plugin_path.read_text(encoding="utf-8")
            self.assertIn("open_log.cmd", plugin_text)
            self.assertNotIn("Import Written GoZ", plugin_text)
            self.assertNotIn("Debug UI Ping", plugin_text)
            self.assertNotIn("Debug Helper Ping", plugin_text)
            self.assertNotIn("Debug Async Ping", plugin_text)
            self.assertNotIn("Debug Rust DLL Ping", plugin_text)
            self.assertFalse((bridge / "commands" / "debug_ping.cmd").exists())
            self.assertFalse((bridge / "commands" / "debug_async_ping.cmd").exists())
            self.assertIn("PlasticityZBrushBridge/PlasticityZBrushBridge.dll", plugin_text.replace("\\", "/"))
            self.assertNotIn("ZBRUSH_ZSTARTUP", plugin_text)
            self.assertNotIn(str(zplugs), plugin_text)
            self.assertIn("pzb_send_to_plasticity", plugin_text)
            self.assertNotIn("PlasticityZBrushBridge_v2.dll", plugin_text)
            self.assertIn("FileExecute,rustDllPath", plugin_text)
            self.assertIn("pzb_ensure_bridge_dir", plugin_text)
            self.assertLess(plugin_text.index("pzb_ensure_bridge_dir"), plugin_text.index("VarSave,rustDllPath,rustDllPathFile"))
            self.assertIn("VarSave,rustDllPath,rustDllPathFile", plugin_text)
            self.assertIn("rust_dll_path.zvr", plugin_text)
            self.assertIn("PZBSaveRefacetState", plugin_text)
            self.assertIn("PZBLoadRefacetState", plugin_text)
            self.assertIn("refacet_state_v2.zvr", plugin_text)
            self.assertIn("refacet_state_version.zvr", plugin_text)
            self.assertIn("refacet_cleanup.zvr", plugin_text)
            self.assertIn("ZPUBLIC_ZPluginData/PlasticityZBrushBridge/", plugin_text)
            self.assertIn(r"C:\Users\Public\Documents\PlasticityZBrushBridge\refacet_state.zvr", plugin_text)
            self.assertIn("refacet_args", plugin_text)
            self.assertIn("[VarDef,pzbRefacetFacetType,2]", plugin_text)
            self.assertIn('ZPlugin:Plasticity Bridge:Refacet Options:Facet Type",2,1,1,2,"1 Tri, 2 Quad"', plugin_text)
            self.assertIn('ZPlugin:Plasticity Bridge:Quality",2,1,1,5,"1 Draft, 2 Normal, 3 High, 4 Ultra, 5 Extreme"', plugin_text)
            self.assertIn('ZPlugin:Plasticity Bridge:Import Scale",2,1,1,4,"1 = 0.1, 2 = 1, 3 = 10, 4 = 100"', plugin_text)
            self.assertIn("import_scale.zvr", plugin_text)
            self.assertIn("PZBSaveImportScale", plugin_text)
            self.assertIn("PZBLoadImportScale", plugin_text)
            self.assertIn("v1.2.0  by LiuYang", plugin_text)
            self.assertIn('pzb_import_from_plasticity",[StrMerge,bridgeDir', plugin_text)
            self.assertIn("pzbSceneSubToolIDs],pzbImportScale", plugin_text)
            self.assertIn('pzb_import_from_plasticity_auto_refacet",pzbRefacetArgs,pzbImportScale', plugin_text)
            self.assertIn('pzb_reimport_active_from_plasticity",[StrMerge', plugin_text)
            self.assertIn('pzbActiveSubToolID],pzbImportScale', plugin_text)
            self.assertIn('pzb_refacet_from_plasticity",pzbRefacetArgs,pzbImportScale', plugin_text)
            self.assertIn('ZPlugin:Plasticity Bridge:Reimport Active', plugin_text)
            self.assertIn('pzb_reimport_active_from_plasticity', plugin_text)
            self.assertIn('ZPlugin:Plasticity Bridge:Refacet Active', plugin_text)
            self.assertIn('ZPlugin:Plasticity Bridge:Refacet All', plugin_text)
            self.assertIn(',,.5,,,.18]\n[IButton,"ZPlugin:Plasticity Bridge:Refacet All', plugin_text)
            self.assertIn('PZBApplyRefacetStateToUI', plugin_text)
            self.assertNotIn("3 Ngon", plugin_text)
            self.assertNotIn("Convex Ngons", plugin_text)
            self.assertIn("Optimize + Weld", plugin_text)
            self.assertIn("PZBRefacetCleanupRequest", plugin_text)
            self.assertIn("pzbAutoRefacet", plugin_text)
            self.assertIn("PZBRefacetState(21)", plugin_text)
            self.assertIn("PZBRefacetStateVersion(0),3", plugin_text)
            self.assertIn('ZPlugin:Plasticity Bridge:Auto Refacet', plugin_text)
            self.assertIn('pzb_import_from_plasticity_auto_refacet', plugin_text)
            for line in plugin_text.splitlines():
                if ("ZPlugin:Plasticity Bridge:Refacet Options:" in line or "ZPlugin:Plasticity Bridge:Auto Refacet" in line) and "PZBSaveRefacetState" in line:
                    self.assertIn("PZBLoadRefacetState", line)
            self.assertNotIn("helper-send-to-plasticity", plugin_text)
            self.assertIn('[ISet,"Tool:Geometry:SDiv",[IGetMin,"Tool:Geometry:SDiv"]]', plugin_text)
            self.assertIn('[ISet,"Tool:Geometry:SDiv",currentSDiv]', plugin_text)
            self.assertNotIn("--no-launch-zbrush", plugin_text)
            self.assertNotIn("PZBWaitAndImportGoZ", plugin_text)
            self.assertNotIn("[Delay,0.5]", plugin_text)
            self.assertEqual(Path(config["import_script_path"]).name, "PlasticityZBrushBridge_Import.txt")
            self.assertEqual(Path(config["import_script_path"]).parent, zplugs / "PlasticityZBrushBridge")
            self.assertTrue(Path(config["import_script_path"]).exists())
            self.assertIn("PlasticityZBrushBridge/PlasticityZBrushBridge_Import.txt", plugin_text.replace("\\", "/"))
            self.assertIn('[FileNameResolvePath,"PlasticityZBrushBridge/PlasticityZBrushBridge_Import.txt"]', plugin_text)
            self.assertNotIn('[StrMerge,bridgeDir,"PlasticityZBrushBridge_Import.txt"]', plugin_text)
            self.assertNotIn("--launch-zbrush-import", plugin_text)
            self.assertFalse((zplugs / "ZBrushPlasticityBridge.txt").exists())
            self.assertFalse((zplugs / "PlasticityZBrushBridge.zsc").exists())
            self.assertEqual(len(list(zplugs.glob("ZBrushPlasticityBridge.txt.bak-*"))), 0)
            self.assertEqual(len(list(zplugs.glob("PlasticityZBrushBridge.zsc.bak-*"))), 0)


    def test_install_writes_actionable_plasticity_connection_failure_notes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            zplugs = root / "ZPlugs64"
            bridge = root / "bridge"
            zplugs.mkdir()

            result = install_zplugin(
                zplugs,
                bridge,
                python_exe=Path("C:/Python/python.exe"),
                server="localhost:8980",
            )
            plugin_text = Path(result.plugin_source_path).read_text(encoding="utf-8")

            for action in ("Import", "Reimport", "Refacet", "Send"):
                self.assertIn(f'[VarSet,pzbFailureOp,"{action}"]', plugin_text)
            self.assertIn("could not connect to Plasticity server", plugin_text)
            self.assertIn("Plasticity is connected, but returned no visible or available mesh objects", plugin_text)
            self.assertIn("failed while fetching/refaceting mesh from Plasticity", plugin_text)
            self.assertIn("Start Plasticity, enable server, confirm port 8980.", plugin_text)
            self.assertIn("last_failure_message.txt", plugin_text)
            self.assertIn("Technical: ", plugin_text)
            self.assertNotIn("Rust DLL import failed result=", plugin_text)
            self.assertNotIn("Active reimport failed result=", plugin_text)
            self.assertNotIn("Refacet failed result=", plugin_text)
            self.assertNotIn("Rust DLL send failed result=", plugin_text)

    def test_install_default_bridge_dir_uses_zbrush_plugin_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            public = root / "Public"
            zbrush_root = root / "ZBrush 2031"
            zplugs = zbrush_root / "ZStartup" / "ZPlugs64"
            zplugs.mkdir(parents=True)
            with mock.patch.dict(os.environ, {"PUBLIC": str(public)}):
                result = install_zplugin(zplugs, python_exe=Path("C:/Python/python.exe"), server="localhost:8980")
            config = json.loads(Path(result.config_path).read_text(encoding="utf-8"))
            self.assertIn("ZBrushData2031", config["bridge_dir"])
            self.assertIn("ZPluginData", config["bridge_dir"])
            self.assertTrue(Path(config["bridge_dir"]).exists())
            self.assertTrue(Path(config["bridge_dir"]).is_relative_to(public))
            plugin_text = Path(result.plugin_source_path).read_text(encoding="utf-8")
            expected_goz_project = (public / "Pixologic" / "GoZProjects" / "Default").resolve(strict=False).as_posix() + "/"
            expected_gozbrush = (public / "Pixologic" / "GoZBrush").resolve(strict=False).as_posix() + "/"
            self.assertIn(f'[VarDef,GoZProjectsPath,"{expected_goz_project}"]', plugin_text)
            self.assertIn(f'[VarDef,GoZBrushPath,"{expected_gozbrush}"]', plugin_text)
            self.assertEqual(Path(config["import_script_path"]).parent, zplugs / "PlasticityZBrushBridge")
            self.assertEqual(Path(config["import_script_path"]).name, "PlasticityZBrushBridge_Import.txt")
            self.assertTrue(Path(config["import_script_path"]).exists())

    def test_install_default_bridge_dir_uses_maxon_profile_plugin_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            public = root / "Public"
            maxon_root = root / "Maxon" / "Maxon ZBrush 2024_F3C8B4C4"
            zplugs = maxon_root / "ZStartup" / "ZPlugs64"
            zplugs.mkdir(parents=True)
            with mock.patch.dict(os.environ, {"PUBLIC": str(public)}):
                result = install_zplugin(zplugs, python_exe=Path("C:/Python/python.exe"), server="localhost:8980")
            config = json.loads(Path(result.config_path).read_text(encoding="utf-8"))
            bridge_dir = Path(config["bridge_dir"])
            plugin_text = Path(result.plugin_source_path).read_text(encoding="utf-8")
            self.assertEqual(bridge_dir, maxon_root / "PluginData" / "PlasticityZBrushBridge")
            self.assertTrue(bridge_dir.exists())
            self.assertFalse(bridge_dir.is_relative_to(public))
            self.assertIn("PlasticityZBrushBridge/PlasticityZBrushBridge.dll", plugin_text.replace("\\", "/"))
            self.assertEqual(Path(config["import_script_path"]).parent, zplugs / "PlasticityZBrushBridge")
            self.assertEqual(Path(config["import_script_path"]).name, "PlasticityZBrushBridge_Import.txt")
            self.assertTrue(Path(config["import_script_path"]).exists())
            self.assertNotIn(str(zplugs), plugin_text)
            self.assertNotIn("ZBRUSH_ZSTARTUP", plugin_text)

    def test_install_default_bridge_dir_uses_documented_maxon_hash_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            public = root / "Public"
            maxon_root = root / "Maxon" / "ZBrush_F3C8B4C4"
            zplugs = maxon_root / "ZStartup" / "ZPlugs64"
            zplugs.mkdir(parents=True)
            with mock.patch.dict(os.environ, {"PUBLIC": str(public)}):
                result = install_zplugin(zplugs, python_exe=Path("C:/Python/python.exe"), server="localhost:8980")
            config = json.loads(Path(result.config_path).read_text(encoding="utf-8"))
            self.assertEqual(Path(config["bridge_dir"]), maxon_root / "PluginData" / "PlasticityZBrushBridge")
            plugin_text = Path(result.plugin_source_path).read_text(encoding="utf-8")
            self.assertIn("PlasticityZBrushBridge/PlasticityZBrushBridge.dll", plugin_text.replace("\\", "/"))
            self.assertNotIn(str(zplugs), plugin_text)


if __name__ == "__main__":
    unittest.main()
