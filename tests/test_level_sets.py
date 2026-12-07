import math
import tempfile
import unittest
from pathlib import Path

from backend.database.database import initialize_database, list_level_sets
from backend.modeling.level_association import associate_faults
from backend.modeling.level_sets import (
    build_representatives,
    cross_level_reps_guidance,
    load_representative_features,
    save_representatives_for_window,
)
from backend.models.fault import Fault
from backend.server import (
    correlate_project,
    export_filtered_dxf,
    save_level_set_from_payload,
)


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
        source_file="level-set-test",
        geometry={"type": "POLYLINE", "points": points},
        attributes=base,
    )


class LevelSetTests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.db = Path(self._tmpdir.name) / "level_sets.sqlite3"
        initialize_database(self.db)

    def tearDown(self):
        self._tmpdir.cleanup()

    def test_build_merges_auto_joined_pair_and_keeps_singleton(self):
        first = make_fault("F1", [[0.0, 0.0, 0.0], [0.0, 20.0, 0.0], [0.0, 0.0, 5.0]])
        second = make_fault("F2", [[0.0, 22.0, 1.0], [0.0, 40.0, 1.0], [0.0, 22.0, 6.0]])
        lone = make_fault("F3", [[80.0, 0.0, 0.0], [80.0, 20.0, 0.0], [80.0, 0.0, 5.0]])

        members = build_representatives(
            [first, second, lone],
            scale_profile="acik_ocak_galeri",
        )
        source_groups = {tuple(member["source_feature_ids"]) for member in members}
        self.assertEqual(len(members), 2)
        self.assertIn(("F1", "F2"), source_groups)
        self.assertIn(("F3",), source_groups)

    def test_same_level_only_skips_pro_band(self):
        lower = make_fault(
            "L1",
            [[0.0, 0.0, 0.0], [0.0, 20.0, 0.0], [0.0, 10.0, 0.0]],
            dip=60.0,
            dip_direction=90.0,
        )
        delta_z = 10.0
        setback = delta_z / math.tan(math.radians(60.0))
        upper = make_fault(
            "L2",
            [
                [-setback, 0.0, delta_z],
                [-setback, 20.0, delta_z],
                [-setback, 10.0, delta_z],
            ],
            dip=60.0,
            dip_direction=90.0,
        )
        same_only = associate_faults(
            [lower, upper],
            scale_profile="acik_ocak_galeri",
            same_level_only=True,
        )
        with_pro = associate_faults(
            [lower, upper],
            scale_profile="acik_ocak_galeri",
            same_level_only=False,
        )
        self.assertEqual(same_only, [])
        self.assertEqual(len(with_pro), 1)
        self.assertEqual(
            with_pro[0]["continuation_evidence"]["level_stage"],
            "band_pro_15",
        )

    def test_cross_level_reps_warns_when_no_level_sets_saved(self):
        result = correlate_project(
            {
                "mode": "cross_level_reps",
                "level_set_ids": ["missing_set"],
                "scale_profile": "acik_ocak_galeri",
            },
            database_path=self.db,
        )
        self.assertFalse(result["correlated"])
        self.assertEqual(result["mode"], "cross_level_reps")
        self.assertEqual(result["fault_candidate_count"], 0)
        self.assertTrue(result["warning"])
        self.assertIn("Kayıtlı kat seti yok", result["warning"])
        self.assertEqual(result["warnings"], [result["warning"]])
        self.assertIn("kesin ilişki değildir", result["warning"])

        empty_selection = correlate_project(
            {
                "mode": "cross_level_reps",
                "level_set_ids": [],
                "scale_profile": "acik_ocak_galeri",
            },
            database_path=self.db,
        )
        self.assertFalse(empty_selection["correlated"])
        self.assertIn("Kayıtlı kat seti yok", empty_selection["warning"])

        guidance = cross_level_reps_guidance(saved_sets=[], level_set_ids=None)
        self.assertEqual(len(guidance), 1)
        self.assertIn("same_level_only", guidance[0])

    def test_save_and_cross_level_reps_uses_saved_members(self):
        from backend.database.database import replace_project_data

        lower_a = make_fault("A1", [[0.0, 0.0, 100.0], [0.0, 20.0, 100.0], [0.0, 10.0, 100.0]], dip=60.0, dip_direction=90.0)
        lower_b = make_fault("A2", [[0.0, 22.0, 100.5], [0.0, 40.0, 100.5], [0.0, 22.0, 101.0]], dip=60.0, dip_direction=90.0)
        setback = 10.0 / math.tan(math.radians(60.0))
        upper = make_fault(
            "B1",
            [
                [-setback, 5.0, 110.0],
                [-setback, 25.0, 110.0],
                [-setback, 15.0, 110.0],
            ],
            dip=60.0,
            dip_direction=90.0,
        )
        replace_project_data([lower_a, lower_b, upper], [], [], [], self.db)

        first = save_representatives_for_window(
            [lower_a, lower_b, upper],
            kind="fault",
            z_center=100.0,
            tolerance_m=5.0,
            scale_profile="acik_ocak_galeri",
            database_path=self.db,
        )
        second = save_representatives_for_window(
            [lower_a, lower_b, upper],
            kind="fault",
            z_center=110.0,
            tolerance_m=5.0,
            scale_profile="acik_ocak_galeri",
            database_path=self.db,
        )
        self.assertEqual(first["member_count"], 1)
        self.assertEqual(second["member_count"], 1)
        listed = list_level_sets(self.db)
        self.assertEqual(len(listed), 2)

        loaded = load_representative_features(
            [first["set_id"], second["set_id"]],
            database_path=self.db,
        )
        self.assertEqual(len(loaded["faults"]), 2)
        set_ids = {fault.attributes.get("level_set_id") for fault in loaded["faults"]}
        self.assertEqual(set_ids, {first["set_id"], second["set_id"]})

        result = correlate_project(
            {
                "mode": "cross_level_reps",
                "level_set_ids": [first["set_id"], second["set_id"]],
                "scale_profile": "acik_ocak_galeri",
            },
            database_path=self.db,
        )
        self.assertTrue(result["correlated"])
        self.assertEqual(result["mode"], "cross_level_reps")
        self.assertEqual(result["fault_count"], 2)
        self.assertGreaterEqual(result["fault_candidate_count"], 1)
        stages = {
            item["continuation_evidence"]["level_stage"]
            for item in result["fault_candidates"]
        }
        self.assertIn("band_pro_15", stages)

    def test_different_level_sets_only_skips_same_set_pairs(self):
        lower = make_fault(
            "L1",
            [[0.0, 0.0, 100.0], [0.0, 20.0, 100.0], [0.0, 10.0, 100.0]],
            dip=60.0,
            dip_direction=90.0,
            level_set_id="set_low",
            representative=True,
        )
        twin = make_fault(
            "L2",
            [[0.0, 22.0, 100.5], [0.0, 40.0, 100.5], [0.0, 30.0, 101.0]],
            dip=60.0,
            dip_direction=90.0,
            level_set_id="set_low",
            representative=True,
        )
        setback = 10.0 / math.tan(math.radians(60.0))
        upper = make_fault(
            "U1",
            [
                [-setback, 5.0, 110.0],
                [-setback, 25.0, 110.0],
                [-setback, 15.0, 110.0],
            ],
            dip=60.0,
            dip_direction=90.0,
            level_set_id="set_high",
            representative=True,
        )
        same_set = associate_faults(
            [lower, twin],
            scale_profile="acik_ocak_galeri",
            different_level_sets_only=True,
        )
        self.assertEqual(same_set, [])
        cross = associate_faults(
            [lower, twin, upper],
            scale_profile="acik_ocak_galeri",
            different_level_sets_only=True,
        )
        self.assertGreaterEqual(len(cross), 1)
        for candidate in cross:
            self.assertNotEqual(candidate["fault_a"], candidate["fault_b"])

    def test_save_endpoint_requires_z(self):
        with self.assertRaises(ValueError):
            save_level_set_from_payload(
                {"kind": "fault", "scale_profile": "acik_ocak_galeri"},
                database_path=self.db,
            )

    def test_multilevel_export_keeps_only_merged_structures(self):
        from backend.database.database import replace_project_data
        from backend.modeling.filtered_dxf_export import build_multilevel_linked_dxf
        from backend.modeling.level_sets import multilevel_merged_feature_ids

        lower = make_fault(
            "LS100_F001",
            [[0.0, 0.0, 100.0], [0.0, 20.0, 100.0], [0.0, 10.0, 100.0]],
            dip=60.0,
            dip_direction=90.0,
            representative=True,
            source_feature_ids=["A1", "A2"],
            grouped_trace_count=2,
        )
        setback = 10.0 / math.tan(math.radians(60.0))
        upper = make_fault(
            "LS110_F001",
            [
                [-setback, 0.0, 110.0],
                [-setback, 20.0, 110.0],
                [-setback, 10.0, 110.0],
            ],
            dip=60.0,
            dip_direction=90.0,
            representative=True,
            source_feature_ids=["B1"],
            grouped_trace_count=1,
        )
        lone = make_fault(
            "LS100_F002",
            [[80.0, 0.0, 100.0], [80.0, 20.0, 100.0]],
            dip=60.0,
            dip_direction=90.0,
            representative=True,
            source_feature_ids=["C1"],
            grouped_trace_count=1,
        )
        candidates = associate_faults(
            [lower, upper],
            scale_profile="acik_ocak_galeri",
            same_level_only=False,
        )
        self.assertGreaterEqual(len(candidates), 1)
        kept = multilevel_merged_feature_ids(
            [lower, upper, lone],
            candidates,
            min_source_faults=3,
        )
        self.assertEqual(kept, {"LS100_F001", "LS110_F001"})

        features = [
            {
                "id": feature.id,
                "type": "Fault",
                "layer": feature.layer,
                "source_file": feature.source_file,
                "geometry": feature.geometry,
                "attributes": feature.attributes,
                "relations": [],
            }
            for feature in (lower, upper, lone)
        ]
        export = build_multilevel_linked_dxf(
            features,
            candidates,
            min_source_faults=3,
        )
        self.assertEqual(export["counts"]["feature_count"], 2)
        self.assertEqual(export["counts"]["structure_count"], 2)

        replace_project_data([lower, upper, lone], [], candidates, [], self.db)
        zip_bytes, count, joined, surfaces, strike_dip, edges = export_filtered_dxf(
            {
                "export_mode": "multilevel_linked",
                "min_source_faults": 3,
                "scale_profile": "acik_ocak_galeri",
            },
            database_path=self.db,
        )
        self.assertTrue(zip_bytes)
        self.assertEqual(count, 2)


if __name__ == "__main__":
    unittest.main()
