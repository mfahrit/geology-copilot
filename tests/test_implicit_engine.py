import unittest

import numpy as np

from backend.agents.chief_geologist import build_chief_geologist_report
from backend.modeling.implicit_engine import (
    ImplicitModelEngine,
    model_bounds,
    point_in_roi,
)
from backend.modeling.mesh_serializer import summarize_fault_contact_intersections
from backend.server import build_implicit_model_result, implicit_model_meshes
from backend.models.contact import Contact
from backend.models.fault import Fault


def make_fault(fault_id, points, **attributes):
    base = {"strike": 0.0, "dip": 90.0, "dip_direction": 90.0, "nx": 0.0, "ny": 1.0, "nz": 0.0}
    base.update(attributes)
    return Fault(
        fault_id=fault_id,
        layer="FAULT",
        source_file="engine-test",
        geometry={"type": "POLYLINE", "points": points},
        attributes=base,
    )


def make_contact(contact_id, points, **attributes):
    base = {"dip": 0.0, "dip_direction": 0.0, "nx": 0.0, "ny": 0.0, "nz": 1.0, "val": 1.0}
    base.update(attributes)
    return Contact(
        contact_id=contact_id,
        layer="KONTAK",
        source_file="engine-test",
        geometry={"type": "POLYLINE", "points": points},
        attributes=base,
        geological_context={"stratigraphic_order": 1},
    )


FAULT_POINTS = [
    [0.0, 0.0, 0.0],
    [20.0, 0.0, 0.0],
    [0.0, 0.0, 10.0],
    [20.0, 0.0, 10.0],
]
CONTACT_POINTS = [
    [0.0, -5.0, 5.0],
    [20.0, -5.0, 5.0],
    [0.0, 5.0, 5.0],
    [20.0, 5.0, 5.0],
]


class ModelBoundsTests(unittest.TestCase):
    def test_origin_and_maximum_pad_the_data_extent(self):
        origin, maximum = model_bounds([[0.0, 0.0, 0.0], [20.0, 10.0, 10.0]], margin_fraction=0.1)

        self.assertTrue(np.allclose(origin, [-2.0, -1.0, -1.0]))
        self.assertTrue(np.allclose(maximum, [22.0, 11.0, 11.0]))

    def test_point_in_roi_uses_a_closed_box(self):
        self.assertTrue(point_in_roi([10.0, 0.0, 5.0], (0.0, -1.0, 0.0, 10.0, 1.0, 5.0)))
        self.assertFalse(point_in_roi([11.0, 0.0, 5.0], (0.0, -1.0, 0.0, 10.0, 1.0, 5.0)))


class ImplicitModelEngineTests(unittest.TestCase):
    def test_builds_fault_and_contact_inside_computed_bounds(self):
        engine = ImplicitModelEngine(interpolator="FDI", nelements=1000)
        model = engine.build(
            faults=[make_fault("F1", FAULT_POINTS)],
            contacts=[make_contact("K1", CONTACT_POINTS)],
        )

        self.assertEqual(engine.added_faults, ["F1"])
        self.assertEqual(engine.added_contacts, ["K1"])
        self.assertEqual(engine.skipped, [])
        self.assertLess(model.bounding_box.origin[0], 0.0)
        self.assertGreater(model.bounding_box.maximum[0], 20.0)
        self.assertEqual({feature.name for feature in model.features}, {"F1", "K1"})

    def test_roi_keeps_gallery_interval_and_skips_outside_fault(self):
        inside = make_fault("F_LEVEL", [[0.0, 0.0, 100.0], [10.0, 0.0, 110.0], [0.0, 1.0, 105.0]])
        outside = make_fault("F_DEEP", [[0.0, 0.0, -50.0], [10.0, 0.0, -40.0]])
        engine = ImplicitModelEngine(interpolator="PLI", nelements=800)
        model = engine.build(
            faults=[inside, outside],
            roi_bbox=(0.0, -1.0, 90.0, 12.0, 2.0, 120.0),
        )

        self.assertEqual(engine.added_faults, ["F_LEVEL"])
        self.assertEqual(engine.skipped[0]["feature_id"], "F_DEEP")
        self.assertEqual(engine.skipped[0]["reason"], "outside_roi")
        self.assertGreaterEqual(model.bounding_box.origin[2], 90.0 - 20.0)
        self.assertLessEqual(model.bounding_box.maximum[2], 120.0 + 20.0)

    def test_invalid_geometry_is_skipped(self):
        broken = make_fault("F_BAD", [[0.0, 0.0, float("nan")], [4.0, 0.0, 0.0]])
        healthy = make_fault("F_OK", FAULT_POINTS)
        engine = ImplicitModelEngine()
        engine.build(faults=[broken, healthy])

        self.assertEqual(engine.added_faults, ["F_OK"])
        self.assertEqual(engine.skipped[0]["feature_id"], "F_BAD")
        self.assertIn("finite", engine.skipped[0]["reason"])

    def test_rejects_unknown_interpolator(self):
        with self.assertRaises(ValueError):
            ImplicitModelEngine(interpolator="RBF")

    def test_missing_displacement_leaves_the_blocks_unshifted(self):
        engine = ImplicitModelEngine()
        self.assertEqual(engine.displacement, 0.0)
        engine.build(faults=[make_fault("F1", FAULT_POINTS)])
        self.assertEqual(engine.added_faults, ["F1"])

    def test_attribute_displacement_is_used_when_present(self):
        from backend.modeling import implicit_engine as engine_module

        self.assertEqual(engine_module._DEFAULT_DISPLACEMENT, 0.0)
        self.assertEqual(
            engine_module._displacement(make_fault("F1", FAULT_POINTS), 0.0),
            0.0,
        )
        self.assertEqual(
            engine_module._displacement(
                make_fault("F2", FAULT_POINTS, displacement=2.5),
                0.0,
            ),
            2.5,
        )

    def test_plan_strike_and_traces_outside_the_level_stay_out(self):
        flat = make_fault(
            "F_FLAT",
            [[0.0, 0.0, 106.0], [20.0, 0.0, 106.0]],
            dip=None,
            dip_direction=None,
            orientation_status="plan_strike_only",
        )
        deep = make_fault(
            "F_DEEP",
            [[0.0, 0.0, 0.0], [20.0, 0.0, 0.0], [0.0, 0.0, 8.0]],
        )
        level = make_fault(
            "F_LEVEL",
            [[0.0, 0.0, 100.0], [20.0, 0.0, 100.0], [0.0, 0.0, 112.0]],
        )
        engine = ImplicitModelEngine(nelements=800)
        engine.build(
            faults=[flat, deep, level],
            elevation=106.0,
            tolerance=6.0,
        )

        self.assertEqual(engine.added_faults, ["F_LEVEL"])
        reasons = {item["feature_id"]: item["reason"] for item in engine.skipped}
        self.assertTrue(str(reasons["F_FLAT"]).startswith("no_usable_dip:"))
        self.assertEqual(reasons["F_DEEP"], "outside_elevation_window")


class ImplicitApiTests(unittest.TestCase):
    def project(self):
        return {
            "features": [
                {
                    "id": "F1",
                    "type": "Fault",
                    "layer": "FAULT",
                    "source_file": "api-test",
                    "geometry": {"type": "POLYLINE", "points": FAULT_POINTS},
                    "attributes": {
                        "dip": 90.0,
                        "dip_direction": 90.0,
                        "nx": 0.0,
                        "ny": 1.0,
                        "nz": 0.0,
                    },
                },
                {
                    "id": "K1",
                    "type": "Contact",
                    "layer": "KONTAK",
                    "source_file": "api-test",
                    "geometry": {"type": "POLYLINE", "points": CONTACT_POINTS},
                    "attributes": {
                        "dip": 0.0,
                        "dip_direction": 0.0,
                        "nx": 0.0,
                        "ny": 0.0,
                        "nz": 1.0,
                        "val": 1.0,
                    },
                    "geological_context": {
                        "unit_a": None,
                        "unit_b": None,
                        "contact_type": None,
                        "stratigraphic_order": None,
                        "interpretation_status": "unclassified",
                    },
                },
            ],
            "fault_candidates": [],
            "fault_contact_candidates": [],
        }

    def test_build_result_exposes_meshes_and_report_summary(self):
        import backend.server as server

        previous = server._IMPLICIT_MODEL
        try:
            result = build_implicit_model_result(self.project(), {}, store=True)
            meshes = implicit_model_meshes()
            self.assertTrue(result["built"])
            self.assertGreater(result["mesh_count"], 0)
            self.assertEqual(len(meshes["meshes"]), result["mesh_count"])
            self.assertTrue(all(mesh["i"] and mesh["x"] for mesh in meshes["meshes"]))
            self.assertIn("intake", result)
            self.assertIn("skipped_count", result)
            self.assertIn("skipped_by_reason", result)
            self.assertEqual(
                result["added_fault_count"],
                len(result["added_faults"]),
            )

            data = self.project()
            data["implicit_model"] = {
                "built": True,
                "intersections": result["intersections"],
            }
            report = build_chief_geologist_report(data)
            self.assertTrue(report["summary"]["implicit_model_built"])
            self.assertEqual(
                report["summary"]["implicit_fault_contact_intersection_count"],
                result["intersection_count"],
            )
        finally:
            server._IMPLICIT_MODEL = previous

    def test_report_uses_mesh_proximity_summary(self):
        meshes = [
            {
                "feature_name": "F1",
                "kind": "fault",
                "x": [0.0, 1.0, 0.0],
                "y": [0.0, 0.0, 1.0],
                "z": [0.0, 0.0, 0.0],
                "i": [0],
                "j": [1],
                "k": [2],
            },
            {
                "feature_name": "K1",
                "kind": "contact",
                "x": [0.0, 1.0, 0.2],
                "y": [0.0, 0.0, 1.0],
                "z": [0.1, 0.1, 0.1],
                "i": [0],
                "j": [1],
                "k": [2],
            },
        ]
        pairs = summarize_fault_contact_intersections(meshes, max_distance=1.0)
        self.assertTrue(pairs[0]["intersects"])

        data = self.project()
        data["implicit_model"] = {"meshes": meshes}
        report = build_chief_geologist_report(data)
        claim = next(
            item
            for item in report["claims"]
            if item["claim_type"] == "implicit_fault_contact_intersection"
        )
        self.assertEqual(claim["feature_ids"], ["F1", "K1"])
        self.assertGreater(report["summary"]["implicit_fault_contact_intersection_count"], 0)

    def test_rejects_invalid_roi(self):
        with self.assertRaises(ValueError):
            build_implicit_model_result(self.project(), {"roi_bbox": [1, 0, 0]}, store=False)


if __name__ == "__main__":
    unittest.main()
