import unittest

from backend.config import SPATIAL_REFERENCE
from backend.models.fault import Fault


class FaultModelTests(unittest.TestCase):
    def test_builds_fault_from_common_feature_geometry(self):
        points = [[0, 0, 0], [1, 0, -1], [0, 1, 0]]
        fault = Fault(
            fault_id="F001",
            layer="FAY_HAT",
            source_file="fay_gruplu.dxf",
            geometry={
                "type": "POLYLINE",
                "points": points,
                "z_source": "vertex_coordinate",
            },
            attributes={"field_code": "G1"},
            relations=[],
            spatial_reference=SPATIAL_REFERENCE,
        )

        self.assertEqual(fault.id, "F001")
        self.assertEqual(fault.points, points)
        self.assertEqual(fault.attributes["field_code"], "G1")
        self.assertEqual(fault.spatial_reference, SPATIAL_REFERENCE)


if __name__ == "__main__":
    unittest.main()
