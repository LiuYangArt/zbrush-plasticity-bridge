import json
import tempfile
import unittest
from pathlib import Path

from plasticity_zbrush_bridge.cli import run_main
from plasticity_zbrush_bridge.release_package import package_zplugin_release


class ReleasePackageTests(unittest.TestCase):
    def test_package_release_copies_compiled_plugin_without_txt_sources(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            zplugs = root / "ZPlugs64"
            resources = zplugs / "PlasticityZBrushBridge"
            output = root / "release-output"
            resources.mkdir(parents=True)
            (zplugs / "PlasticityZBrushBridge.zsc").write_bytes(b"main zsc")
            (zplugs / "PlasticityZBrushBridge.txt").write_text("main source", encoding="utf-8")
            (resources / "PlasticityZBrushBridge.dll").write_bytes(b"dll")
            (resources / "PlasticityZBrushBridge_Import.zsc").write_bytes(b"import zsc")
            (resources / "PlasticityZBrushBridge_Import.txt").write_text("import source", encoding="utf-8")

            result = package_zplugin_release(zplugs, output, "test-release")
            package_dir = Path(result.package_dir)

            self.assertTrue((package_dir / "PlasticityZBrushBridge.zsc").exists())
            self.assertTrue((package_dir / "PlasticityZBrushBridge" / "PlasticityZBrushBridge.dll").exists())
            self.assertTrue((package_dir / "PlasticityZBrushBridge" / "PlasticityZBrushBridge_Import.zsc").exists())
            self.assertFalse((package_dir / "PlasticityZBrushBridge.txt").exists())
            self.assertFalse((package_dir / "PlasticityZBrushBridge" / "PlasticityZBrushBridge_Import.txt").exists())
            self.assertEqual(
                result.copied_files,
                [
                    "PlasticityZBrushBridge.zsc",
                    "PlasticityZBrushBridge/PlasticityZBrushBridge.dll",
                    "PlasticityZBrushBridge/PlasticityZBrushBridge_Import.zsc",
                ],
            )
            manifest = json.loads((package_dir / "release_manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["copy_contents_to"], "ZBrush ZStartup/ZPlugs64")
            self.assertIn("PlasticityZBrushBridge.txt", manifest["excluded_source_files"])

    def test_package_release_requires_compiled_import_script(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            zplugs = root / "ZPlugs64"
            resources = zplugs / "PlasticityZBrushBridge"
            resources.mkdir(parents=True)
            (zplugs / "PlasticityZBrushBridge.zsc").write_bytes(b"main zsc")
            (resources / "PlasticityZBrushBridge.dll").write_bytes(b"dll")

            with self.assertRaises(FileNotFoundError) as caught:
                package_zplugin_release(zplugs, root / "release-output", "test-release")

            self.assertIn("Compile the plugin in ZBrush 2022 first", str(caught.exception))
            self.assertIn("PlasticityZBrushBridge_Import.zsc", str(caught.exception))

    def test_package_release_cli_writes_result_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            zplugs = root / "ZPlugs64"
            resources = zplugs / "PlasticityZBrushBridge"
            resources.mkdir(parents=True)
            (zplugs / "PlasticityZBrushBridge.zsc").write_bytes(b"main zsc")
            (resources / "PlasticityZBrushBridge.dll").write_bytes(b"dll")
            (resources / "PlasticityZBrushBridge_Import.zsc").write_bytes(b"import zsc")

            code = run_main(
                [
                    "package-release",
                    "--zplugs64-dir",
                    str(zplugs),
                    "--output-root",
                    str(root / "release-output"),
                    "--package-name",
                    "cli-release",
                ]
            )

            self.assertEqual(code, 0)
            self.assertTrue((root / "release-output" / "cli-release" / "release_manifest.json").exists())


if __name__ == "__main__":
    unittest.main()