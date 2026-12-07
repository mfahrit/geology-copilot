import unittest

from backend.modeling.dip_source import (
    FIELD,
    NONE,
    PCA,
    PLAN_STRIKE,
    STATUS_NEEDS_DIP,
    STATUS_READY,
    apply_dip_source_attributes,
    has_usable_dip,
    resolve_dip_source,
)
from backend.modeling.trace_grouping import merge_coincident_endpoints, select_model_traces
from backend.models.fault import Fault


def _fault(fault_id, points, **attributes):
    return Fault(
        fault_id=fault_id,
        layer="FAY",
        source_file="dip-source-test",
        geometry={"type": "POLYLINE", "points": points},
        attributes=dict(attributes),
    )


class DipSourceTests(unittest.TestCase):
    def test_field_beats_pca(self):
        fault = _fault(
            "F1",
            [[0.0, 0.0, 0.0], [10.0, 0.0, 0.0], [0.0, 0.0, 5.0]],
            strike=0.0,
            dip=80.0,
            dip_direction=90.0,
            orientation_status="computed_unvalidated",
            datamine_strike=15.0,
            datamine_dip=55.0,
            datamine_dip_direction=105.0,
        )
        resolved = resolve_dip_source(fault)
        self.assertEqual(resolved["dip_src"], FIELD)
        self.assertEqual(resolved["status"], STATUS_READY)
        self.assertEqual(resolved["dip"], 55.0)

    def test_plan_strike_needs_dip(self):
        fault = _fault(
            "F2",
            [[0.0, 0.0, 0.0], [10.0, 0.0, 0.0]],
            strike=12.0,
            orientation_status="plan_strike_only",
        )
        resolved = resolve_dip_source(fault)
        self.assertEqual(resolved["dip_src"], PLAN_STRIKE)
        self.assertEqual(resolved["status"], STATUS_NEEDS_DIP)
        self.assertFalse(has_usable_dip(fault))

    def test_merged_two_point_chain_can_become_pca(self):
        first = _fault(
            "A",
            [[0.0, 0.0, 0.0], [20.0, 0.0, 0.0]],
            orientation_status="plan_strike_only",
            strike=90.0,
        )
        second = _fault(
            "B",
            [[20.05, 0.0, 0.0], [20.05, 0.0, 12.0]],
            orientation_status="plan_strike_only",
            strike=0.0,
        )
        merged = merge_coincident_endpoints([first, second], Fault)
        self.assertEqual(len(merged), 1)
        apply_dip_source_attributes(merged[0])
        resolved = resolve_dip_source(merged[0])
        self.assertEqual(resolved["dip_src"], PCA)
        self.assertEqual(resolved["status"], STATUS_READY)
        self.assertTrue(has_usable_dip(merged[0]))

        selected, _contacts, _stats = select_model_traces(merged, [])
        self.assertEqual(len(selected), 1)
        self.assertEqual(selected[0].attributes.get("dip_src"), PCA)

    def test_unmerged_two_point_not_modeled(self):
        fragment = _fault(
            "C",
            [[0.0, 0.0, 0.0], [8.0, 0.0, 0.2]],
            orientation_status="plan_strike_only",
            strike=90.0,
        )
        selected, _contacts, stats = select_model_traces([fragment], [])
        self.assertEqual(selected, [])
        self.assertEqual(stats["modeled_faults"], 0)
        self.assertEqual(stats["rejected_fault_count"], 1)
        self.assertEqual(
            stats["rejected_faults"][0]["reason"],
            "no_usable_dip:PLAN_STRIKE",
        )
        self.assertEqual(resolve_dip_source(fragment)["dip_src"], PLAN_STRIKE)

    def test_conflict_is_none(self):
        fault = _fault(
            "D",
            [[0.0, 0.0, 0.0], [5.0, 0.0, 0.0], [0.0, 0.0, 4.0]],
            field_measurement_conflict=True,
            datamine_strike=10.0,
            datamine_dip=40.0,
        )
        self.assertEqual(resolve_dip_source(fault)["dip_src"], NONE)


if __name__ == "__main__":
    unittest.main()
