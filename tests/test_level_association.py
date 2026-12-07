import unittest

from backend.analysis.enrichment import enrich_feature
from backend.analysis.fault_correlation import (
    PRIORITY_1_SAME_LEVEL,
    PRIORITY_2_CROSS_LEVEL,
    PRIORITY_3_STEP_LEVEL,
)
from backend.modeling.level_association import (
    associate_faults,
    limits_from_payload,
)
from backend.modeling.trace_grouping import merge_coincident_endpoints
from backend.models.fault import Fault


def make_fault(fault_id, points, **attributes):
    base = {
        "strike": 0.0,
        "dip": 90.0,
        "dip_direction": 90.0,
        "orientation_status": "computed_unvalidated",
    }
    base.update(attributes)
    return Fault(
        fault_id=fault_id,
        layer="FAY",
        source_file="level-test",
        geometry={"type": "POLYLINE", "points": points},
        attributes=base,
    )


class LevelAssociationTests(unittest.TestCase):
    def test_same_level_links_along_strike_within_five_metres(self):
        first = make_fault("F1", [[0.0, 0.0, 0.0], [0.0, 20.0, 0.0], [0.0, 0.0, 5.0]])
        second = make_fault("F2", [[0.0, 22.0, 1.0], [0.0, 40.0, 1.0], [0.0, 22.0, 6.0]])

        candidates = associate_faults([first, second])

        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["priority_tier"], PRIORITY_1_SAME_LEVEL)
        self.assertEqual(candidates[0]["continuation_evidence"]["level_stage"], "same_level")
        self.assertTrue(candidates[0]["automatic_relation"])
        self.assertEqual(candidates[0]["relation_status"], "AUTO_MERGED")

    def test_gallery_profile_uses_five_metre_same_level_and_pro_band(self):
        profile = limits_from_payload({"scale_profile": "acik_ocak_galeri"})
        self.assertEqual(profile, "acik_ocak_galeri")

        same_a = make_fault("S1", [[0.0, 0.0, 0.0], [0.0, 20.0, 0.0], [0.0, 0.0, 4.0]])
        same_b = make_fault("S2", [[0.0, 22.0, 4.5], [0.0, 40.0, 4.5], [0.0, 22.0, 8.0]])
        # S2 max Z=8 → probe min Z=14 → gap 6 m (outside ±5 m, inside PRO Relative ≤15 m)
        probe = make_fault("S3", [[0.0, 42.0, 14.0], [0.0, 60.0, 14.0], [0.0, 42.0, 18.0]])

        same_only = associate_faults([same_a, same_b], scale_profile=profile)
        self.assertEqual(len(same_only), 1)
        self.assertEqual(same_only[0]["continuation_evidence"]["level_stage"], "same_level")

        with_probe = associate_faults([same_a, same_b, probe], scale_profile=profile)
        stages = {
            (item["fault_a"], item["fault_b"]): item["continuation_evidence"]["level_stage"]
            for item in with_probe
        }
        self.assertEqual(stages[("S1", "S2")], "same_level")
        self.assertEqual(stages[("S2", "S3")], "band_pro_15")
        self.assertEqual(
            next(
                item["priority_tier"]
                for item in with_probe
                if {item["fault_a"], item["fault_b"]} == {"S2", "S3"}
            ),
            PRIORITY_2_CROSS_LEVEL,
        )

    def test_pro_projection_uses_fng_face_angle_for_cross_level(self):
        """60° FNG face + 10 m PRO Relative → ~5.77 m down-dip setback."""
        import math

        from backend.modeling.level_association import SCALE_PROFILES

        profile = SCALE_PROFILES["acik_ocak_galeri"]
        delta_z = 10.0
        setback = delta_z / math.tan(math.radians(60.0))
        lower = make_fault(
            "L1",
            [[0.0, 0.0, 0.0], [0.0, 20.0, 0.0], [0.0, 10.0, 0.0]],
            dip=60.0,
            dip_direction=90.0,
            strike=0.0,
        )
        # Partner ΔZ=10 m, shifted west (up-dip for DD=90°) — Datamine PRO up.
        upper = make_fault(
            "L2",
            [
                [-setback, 0.0, delta_z],
                [-setback, 20.0, delta_z],
                [-setback, 10.0, delta_z],
            ],
            dip=60.0,
            dip_direction=90.0,
            strike=0.0,
        )
        offset_wrong = make_fault(
            "L3",
            [[40.0, 0.0, delta_z], [40.0, 20.0, delta_z], [40.0, 10.0, delta_z]],
            dip=60.0,
            dip_direction=90.0,
            strike=0.0,
        )

        matched = associate_faults([lower, upper], scale_profile=profile)
        self.assertEqual(len(matched), 1)
        self.assertEqual(matched[0]["continuation_evidence"]["level_stage"], "band_pro_15")

        self.assertEqual(
            associate_faults([lower, offset_wrong], scale_profile=profile),
            [],
        )

    def test_each_end_keeps_only_the_nearest_continuation(self):
        segments = [
            make_fault(
                f"F{index}",
                [[0.0, start, 0.0], [0.0, start + 8.0, 0.0], [0.0, start, 4.0]],
            )
            for index, start in enumerate((0.0, 10.0, 20.0, 30.0), start=1)
        ]

        pairs = {
            (candidate["fault_a"], candidate["fault_b"])
            for candidate in associate_faults(segments)
        }

        self.assertIn(("F1", "F2"), pairs)
        self.assertIn(("F2", "F3"), pairs)
        self.assertIn(("F3", "F4"), pairs)
        self.assertNotIn(("F1", "F3"), pairs)
        self.assertNotIn(("F1", "F4"), pairs)
        self.assertNotIn(("F2", "F4"), pairs)

    def test_parallel_fault_at_the_same_level_stays_separate(self):
        first = make_fault("F1", [[0.0, 0.0, 0.0], [0.0, 20.0, 0.0], [0.0, 0.0, 5.0]])
        beside = make_fault("F2", [[12.0, 0.0, 0.0], [12.0, 20.0, 0.0], [12.0, 0.0, 5.0]])

        self.assertEqual(associate_faults([first, beside]), [])

    def test_wide_elevation_requires_the_intermediate_step(self):
        lower = make_fault("F1", [[0.0, 0.0, 0.0], [0.0, 10.0, 0.0], [0.0, 0.0, 6.0]])
        partner = make_fault("F2", [[0.0, 12.0, 0.0], [0.0, 22.0, 0.0], [0.0, 12.0, 6.0]])
        middle = make_fault("F3", [[0.0, 24.0, 14.0], [0.0, 34.0, 14.0], [0.0, 24.0, 20.0]])
        upper = make_fault("F4", [[0.0, 36.0, 44.0], [0.0, 46.0, 44.0], [0.0, 36.0, 50.0]])

        without_middle = associate_faults([lower, partner, upper])
        self.assertTrue(all(item["fault_b"] != "F4" and item["fault_a"] != "F4" for item in without_middle))

        with_middle = associate_faults([lower, partner, middle, upper])
        stages = {
            (item["fault_a"], item["fault_b"]): item
            for item in with_middle
        }
        self.assertEqual(stages[("F1", "F2")]["priority_tier"], PRIORITY_1_SAME_LEVEL)
        self.assertIn(("F2", "F3"), stages)
        self.assertEqual(stages[("F2", "F3")]["priority_tier"], PRIORITY_2_CROSS_LEVEL)
        self.assertIn(("F3", "F4"), stages)
        self.assertEqual(stages[("F3", "F4")]["priority_tier"], PRIORITY_3_STEP_LEVEL)

    def test_one_hundred_is_not_paired_with_one_thousand(self):
        shallow = make_fault("F1", [[0.0, 0.0, 100.0], [0.0, 20.0, 100.0], [0.0, 0.0, 106.0]])
        deep = make_fault("F2", [[0.0, 0.0, 1000.0], [0.0, 20.0, 1000.0], [0.0, 0.0, 1006.0]])

        self.assertEqual(associate_faults([shallow, deep]), [])

    def test_conflicting_field_labels_are_not_associated(self):
        first = make_fault(
            "F1",
            [[0.0, 0.0, 0.0], [10.0, 0.0, 0.0]],
            datamine_strike=10.0,
            datamine_dip=70.0,
            orientation_status="not_computed",
        )
        second = make_fault(
            "F2",
            [[10.0, 0.0, 0.0], [10.0, 0.0, 12.0]],
            datamine_strike=50.0,
            datamine_dip=40.0,
            orientation_status="not_computed",
        )

        merged = merge_coincident_endpoints([first, second], Fault)

        self.assertEqual(len(merged), 1)
        self.assertTrue(merged[0].attributes["field_measurement_conflict"])
        self.assertNotIn("datamine_strike", merged[0].attributes)
        self.assertEqual(associate_faults(merged), [])

    def test_agreeing_field_label_is_kept_on_the_merged_string(self):
        first = make_fault(
            "F1",
            [[0.0, 0.0, 0.0], [12.0, 0.0, 0.0]],
            datamine_strike=20.0,
            datamine_dip=75.0,
            field_code="A1",
            orientation_status="not_computed",
        )
        second = make_fault(
            "F2",
            [[12.0, 0.0, 0.0], [12.0, 0.0, 10.0]],
            datamine_strike=20.0,
            datamine_dip=75.0,
            field_code="A1",
            orientation_status="not_computed",
        )

        merged = merge_coincident_endpoints([first, second], Fault)

        self.assertEqual(merged[0].attributes["datamine_strike"], 20.0)
        self.assertEqual(merged[0].attributes["datamine_dip"], 75.0)
        self.assertEqual(
            merged[0].attributes["orientation_source"],
            "datamine_field_measurements",
        )
        self.assertFalse(merged[0].attributes["field_measurement_conflict"])

    def test_flat_level_plan_strings_auto_merge_along_strike(self):
        first = enrich_feature(
            Fault(
                fault_id="F1",
                layer="FAY",
                source_file="flat-level",
                geometry={
                    "type": "POLYLINE",
                    "points": [
                        [0.0, 0.0, 1115.0],
                        [0.0, 10.0, 1115.0],
                        [0.0, 20.0, 1115.0],
                    ],
                },
                attributes={},
            )
        )
        second = enrich_feature(
            Fault(
                fault_id="F2",
                layer="FAY",
                source_file="flat-level",
                geometry={
                    "type": "POLYLINE",
                    "points": [
                        [0.0, 25.0, 1115.0],
                        [0.0, 35.0, 1115.0],
                        [0.0, 45.0, 1115.0],
                    ],
                },
                attributes={},
            )
        )
        profile = limits_from_payload(
            {
                "limits": {
                    "same_m": 25,
                    "nearest_m": 40,
                    "strike_deg": 30,
                    "dip_deg": 25,
                    "band_m": 40,
                    "far_m": 100,
                }
            }
        )

        self.assertEqual(first.attributes["orientation_status"], "plan_strike_only")
        self.assertIsNone(first.attributes["dip"])
        self.assertTrue(first.attributes["orientation_quality"]["plan_strike_only"])
        candidates = associate_faults([first, second], scale_profile=profile)

        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["relation_status"], "AUTO_MERGED")
        self.assertEqual(
            candidates[0]["continuation_evidence"]["level_stage"],
            "same_level",
        )


if __name__ == "__main__":
    unittest.main()
