import unittest

from backend.analysis.enrichment import enrich_feature
from backend.models.contact import Contact
from backend.models.fault import Fault


class FaultOrientationTests(unittest.TestCase):
    def make_fault(self, points, attributes=None):
        return Fault(
            fault_id="F_TEST",
            layer="FAULT",
            source_file="orientation-test",
            geometry={"type": "POLYLINE", "points": points},
            attributes=attributes,
        )

    def test_computes_orientation_for_non_collinear_plane_samples(self):
        points = [
            [0, -10, 0],
            [0, 10, 0],
            [10, -10, -10],
            [10, 10, -10],
        ]

        fault = enrich_feature(self.make_fault(points))

        self.assertEqual(fault.attributes["orientation_status"], "computed_unvalidated")
        self.assertAlmostEqual(fault.attributes["strike"], 0, places=6)
        self.assertAlmostEqual(fault.attributes["dip"], 45, places=6)
        self.assertAlmostEqual(fault.attributes["dip_direction"], 90, places=6)
        self.assertFalse(fault.attributes["orientation_quality"]["near_horizontal"])
        self.assertAlmostEqual(fault.attributes["orientation_quality"]["z_span_m"], 10.0)
        self.assertFalse(
            fault.attributes["orientation_quality"]["ground_truth_validated"]
        )

    def test_does_not_fit_plane_to_collinear_trace_points(self):
        fault = enrich_feature(
            self.make_fault([[0, 0, 0], [1, 1, 1], [2, 2, 2]])
        )

        self.assertEqual(fault.attributes["orientation_status"], "not_computed")
        self.assertEqual(
            fault.attributes["orientation_reason"],
            "collinear_points",
        )

    def test_does_not_fit_plane_with_only_two_points(self):
        fault = enrich_feature(self.make_fault([[0, 0, 0], [1, 1, 1]]))

        self.assertEqual(fault.attributes["orientation_status"], "not_computed")
        self.assertEqual(
            fault.attributes["orientation_reason"],
            "requires_at_least_three_points",
        )

    def test_rejects_flat_single_elevation_trace_with_insufficient_z_span(self):
        fault = enrich_feature(
            self.make_fault([[0, 0, 1135.0], [10, 0, 1135.0], [10, 10, 1135.05]])
        )

        self.assertEqual(fault.attributes["orientation_status"], "not_computed")
        self.assertEqual(
            fault.attributes["orientation_reason"],
            "insufficient_elevation_range",
        )

    def test_flags_near_horizontal_plane_and_computes_contact_orientation(self):
        near_horizontal = enrich_feature(
            self.make_fault([[0, 0, 0.0], [20, 0, 0.0], [0, 20, -0.6], [20, 20, -0.6]])
        )
        self.assertEqual(
            near_horizontal.attributes["orientation_status"],
            "computed_unvalidated",
        )
        self.assertLess(near_horizontal.attributes["dip"], 5.0)
        self.assertTrue(
            near_horizontal.attributes["orientation_quality"]["near_horizontal"]
        )

        contact = enrich_feature(
            Contact(
                contact_id="K_TEST",
                layer="KONTAK_HAT",
                source_file="orientation-test",
                geometry={
                    "type": "POLYLINE",
                    "points": [[0, -10, 0], [0, 10, 0], [10, -10, -10], [10, 10, -10]],
                },
            )
        )
        self.assertEqual(
            contact.attributes["orientation_status"],
            "computed_unvalidated",
        )
        self.assertAlmostEqual(contact.attributes["strike"], 0.0, places=6)
        self.assertAlmostEqual(contact.attributes["dip"], 45.0, places=6)

    def test_vertical_plane_uses_acute_dihedral_angle_against_opposite_datamine_direction(self):
        fault = enrich_feature(
            self.make_fault(
                [[0, -5, -1], [0, 5, -1], [0, -5, 1], [0, 5, 1]],
                attributes={
                    "field_code": "GV",
                    "datamine_strike": 180.0,
                    "datamine_dip": 90.0,
                },
            )
        )

        self.assertAlmostEqual(fault.attributes["dip"], 90.0, places=6)
        self.assertAlmostEqual(fault.attributes["angular_error_deg"], 0.0, places=6)


if __name__ == "__main__":
    unittest.main()
