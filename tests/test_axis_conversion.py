import unittest

from plasticity_zbrush_bridge.axis_conversion import plasticity_to_zbrush_mesh, zbrush_obj_export_to_plasticity_mesh, zbrush_to_plasticity_mesh
from plasticity_zbrush_bridge.obj_io import MeshData


class AxisConversionTests(unittest.TestCase):
    def test_plasticity_z_up_becomes_zbrush_y_up(self):
        mesh = MeshData("m", [1, 2, 3], [0], [1])
        converted = plasticity_to_zbrush_mesh(mesh)
        self.assertEqual(converted.positions, [1, -3, 2])

    def test_zbrush_y_up_becomes_plasticity_z_up(self):
        mesh = MeshData("m", [1, -3, 2], [0], [1])
        converted = zbrush_to_plasticity_mesh(mesh)
        self.assertEqual(converted.positions, [1, 2, 3])

    def test_zbrush_obj_export_y_up_becomes_plasticity_z_up(self):
        mesh = MeshData("m", [1, 3, 2], [0], [1])
        converted = zbrush_obj_export_to_plasticity_mesh(mesh)
        self.assertEqual(converted.positions, [1, -2, 3])

    def test_round_trip_preserves_faces(self):
        mesh = MeshData("m", [0, 0, 0, 1, 2, 3, -4, 5, -6], [0, 1, 2], [3])
        converted = zbrush_to_plasticity_mesh(plasticity_to_zbrush_mesh(mesh))
        self.assertEqual(converted.positions, mesh.positions)
        self.assertEqual(converted.indices, mesh.indices)
        self.assertEqual(converted.sizes, mesh.sizes)

    def test_plasticity_to_zbrush_preserves_winding_handedness(self):
        mesh = MeshData("tri", [0, 0, 0, 1, 0, 0, 0, 1, 0], [0, 1, 2], [3])
        converted = plasticity_to_zbrush_mesh(mesh)
        self.assertEqual(converted.positions, [0, 0, 0, 1, 0, 0, 0, 0, 1])
        self.assertEqual(converted.indices, [0, 1, 2])


if __name__ == "__main__":
    unittest.main()
