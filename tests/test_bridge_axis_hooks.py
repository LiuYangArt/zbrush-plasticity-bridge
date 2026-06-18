import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from plasticity_zbrush_bridge.helper_commands import helper_import_from_plasticity, helper_send_to_plasticity
from plasticity_zbrush_bridge.obj_io import MeshData, read_obj, write_obj
from plasticity_zbrush_bridge.plasticity_protocol import ImportResult


class BridgeAxisHookTests(unittest.TestCase):
    def test_import_writes_zbrush_y_up_obj(self):
        result = ImportResult(MeshData("m", [1, 2, 3], [0, 0, 0], [3]), "file", 10, 20)
        with tempfile.TemporaryDirectory() as tmp:
            bridge_dir = Path(tmp)
            with patch("plasticity_zbrush_bridge.helper_commands.fetch_plasticity_mesh", return_value=result):
                helper_import_from_plasticity(bridge_dir, "localhost:8980", "medium", "tri")
            mesh = read_obj(bridge_dir / "plasticity_to_zbrush.obj")
            self.assertEqual(mesh.positions, [1, -3, 2])

    def test_import_clears_stale_obj_before_fetch(self):
        with tempfile.TemporaryDirectory() as tmp:
            bridge_dir = Path(tmp)
            obj_path = bridge_dir / "plasticity_to_zbrush.obj"
            obj_path.write_text("stale data", encoding="utf-8")
            with patch("plasticity_zbrush_bridge.helper_commands.fetch_plasticity_mesh", side_effect=RuntimeError("boom")):
                with self.assertRaises(RuntimeError):
                    helper_import_from_plasticity(bridge_dir, "localhost:8980", "medium", "tri")
            self.assertFalse(obj_path.exists())

    def test_send_puts_plasticity_z_up_mesh(self):
        with tempfile.TemporaryDirectory() as tmp:
            bridge_dir = Path(tmp)
            obj_path = bridge_dir / "zbrush_to_plasticity.obj"
            write_obj(obj_path, MeshData("m", [1, 3, 2], [0, 0, 0], [3]))
            (bridge_dir / "bridge_metadata.json").write_text("{}", encoding="utf-8")
            with patch("plasticity_zbrush_bridge.helper_commands.put_mesh", return_value=(10, 20)) as put_mesh:
                helper_send_to_plasticity(bridge_dir, "localhost:8980", obj_path)
        sent_mesh = put_mesh.call_args.args[1]
        self.assertEqual(sent_mesh.positions, [1, -2, 3])


if __name__ == "__main__":
    unittest.main()
