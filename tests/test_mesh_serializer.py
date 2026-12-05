import math
import unittest

import numpy as np

from backend.modeling.implicit_engine import ImplicitModelEngine
from backend.modeling.mesh_serializer import MESH3D_KEYS, mesh3d_from_surface, serialize_model
from backend.models.contact import Contact
from backend.models.fault import Fault


class Mesh3dConversionTests(unittest.TestCase):
    def test_drops_non_finite_vertices_and_remaps_triangles(self):
        vertices = [
            [0.0, 0.0, 0.0],
            [1.0, 0.0, 0.0],
            [0.0, 1.0, math.nan],
            [0.0, 1.0, 0.0],
            [1.0, 1.0, math.inf],
        ]
        triangles = [
            [0, 1, 2],
            [0, 1, 3],
            [1, 3, 4],
        ]

        mesh = mesh3d_from_surface(vertices, triangles)

        self.assertEqual(list(mesh.keys()), list(MESH3D_KEYS))
        self.assertEqual(mesh["x"], [0.0, 1.0, 0.0])
        self.assertEqual(mesh["y"], [0.0, 0.0, 1.0])
        self.assertEqual(mesh["z"], [0.0, 0.0, 0.0])
        self.assertEqual(mesh["i"], [0])
        self.assertEqual(mesh["j"], [1])
        self.assertEqual(mesh["k"], [2])
        self.assertTrue(all(math.isfinite(value) for axis in ("x", "y", "z") for value in mesh[axis]))


class SerializeModelTests(unittest.TestCase):
    def test_serializes_solved_fault_and_contact_meshes(self):
        fault = Fault(
            fault_id="F1",
            layer="FAULT",
            source_file="mesh-test",
            geometry={
                "type": "POLYLINE",
                "points": [[0.0, 0.0, 0.0], [20.0, 0.0, 0.0], [0.0, 0.0, 10.0], [20.0, 0.0, 10.0]],
            },
            attributes={"dip": 90.0, "dip_direction": 90.0, "nx": 0.0, "ny": 1.0, "nz": 0.0},
        )
        contact = Contact(
            contact_id="K1",
            layer="KONTAK",
            source_file="mesh-test",
            geometry={
                "type": "POLYLINE",
                "points": [[0.0, -5.0, 5.0], [20.0, -5.0, 5.0], [0.0, 5.0, 5.0], [20.0, 5.0, 5.0]],
            },
            attributes={"dip": 0.0, "dip_direction": 0.0, "nx": 0.0, "ny": 0.0, "nz": 1.0, "val": 1.0},
        )
        model = ImplicitModelEngine(nelements=800).build(faults=[fault], contacts=[contact])

        payload = serialize_model(model)
        kinds = {mesh["feature_name"]: mesh["kind"] for mesh in payload["meshes"]}

        self.assertEqual(kinds["F1"], "fault")
        self.assertEqual(kinds["K1"], "contact")
        for mesh in payload["meshes"]:
            self.assertGreater(len(mesh["x"]), 0)
            self.assertEqual(len(mesh["x"]), len(mesh["y"]))
            self.assertEqual(len(mesh["y"]), len(mesh["z"]))
            self.assertEqual(len(mesh["i"]), len(mesh["j"]))
            self.assertEqual(len(mesh["j"]), len(mesh["k"]))
            self.assertTrue(np.isfinite(mesh["x"]).all())
            self.assertLess(max(mesh["i"] + mesh["j"] + mesh["k"]), len(mesh["x"]))


if __name__ == "__main__":
    unittest.main()
