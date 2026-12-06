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

    def test_two_point_trace_keeps_plan_strike_without_a_dip(self):
        fault = enrich_feature(self.make_fault([[0, 0, 1115.0], [0, 10, 1115.0]]))

        self.assertEqual(fault.attributes["orientation_status"], "plan_strike_only")
        self.assertAlmostEqual(fault.attributes["strike"], 0.0, places=6)
        self.assertIsNone(fault.attributes["dip"])
        self.assertIsNone(fault.attributes["dip_direction"])
        self.assertNotIn(
            "plan_trace_assumed_vertical",
            fault.attributes["orientation_quality"],
        )
        self.assertTrue(fault.attributes["orientation_quality"]["plan_strike_only"])
        self.assertFalse(fault.attributes["orientation_quality"]["surface_eligible"])

    def test_flat_level_trace_is_plan_strike_only(self):
        fault = enrich_feature(
            self.make_fault([[0, 0, 1135.0], [10, 0, 1135.0], [20, 0, 1135.05]])
        )

        self.assertEqual(fault.attributes["orientation_status"], "plan_strike_only")
        self.assertIsNone(fault.attributes["dip"])
        self.assertTrue(fault.attributes["orientation_quality"]["plan_strike_only"])
        self.assertFalse(fault.attributes["orientation_quality"]["surface_eligible"])
        self.assertLess(fault.attributes["orientation_quality"]["z_span_m"], 0.5)

    def test_touching_segments_are_stitched_before_the_plane_fit(self):
        from backend.analysis.fault_orientation import (
            orient_stitched_traces,
            stitch_polylines,
        )

        segments = (
            [[0.0, 0.0, 0.0], [10.0, 0.0, 0.0]],
            [[10.02, 0.0, 0.0], [10.02, 0.0, 8.0]],
        )
        chains = stitch_polylines(segments)
        self.assertEqual(len(chains), 1)
        self.assertGreaterEqual(len(chains[0]), 3)

        fitted, flat = orient_stitched_traces(
            (
                segments[0],
                segments[1],
                [[0.0, 30.0, 5.0], [12.0, 30.0, 5.0]],
            )
        )
        self.assertEqual(fitted["orientation_status"], "computed_unvalidated")
        self.assertIsNotNone(fitted["dip"])
        self.assertEqual(flat["orientation_status"], "plan_strike_only")
        self.assertIsNone(flat["dip"])

    def test_vertical_two_point_segment_without_xy_span_stays_uncomputed(self):
        fault = enrich_feature(self.make_fault([[0, 0, 0], [0, 0, 10]]))

        self.assertEqual(fault.attributes["orientation_status"], "not_computed")
        self.assertEqual(
            fault.attributes["orientation_reason"],
            "requires_at_least_three_points",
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
