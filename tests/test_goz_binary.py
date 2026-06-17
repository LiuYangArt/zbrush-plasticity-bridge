
import tempfile
import unittest
from pathlib import Path

from plasticity_zbrush_bridge.goz_binary import read_goz, write_goz
from plasticity_zbrush_bridge.obj_io import MeshData


class GoZBinaryTests(unittest.TestCase):
    def test_round_trip_triangle_and_quad(self):
        mesh = MeshData(
            "tool",
            [0, 0, 0, 1, 0, 0, 1, 1, 0, 0, 1, 0],
            [0, 1, 2, 0, 1, 2, 3],
            [3, 4],
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "tool.GoZ"
            write_goz(path, mesh)
            parsed = read_goz(path)
        self.assertEqual(parsed.name, "tool")
        self.assertEqual(parsed.indices, mesh.indices)
        self.assertEqual(parsed.sizes, mesh.sizes)
        self.assertEqual(len(parsed.positions), len(mesh.positions))

    def test_rejects_ngon(self):
        mesh = MeshData("bad", [0, 0, 0] * 5, [0, 1, 2, 3, 4], [5])
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                write_goz(Path(tmp) / "bad.GoZ", mesh)


if __name__ == "__main__":
    unittest.main()
