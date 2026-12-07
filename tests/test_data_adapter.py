import math
import unittest

from backend.analysis.spatial_metrics import plane_normal
from backend.modeling.data_adapter import (
    DEFAULT_MIN_SPACING_M,
    LOOPSTRUCTURAL_COLUMNS,
    features_to_dataframe,
    features_to_observations,
    thin_points,
)
from backend.models.contact import Contact
from backend.models.fault import Fault


class ThinPointsTests(unittest.TestCase):
    def test_default_spacing_is_two_metres(self):
        self.assertEqual(DEFAULT_MIN_SPACING_M, 2.0)

    def test_drops_consecutive_points_closer_than_min_spacing(self):
        points = [
            [0.0, 0.0, 0.0],
            [1.0, 0.0, 0.0],
            [1.5, 0.0, 0.0],
            [3.0, 0.0, 0.0],
            [6.0, 0.0, 0.0],
        ]

        kept = thin_points(points)

        self.assertEqual(kept, [[0.0, 0.0, 0.0], [3.0, 0.0, 0.0], [6.0, 0.0, 0.0]])

    def test_keeps_point_exactly_at_min_spacing(self):
        kept = thin_points([[0.0, 0.0, 0.0], [0.0, 2.0, 0.0]], min_spacing=2.0)
        self.assertEqual(len(kept), 2)

    def test_rejects_non_finite_coordinates(self):
        with self.assertRaises(ValueError):
            thin_points([[0.0, 0.0, math.nan]])


class FeatureAdapterTests(unittest.TestCase):
    def test_fault_orientation_becomes_loopstructural_rows(self):
        fault = Fault(
            fault_id="F1",
            layer="FAULT",
            source_file="adapter-test",
            geometry={
                "type": "POLYLINE",
                "points": [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [4.0, 0.0, 1.0]],
            },
            attributes={"strike": 0.0, "dip": 45.0, "dip_direction": 90.0},
        )

        rows = features_to_observations([fault])
        expected_normal = plane_normal(45.0, 90.0)

        self.assertEqual(len(rows), 2)
        self.assertEqual([row["X"] for row in rows], [0.0, 4.0])
        self.assertEqual(rows[0]["feature_name"], "F1")
        self.assertEqual(rows[0]["val"], 0.0)
        for component, expected in zip(("nx", "ny", "nz"), expected_normal):
            self.assertAlmostEqual(rows[0][component], expected)
        self.assertEqual(tuple(rows[0].keys()), LOOPSTRUCTURAL_COLUMNS)

    def test_contact_uses_stratigraphic_order_as_value(self):
        contact = Contact(
            contact_id="K1",
            layer="KONTAK",
            source_file="adapter-test",
            geometry={"type": "POLYLINE", "points": [[0.0, 0.0, 10.0], [5.0, 0.0, 10.0]]},
            attributes={"dip": 30.0, "dip_direction": 0.0},
            geological_context={"stratigraphic_order": 2},
        )

        frame = features_to_dataframe([contact])

        self.assertEqual(list(frame.columns), list(LOOPSTRUCTURAL_COLUMNS))
        self.assertEqual(frame.iloc[0]["feature_name"], "K1")
        self.assertEqual(frame.iloc[0]["val"], 2.0)
        self.assertEqual(len(frame), 2)

    def test_contact_string_order_and_missing_order_is_zero(self):
        numbered = Contact(
            contact_id="K2",
            layer="KONTAK",
            source_file="adapter-test",
            geometry={"type": "POLYLINE", "points": [[0.0, 0.0, 10.0], [5.0, 0.0, 10.0]]},
            attributes={"dip": 30.0, "dip_direction": 0.0},
            geological_context={
                "unit_a": "A",
                "unit_b": "B",
                "younger_side": "a",
                "stratigraphic_order": "3",
            },
        )
        empty = Contact(
            contact_id="K3",
            layer="KONTAK",
            source_file="adapter-test",
            geometry={"type": "POLYLINE", "points": [[0.0, 0.0, 10.0], [5.0, 0.0, 10.0]]},
            attributes={"dip": 30.0, "dip_direction": 0.0},
            geological_context={"unit_a": "A", "unit_b": "B", "younger_side": "b"},
        )
        self.assertEqual(features_to_observations([numbered])[0]["val"], 3.0)
        self.assertEqual(features_to_observations([empty])[0]["val"], 0.0)

    def test_explicit_normal_overrides_dip_angles(self):
        fault = Fault(
            fault_id="F2",
            layer="FAULT",
            source_file="adapter-test",
            geometry={"type": "POLYLINE", "points": [[8.0, 1.0, 2.0]]},
            attributes={
                "dip": 10.0,
                "dip_direction": 10.0,
                "nx": 0.0,
                "ny": 0.0,
                "nz": 4.0,
            },
        )

        rows = features_to_observations([fault], min_spacing=2.0)

        self.assertAlmostEqual(rows[0]["nx"], 0.0)
        self.assertAlmostEqual(rows[0]["ny"], 0.0)
        self.assertAlmostEqual(rows[0]["nz"], 1.0)

    def test_missing_orientation_raises(self):
        fault = Fault(
            fault_id="F3",
            layer="FAULT",
            source_file="adapter-test",
            geometry={"type": "POLYLINE", "points": [[0.0, 0.0, 0.0], [3.0, 0.0, 0.0]]},
        )

        with self.assertRaises(ValueError):
            features_to_observations([fault])

    def test_plan_strike_only_does_not_invent_normal(self):
        fault = Fault(
            fault_id="F4",
            layer="FAULT",
            source_file="adapter-test",
            geometry={"type": "POLYLINE", "points": [[0.0, 0.0, 0.0], [5.0, 0.0, 0.0]]},
            attributes={
                "strike": 90.0,
                "orientation_status": "plan_strike_only",
                "nx": 0.0,
                "ny": 1.0,
                "nz": 0.0,
            },
        )

        with self.assertRaises(ValueError) as raised:
            features_to_observations([fault])
        self.assertIn("PLAN_STRIKE", str(raised.exception))

    def test_holdout_partition_excludes_overlapping_traces(self):
        from backend.modeling.data_adapter import (
            parse_holdout_z,
            partition_features_by_holdout,
        )

        train_fault = Fault(
            fault_id="TRAIN",
            layer="FAULT",
            source_file="adapter-test",
            geometry={
                "type": "POLYLINE",
                "points": [[0.0, 0.0, 100.0], [10.0, 0.0, 100.0], [0.0, 1.0, 105.0]],
            },
            attributes={
                "strike": 0.0,
                "dip": 90.0,
                "dip_direction": 90.0,
                "orientation_status": "computed_unvalidated",
            },
        )
        hold_fault = Fault(
            fault_id="HOLD",
            layer="FAULT",
            source_file="adapter-test",
            geometry={
                "type": "POLYLINE",
                "points": [[0.0, 0.0, 200.0], [10.0, 0.0, 200.0], [0.0, 1.0, 205.0]],
            },
            attributes={
                "strike": 0.0,
                "dip": 90.0,
                "dip_direction": 90.0,
                "orientation_status": "computed_unvalidated",
            },
        )
        self.assertEqual(parse_holdout_z([205, 195]), (195.0, 205.0))
        train, held = partition_features_by_holdout(
            [train_fault, hold_fault],
            [195.0, 205.0],
        )
        self.assertEqual([feature.id for feature in train], ["TRAIN"])
        self.assertEqual([feature.id for feature in held], ["HOLD"])
        all_train, none_held = partition_features_by_holdout(
            [train_fault, hold_fault],
            None,
        )
        self.assertEqual(len(all_train), 2)
        self.assertEqual(none_held, [])


if __name__ == "__main__":
    unittest.main()
