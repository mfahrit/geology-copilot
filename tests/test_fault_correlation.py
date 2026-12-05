import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend import config
from backend.analysis.enrichment import enrich_feature
from backend.analysis.fault_correlation import (
    PRIORITY_1_SAME_LEVEL,
    PRIORITY_2_CROSS_LEVEL,
    PRIORITY_LEAVE_TO_GEOLOGIST,
    compare_faults,
    generate_fault_candidates,
    measure_correlation_validation,
)
from backend.config import SPATIAL_REFERENCE
from backend.dxf.export_json import export_faults
from backend.models.fault import Fault


class FaultCorrelationTests(unittest.TestCase):
    def make_fault(self, fault_id, x_offset=0):
        points = [
            [x_offset, -10, 0],
            [x_offset, 10, 0],
            [x_offset + 10, -10, -10],
            [x_offset + 10, 10, -10],
        ]
        return enrich_feature(
            Fault(
                fault_id=fault_id,
                layer="FAULT",
                source_file="correlation-test",
                geometry={"type": "POLYLINE", "points": points},
                spatial_reference=SPATIAL_REFERENCE,
            )
        )

    def test_returns_evidence_without_creating_relations(self):
        first = self.make_fault("F001")
        second = self.make_fault("F002", x_offset=100)

        candidates = generate_fault_candidates([first, second])

        self.assertEqual(len(candidates), 1)
        candidate = candidates[0]
        self.assertEqual(candidate["orientation"]["strike_difference_deg"], 0)
        self.assertEqual(candidate["orientation"]["dip_difference_deg"], 0)
        self.assertEqual(
            candidate["orientation"]["dip_direction_difference_deg"],
            0,
        )
        self.assertGreater(candidate["geometry"]["centroid_distance_m"], 0)
        self.assertEqual(candidate["review_status"], "review_required")
        self.assertEqual(
            candidate["priority_tier"],
            PRIORITY_LEAVE_TO_GEOLOGIST,
        )
        self.assertFalse(candidate["automatic_relation"])
        self.assertEqual(first.relations, [])
        self.assertEqual(second.relations, [])

    def test_rejects_features_with_different_spatial_references(self):
        first = self.make_fault("F001")
        second = self.make_fault("F002", x_offset=100)
        second.spatial_reference = dict(second.spatial_reference, crs="OTHER")

        with self.assertRaisesRegex(ValueError, "different spatial reference"):
            compare_faults(first, second)

    def test_rejects_unknown_spatial_reference(self):
        first = self.make_fault("F001")
        second = self.make_fault("F002", x_offset=100)
        first.spatial_reference["crs"] = None
        second.spatial_reference["crs"] = None

        with self.assertRaisesRegex(ValueError, "known shared CRS"):
            compare_faults(first, second)

    def test_excludes_single_traces_from_plane_correlations(self):
        first = self.make_fault("F001")
        second = self.make_fault("F002", x_offset=100)
        single_trace = Fault(
            fault_id="FS001",
            layer="FAY_TEKIL",
            source_file="correlation-test",
            geometry={"type": "POLYLINE", "points": [[0, 0, 0], [1, 1, 1]]},
            attributes={"is_single_trace": True},
            spatial_reference=SPATIAL_REFERENCE,
        )

        candidates = generate_fault_candidates(
            [first, single_trace, second]
        )

        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["fault_a"], "F001")
        self.assertEqual(candidates[0]["fault_b"], "F002")
        with self.assertRaisesRegex(ValueError, "excluded from plane correlations"):
            compare_faults(first, single_trace)

    def test_prioritizes_same_level_and_cross_level_at_inclusive_thresholds(self):
        same_level_a = self.make_vertical_fault(
            "F001",
            x=0,
            z=0,
            datamine_strike=0,
            datamine_dip=90,
        )
        same_level_b = self.make_vertical_fault(
            "F002",
            x=10,
            z=0,
            datamine_strike=20,
            datamine_dip=70,
        )
        same_level_z_boundary = self.make_vertical_fault(
            "F005",
            x=9,
            z=4,
            datamine_strike=20,
            datamine_dip=70,
        )
        cross_level_b = self.make_vertical_fault(
            "F003",
            x=15,
            z=12,
            datamine_strike=20,
            datamine_dip=70,
        )
        distant = self.make_vertical_fault(
            "F004",
            x=16,
            z=12,
            datamine_strike=20,
            datamine_dip=70,
        )

        same_level_candidate = compare_faults(same_level_a, same_level_b)
        same_level_z_candidate = compare_faults(
            same_level_a,
            same_level_z_boundary,
        )
        cross_level_candidate = compare_faults(same_level_a, cross_level_b)
        distant_candidate = compare_faults(same_level_a, distant)

        self.assertEqual(
            same_level_candidate["priority_tier"],
            PRIORITY_1_SAME_LEVEL,
        )
        self.assertEqual(
            same_level_z_candidate["priority_tier"],
            PRIORITY_1_SAME_LEVEL,
        )
        self.assertEqual(
            cross_level_candidate["priority_tier"],
            PRIORITY_2_CROSS_LEVEL,
        )
        self.assertEqual(
            distant_candidate["priority_tier"],
            PRIORITY_LEAVE_TO_GEOLOGIST,
        )
        evidence = cross_level_candidate["continuation_evidence"]
        self.assertEqual(
            evidence["orientation_source"],
            "datamine_field_measurements",
        )
        self.assertEqual(evidence["strike_difference_deg"], 20)
        self.assertEqual(evidence["dip_difference_deg"], 20)
        self.assertEqual(evidence["centroid_z_difference_m"], 12)
        self.assertAlmostEqual(
            evidence["plane_a_to_centroid_b_distance_m"],
            15,
        )
        self.assertAlmostEqual(
            evidence["plane_b_to_centroid_a_distance_m"],
            15,
        )
        self.assertAlmostEqual(
            evidence["plane_angle_difference_deg"],
            27.990891,
            places=5,
        )
        self.assertFalse(cross_level_candidate["automatic_relation"])

    def test_retains_all_703_real_main_fault_candidate_pairs(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = Path(temp_dir) / "faults.json"
            with patch.object(config, "FAULTS_JSON", output_path):
                features = export_faults()

        faults = [
            Fault(
                fault_id=feature["id"],
                layer=feature["layer"],
                source_file=feature["source_file"],
                geometry=feature["geometry"],
                attributes=feature["attributes"],
                relations=feature["relations"],
                spatial_reference=feature["spatial_reference"],
            )
            for feature in features
            if feature["layer"] == "FAY_HAT"
        ]
        candidates = generate_fault_candidates(faults)

        self.assertEqual(len(faults), 38)
        self.assertEqual(len(candidates), 703)
        self.assertEqual(
            candidates[0]["priority_tier"],
            PRIORITY_1_SAME_LEVEL,
        )
        self.assertEqual(
            sum(
                candidate["priority_tier"] == PRIORITY_1_SAME_LEVEL
                for candidate in candidates
            ),
            33,
        )
        self.assertEqual(
            sum(
                candidate["priority_tier"] == PRIORITY_2_CROSS_LEVEL
                for candidate in candidates
            ),
            62,
        )
        self.assertEqual(
            sum(
                candidate["priority_tier"] == PRIORITY_LEAVE_TO_GEOLOGIST
                for candidate in candidates
            ),
            608,
        )
        self.assertTrue(
            all(
                candidate["priority_tier"]
                in (
                    PRIORITY_1_SAME_LEVEL,
                    PRIORITY_2_CROSS_LEVEL,
                    PRIORITY_LEAVE_TO_GEOLOGIST,
                )
                for candidate in candidates
            )
        )

    def make_vertical_fault(
        self,
        fault_id,
        x,
        z,
        datamine_strike,
        datamine_dip,
    ):
        points = [
            [x, -1, z - 1],
            [x, 1, z - 1],
            [x, -1, z + 1],
            [x, 1, z + 1],
        ]
        return enrich_feature(
            Fault(
                fault_id=fault_id,
                layer="FAULT",
                source_file="correlation-test",
                geometry={"type": "POLYLINE", "points": points},
                attributes={
                    "datamine_strike": datamine_strike,
                    "datamine_dip": datamine_dip,
                },
                spatial_reference=SPATIAL_REFERENCE,
            )
        )


class CorrelationValidationTests(unittest.TestCase):
    def test_measures_precision_recall_and_false_matches(self):
        candidates = [
            {
                "fault_a": "F002",
                "fault_b": "F001",
                "priority_tier": PRIORITY_1_SAME_LEVEL,
                "automatic_relation": False,
            },
            {
                "fault_a": "F003",
                "fault_b": "F004",
                "priority_tier": PRIORITY_2_CROSS_LEVEL,
                "automatic_relation": False,
            },
            {
                "fault_a": "F005",
                "fault_b": "F006",
                "priority_tier": PRIORITY_LEAVE_TO_GEOLOGIST,
                "automatic_relation": False,
            },
            {
                "fault_a": "F007",
                "fault_b": "F008",
                "priority_tier": PRIORITY_LEAVE_TO_GEOLOGIST,
                "automatic_relation": False,
            },
        ]
        labels = [
            {"fault_a": "F001", "fault_b": "F002", "is_continuation": True},
            {"fault_a": "F004", "fault_b": "F003", "is_continuation": False},
            {"fault_a": "F005", "fault_b": "F006", "is_continuation": True},
            {"fault_a": "F008", "fault_b": "F007", "is_continuation": False},
        ]

        metrics = measure_correlation_validation(candidates, labels)

        self.assertEqual(metrics["precision"], 0.5)
        self.assertEqual(metrics["recall"], 0.5)
        self.assertEqual(metrics["true_positive_count"], 1)
        self.assertEqual(metrics["false_positive_count"], 1)
        self.assertEqual(metrics["false_negative_count"], 1)
        self.assertEqual(metrics["true_negative_count"], 1)
        self.assertEqual(
            metrics["false_matches"],
            [{"fault_a": "F003", "fault_b": "F004"}],
        )
        self.assertEqual(
            metrics["missed_continuations"],
            [{"fault_a": "F005", "fault_b": "F006"}],
        )
        self.assertFalse(metrics["automatic_relation"])
        self.assertEqual(
            metrics["threshold_calibration"],
            "unchanged_pending_field_review",
        )
        self.assertEqual(
            metrics["thresholds_m_or_deg"]["same_level_max_nearest_m"],
            10.0,
        )
        for candidate in candidates:
            self.assertFalse(candidate["automatic_relation"])

    def test_empty_labels_do_not_invent_scores(self):
        metrics = measure_correlation_validation([], [])

        self.assertEqual(metrics["labelled_validation_pair_count"], 0)
        self.assertIsNone(metrics["precision"])
        self.assertIsNone(metrics["recall"])
        self.assertEqual(metrics["false_matches"], [])

    def test_rejects_label_missing_from_candidates(self):
        with self.assertRaisesRegex(ValueError, "not present"):
            measure_correlation_validation(
                [],
                [
                    {
                        "fault_a": "F001",
                        "fault_b": "F002",
                        "is_continuation": True,
                    }
                ],
            )


if __name__ == "__main__":
    unittest.main()
