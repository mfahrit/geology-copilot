import unittest

from backend.analysis.fault_correlation import PRIORITY_1_SAME_LEVEL
from backend.modeling.fault_optimizer import (
    PRIMARY,
    SECONDARY,
    boxes_intersect,
    influence_ellipsoid,
    optimize_faults,
)
from backend.models.fault import Fault

_REFERENCE = {"crs": "EPSG:32635", "sources_share_reference": True}


def make_fault(fault_id, points, strike=0.0, dip=45.0, dip_direction=90.0):
    return Fault(
        fault_id=fault_id,
        layer="FAULT",
        source_file="optimizer-test",
        geometry={"type": "POLYLINE", "points": points},
        attributes={
            "strike": strike,
            "dip": dip,
            "dip_direction": dip_direction,
            "orientation_status": "computed_unvalidated",
        },
        spatial_reference=_REFERENCE,
    )


class InfluenceEllipsoidTests(unittest.TestCase):
    def test_axes_follow_trace_length_and_stay_ordered(self):
        fault = make_fault(
            "F_SHORT",
            [[0.0, 0.0, 0.0], [10.0, 0.0, 0.0]],
            dip=90.0,
        )

        ellipsoid = influence_ellipsoid(fault)

        self.assertEqual(ellipsoid["trace_length_m"], 10.0)
        self.assertEqual(ellipsoid["major_axis"], 5.0)
        self.assertEqual(ellipsoid["intermediate_axis"], 1.25)
        self.assertAlmostEqual(ellipsoid["minor_axis"], 0.125)
        self.assertGreaterEqual(ellipsoid["major_axis"], ellipsoid["intermediate_axis"])
        self.assertGreaterEqual(
            ellipsoid["intermediate_axis"],
            ellipsoid["minor_axis"],
        )

    def test_down_dip_extent_sets_intermediate_axis(self):
        fault = make_fault(
            "F_DIP",
            [[0.0, 0.0, 0.0], [20.0, 0.0, 0.0], [20.0, 0.0, 10.0]],
            dip=90.0,
        )

        ellipsoid = influence_ellipsoid(fault)

        self.assertEqual(ellipsoid["trace_length_m"], 30.0)
        self.assertEqual(ellipsoid["major_axis"], 15.0)
        self.assertEqual(ellipsoid["intermediate_axis"], 5.0)
        self.assertAlmostEqual(ellipsoid["minor_axis"], 0.5)


class OptimizeFaultsTests(unittest.TestCase):
    def test_classifies_by_median_length_and_limits_overprinting(self):
        long_fault = make_fault(
            "F_LONG",
            [[0.0, 0.0, 0.0], [100.0, 0.0, 0.0], [50.0, 1.0, 0.5]],
        )
        local_fault = make_fault(
            "F_LOCAL",
            [[40.0, 0.0, 0.0], [50.0, 0.5, 0.2]],
        )
        distant_fault = make_fault(
            "F_FAR",
            [[5000.0, 5000.0, 0.0], [5010.0, 5000.0, 0.0]],
        )
        mismatched = make_fault(
            "F_CROSS",
            [[40.0, -1.0, 0.0], [55.0, 1.0, 0.0]],
            strike=90.0,
            dip=80.0,
            dip_direction=0.0,
        )

        result = optimize_faults([long_fault, local_fault, distant_fault, mismatched])
        classes = {item["fault_id"]: item["size_class"] for item in result["faults"]}

        self.assertEqual(classes["F_LONG"], PRIMARY)
        self.assertEqual(classes["F_LOCAL"], SECONDARY)
        self.assertEqual(len(result["overprinting"]), 1)
        relation = result["overprinting"][0]
        self.assertEqual(relation["fault_a"], "F_LOCAL")
        self.assertEqual(relation["fault_b"], "F_LONG")
        self.assertEqual(relation["older_fault"], "F_LONG")
        self.assertEqual(relation["younger_fault"], "F_LOCAL")
        self.assertEqual(relation["priority_tier"], PRIORITY_1_SAME_LEVEL)
        self.assertTrue(relation["correlation_approved"])
        self.assertLess(result["faults"][1]["major_axis"], result["faults"][0]["major_axis"])

    def test_many_disjoint_faults_produce_no_overprinting(self):
        faults = [
            make_fault(
                f"F{index:03d}",
                [
                    [index * 100.0, 0.0, 0.0],
                    [index * 100.0 + 8.0, 0.0, 0.0],
                ],
            )
            for index in range(120)
        ]

        result = optimize_faults(faults)

        self.assertEqual(result["overprinting"], [])
        self.assertEqual(len(result["faults"]), 120)
        self.assertTrue(all(item["major_axis"] == 4.0 for item in result["faults"]))

    def test_touching_boxes_count_as_intersection(self):
        self.assertTrue(
            boxes_intersect(
                (0.0, 0.0, 0.0, 10.0, 1.0, 1.0),
                (10.0, 0.0, 0.0, 12.0, 1.0, 1.0),
            )
        )


if __name__ == "__main__":
    unittest.main()
