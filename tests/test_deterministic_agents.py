import unittest

from backend.agents.chief_geologist import build_chief_geologist_report
from backend.agents.contact_agent import build_contact_report
from backend.agents.fault_agent import build_fault_report


def project_data():
    return {
        "features": [
            {
                "id": "F001",
                "type": "Fault",
                "vertex_count": 4,
                "attributes": {
                    "orientation_status": "computed_unvalidated",
                    "strike": 90.0,
                    "dip": 45.0,
                    "dip_direction": 180.0,
                    "orientation_quality": {"plane_fit_ratio": 0.9},
                },
            },
            {
                "id": "F002",
                "type": "Fault",
                "vertex_count": 4,
                "attributes": {
                    "orientation_status": "computed_unvalidated",
                    "strike": 95.0,
                    "dip": 47.0,
                    "dip_direction": 185.0,
                },
            },
            {
                "id": "K001",
                "type": "Contact",
                "vertex_count": 2,
                "geological_context": {
                    "unit_a": None,
                    "unit_b": None,
                    "contact_type": None,
                    "stratigraphic_order": None,
                    "interpretation_status": "unclassified",
                },
            },
        ],
        "fault_candidates": [
            {
                "candidate_id": "F001::F002",
                "fault_a": "F001",
                "fault_b": "F002",
                "orientation": {
                    "comparable": True,
                    "strike_difference_deg": 5.0,
                    "dip_difference_deg": 2.0,
                    "dip_direction_difference_deg": 5.0,
                },
                "geometry": {
                    "centroid_distance_m": 12.5,
                    "nearest_sample_distance_m": 3.0,
                    "z_interval_gap_m": 0.0,
                },
                "continuation_evidence": {
                    "orientation_source": "datamine_field_measurements",
                    "centroid_z_difference_m": 10.0,
                    "plane_to_centroid_distance_m": 3.0,
                },
                "priority_tier": "HIGH_PROBABILITY_CONTINUATION",
                "review_status": "review_required",
                "automatic_relation": False,
            }
        ],
        "fault_contact_candidates": [
            {
                "candidate_id": "F001::K001",
                "fault_id": "F001",
                "contact_id": "K001",
                "geometry_evidence": {
                    "centroid_distance_m": 8.0,
                    "nearest_sample_distance_m": 1.5,
                    "z_interval_gap_m": 0.0,
                },
                "contact_context_status": "unclassified",
                "review_status": "review_required",
                "relationship_type": "unclassified",
                "automatic_relation": False,
            }
        ],
    }


class DeterministicAgentTests(unittest.TestCase):
    def test_fault_claims_link_feature_ids_and_existing_metrics(self):
        report = build_fault_report(project_data())

        self.assertEqual(len(report["claims"]), 3)
        candidate_claim = report["claims"][-1]
        self.assertEqual(candidate_claim["feature_ids"], ["F001", "F002"])
        self.assertEqual(
            candidate_claim["metrics"]["centroid_distance_m"],
            12.5,
        )
        self.assertEqual(
            candidate_claim["metrics"]["priority_tier"],
            "HIGH_PROBABILITY_CONTINUATION",
        )
        self.assertFalse(
            project_data()["fault_candidates"][0]["automatic_relation"]
        )

    def test_contact_claim_does_not_infer_missing_geology(self):
        report = build_contact_report(project_data())

        context_claim, candidate_claim = report["claims"]
        self.assertEqual(context_claim["feature_ids"], ["K001"])
        self.assertEqual(
            context_claim["metrics"]["interpreted_context_field_count"],
            0,
        )
        self.assertIsNone(
            context_claim["evidence"]["geological_context"]["unit_a"]
        )
        self.assertEqual(candidate_claim["feature_ids"], ["F001", "K001"])
        self.assertEqual(candidate_claim["status"], "review_required")
        self.assertFalse(
            project_data()["fault_contact_candidates"][0][
                "automatic_relation"
            ]
        )

    def test_chief_report_is_deterministic_and_marks_validation_gaps(self):
        data = project_data()
        report = build_chief_geologist_report(data)

        self.assertEqual(report, build_chief_geologist_report(data))
        self.assertEqual(report["method"], "deterministic_local_evidence")
        self.assertEqual(report["summary"]["fault_count"], 2)
        self.assertEqual(report["summary"]["contact_count"], 1)
        self.assertEqual(
            report["summary"]["high_priority_continuation_count"],
            1,
        )
        self.assertIn("same_level_continuation_count", report["summary"])
        self.assertIn("cross_level_continuation_count", report["summary"])
        self.assertIn("geologist_decision_count", report["summary"])
        self.assertIn("fault_contact_intersection_count", report["summary"])
        self.assertIn("fault_contact_termination_count", report["summary"])
        self.assertIn("fault_contact_possible_offset_count", report["summary"])
        for claim in report["claims"]:
            self.assertTrue(claim["feature_ids"])
            self.assertIsInstance(claim["metrics"], dict)
            self.assertIn("statement", claim)

        field_limit = next(
            claim
            for claim in report["claims"]
            if claim["claim_type"] == "field_validation_limitation"
        )
        self.assertEqual(
            field_limit["metrics"]["field_measurement_count"],
            0,
        )
        self.assertIn(
            "belirsizlik / saha doğrulaması gerektirir",
            field_limit["uncertainty"].lower(),
        )

        correlation_limit = next(
            claim
            for claim in report["claims"]
            if claim["claim_type"] == "correlation_validation_limitation"
        )
        self.assertIsNone(correlation_limit["metrics"]["precision"])
        self.assertIsNone(correlation_limit["metrics"]["recall"])
        self.assertEqual(
            correlation_limit["metrics"]["labelled_validation_pair_count"],
            0,
        )

    def test_chief_report_scores_supplied_correlation_labels(self):
        data = project_data()
        data["labelled_correlation_pairs"] = [
            {
                "fault_a": "F002",
                "fault_b": "F001",
                "is_continuation": True,
            }
        ]

        report = build_chief_geologist_report(data)
        correlation_limit = next(
            claim
            for claim in report["claims"]
            if claim["claim_type"] == "correlation_validation_limitation"
        )

        self.assertEqual(correlation_limit["status"], "measured_not_calibrated")
        self.assertEqual(correlation_limit["metrics"]["precision"], 1.0)
        self.assertEqual(correlation_limit["metrics"]["recall"], 1.0)
        self.assertEqual(correlation_limit["metrics"]["false_matches"], [])
        self.assertEqual(
            correlation_limit["metrics"]["threshold_calibration"],
            "unchanged_pending_field_review",
        )
        self.assertFalse(data["fault_candidates"][0]["automatic_relation"])

    def test_rejects_candidate_referencing_unknown_feature(self):
        data = project_data()
        data["fault_candidates"][0]["fault_b"] = "F999"

        with self.assertRaisesRegex(ValueError, "known features"):
            build_fault_report(data)

    def test_chief_report_counts_latest_review_decisions(self):
        data = project_data()
        data["fault_candidates"][0]["latest_review"] = {
            "decision": "accept",
        }
        data["fault_contact_candidates"][0]["latest_review"] = {
            "decision": "reject",
        }
        uncertain_candidate = dict(data["fault_candidates"][0])
        uncertain_candidate.update(
            {
                "candidate_id": "F001::F002::uncertain",
                "latest_review": {"decision": "needs_more_data"},
            }
        )
        data["fault_candidates"].append(uncertain_candidate)

        report = build_chief_geologist_report(data)

        self.assertEqual(report["summary"]["approved_candidate_count"], 1)
        self.assertEqual(report["summary"]["rejected_candidate_count"], 1)
        self.assertEqual(report["summary"]["uncertain_candidate_count"], 1)
        self.assertEqual(report["summary"]["reviewed_candidate_count"], 3)

    def test_chief_report_rejects_invalid_latest_review_decisions(self):
        data = project_data()
        data["fault_candidates"][0]["latest_review"] = {
            "decision": "auto_match",
        }

        with self.assertRaisesRegex(ValueError, "review decision is invalid"):
            build_chief_geologist_report(data)

    def test_reports_field_orientation_error_and_single_trace_summary(self):
        data = project_data()
        data["features"][0]["attributes"].update(
            {
                "field_code": "G1",
                "datamine_strike": 0.0,
                "datamine_dip": 45.0,
                "datamine_dip_direction": 90.0,
                "field_comparison_status": "compared",
                "datamine_dip_direction_error_deg": 2.0,
                "datamine_dip_error_deg": 1.0,
                "angular_error_deg": 1.2,
            }
        )
        data["features"][1]["attributes"]["is_single_trace"] = True

        report = build_chief_geologist_report(data)
        comparison = next(
            claim
            for claim in report["claims"]
            if claim["claim_type"] == "fault_field_orientation_comparison"
        )

        self.assertEqual(comparison["feature_ids"], ["F001"])
        self.assertEqual(comparison["metrics"]["angular_error_deg"], 1.2)
        self.assertEqual(report["report_version"], "0.6")
        self.assertEqual(report["summary"]["main_fault_count"], 1)
        self.assertEqual(report["summary"]["single_trace_count"], 1)
        self.assertEqual(
            report["summary"]["field_orientation_comparison_count"],
            1,
        )
        self.assertFalse(
            any(
                claim["claim_type"] == "field_validation_limitation"
                for claim in report["claims"]
            )
        )


if __name__ == "__main__":
    unittest.main()
