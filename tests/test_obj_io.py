import tempfile
import unittest
from pathlib import Path

from plasticity_zbrush_bridge.obj_io import MeshData, read_obj, write_obj


class ObjIoTests(unittest.TestCase):
    def test_read_obj_supports_slash_faces_and_ngon(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "mesh.obj"
            path.write_text(
                "o Tool Name\n"
                "v 0 0 0\n"
                "v 1 0 0\n"
                "v 1 1 0\n"
                "v 0 1 0\n"
                "f 1/2/3 2/2/3 3/2/3\n"
                "f 1//1 2//1 3//1 4//1\n",
                encoding="utf-8",
            )
            mesh = read_obj(path)
            self.assertEqual(mesh.name, "Tool Name")
            self.assertEqual(mesh.sizes, [3, 4])
            self.assertEqual(mesh.indices, [0, 1, 2, 0, 1, 2, 3])

    def test_write_obj_uses_one_based_indices(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "out.obj"
            write_obj(path, MeshData("m", [0, 0, 0, 1, 0, 0, 0, 1, 0], [0, 1, 2], [3]))
            self.assertIn("f 1 2 3", path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
