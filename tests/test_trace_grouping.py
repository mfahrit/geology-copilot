import unittest

from backend.modeling.trace_grouping import select_model_traces
from backend.models.fault import Fault


def make_fault(fault_id, points, layer="FAY", **attributes):
    base = {
        "dip": 90.0,
        "dip_direction": 0.0,
        "nx": 0.0,
        "ny": 1.0,
        "nz": 0.0,
        "orientation_status": "computed_unvalidated",
    }
    base.update(attributes)
    return Fault(
        fault_id=fault_id,
        layer=layer,
        source_file="grouping-test",
        geometry={"type": "POLYLINE", "points": points},
        attributes=base,
    )


class TraceGroupingTests(unittest.TestCase):
    def test_nearby_coplanar_traces_stay_separate(self):
        first = make_fault(
            "F1",
            [[0.0, 0.0, 0.0], [8.0, 0.0, 0.0], [0.0, 0.0, 8.0]],
            length_3d=30.0,
        )
        second = make_fault(
            "F2",
            [[8.0, 0.2, 0.0], [16.0, 0.2, 0.0], [8.0, 0.2, 8.0]],
            length_3d=30.0,
        )

        faults, contacts, stats = select_model_traces([first, second], [])

        self.assertEqual(contacts, [])
        self.assertEqual(sorted(fault.id for fault in faults), ["F1", "F2"])
        self.assertEqual(stats["input_faults"], 2)
        self.assertEqual(stats["modeled_faults"], 2)

    def test_separated_planes_stay_separate(self):
        first = make_fault(
            "F1",
            [[0.0, 0.0, 0.0], [30.0, 0.0, 0.0], [0.0, 0.0, 12.0]],
        )
        second = make_fault(
            "F2",
            [[0.0, 40.0, 0.0], [30.0, 40.0, 0.0], [0.0, 40.0, 12.0]],
        )

        faults, _contacts, _stats = select_model_traces([first, second], [])

        self.assertEqual(sorted(fault.id for fault in faults), ["F1", "F2"])

    def test_touching_unoriented_segments_merge(self):
        first = make_fault(
            "F1",
            [[0.0, 0.0, 0.0], [24.0, 0.0, 0.0]],
            orientation_status="not_computed",
        )
        first.attributes.pop("dip")
        first.attributes.pop("dip_direction")
        second = make_fault(
            "F2",
            [[24.0, 0.0, 0.0], [24.0, 0.0, 16.0]],
            orientation_status="not_computed",
        )
        second.attributes.pop("dip")
        second.attributes.pop("dip_direction")

        faults, _contacts, _stats = select_model_traces([first, second], [])

        self.assertEqual(len(faults), 1)
        self.assertGreaterEqual(faults[0].attributes["length_3d"], 20.0)
        self.assertIn("dip", faults[0].attributes)
        self.assertEqual(faults[0].points[0], [0.0, 0.0, 0.0])
        self.assertEqual(faults[0].points[-1], [24.0, 0.0, 16.0])

    def test_endpoints_within_tolerance_merge(self):
        first = make_fault(
            "F1",
            [[0.0, 0.0, 0.0], [20.0, 0.0, 0.0]],
            orientation_status="not_computed",
        )
        first.attributes.pop("dip")
        first.attributes.pop("dip_direction")
        second = make_fault(
            "F2",
            [[20.08, 0.0, 0.0], [20.08, 0.0, 16.0]],
            orientation_status="not_computed",
        )
        second.attributes.pop("dip")
        second.attributes.pop("dip_direction")

        faults, _contacts, _stats = select_model_traces([first, second], [])

        self.assertEqual(len(faults), 1)

    def test_near_miss_endpoints_do_not_merge(self):
        first = make_fault(
            "F1",
            [[0.0, 0.0, 0.0], [20.0, 0.0, 0.0]],
            length_3d=20.0,
        )
        second = make_fault(
            "F2",
            [[20.15, 0.0, 0.0], [20.15, 0.0, 20.0]],
            length_3d=20.0,
        )

        faults, _contacts, _stats = select_model_traces([first, second], [])

        self.assertEqual(sorted(fault.id for fault in faults), ["F1", "F2"])

    def test_short_isolated_trace_is_not_modeled(self):
        fragment = make_fault("F1", [[0.0, 0.0, 0.0], [2.0, 0.0, 0.5]])

        faults, _contacts, stats = select_model_traces([fragment], [])

        self.assertEqual(faults, [])
        self.assertEqual(stats["modeled_faults"], 0)

    def test_every_defined_plane_is_kept_without_a_count_cap(self):
        count = 75
        faults = [
            make_fault(
                f"F{index:03d}",
                [
                    [index * 100.0, 0.0, 0.0],
                    [index * 100.0 + 25.0, 0.0, 0.0],
                    [index * 100.0, 0.0, 12.0],
                ],
            )
            for index in range(count)
        ]

        selected, _contacts, stats = select_model_traces(faults, [])

        self.assertEqual(len(selected), count)
        self.assertEqual(stats["input_faults"], count)
        self.assertEqual(stats["modeled_faults"], count)

    def test_different_layers_do_not_merge(self):
        first = make_fault(
            "F1",
            [[0.0, 0.0, 0.0], [8.0, 0.0, 0.0], [0.0, 0.0, 8.0]],
            layer="FAY",
            length_3d=30.0,
        )
        second = make_fault(
            "F2",
            [[0.0, 0.0, 8.0], [16.0, 0.0, 8.0], [16.0, 0.0, 16.0]],
            layer="FAY_HAT",
            length_3d=30.0,
        )

        faults, _contacts, _stats = select_model_traces([first, second], [])

        self.assertEqual(len(faults), 2)


if __name__ == "__main__":
    unittest.main()
