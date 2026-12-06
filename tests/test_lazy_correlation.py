import io
import tempfile
import unittest
from pathlib import Path

import ezdxf

from backend.database.database import get_project_data, replace_project_data
from backend.models.fault import Fault
from backend.server import correlate_project, export_filtered_dxf, scene_summary


def _fault(fault_id, points):
    return Fault(
        fault_id=fault_id,
        layer="FAY",
        source_file="lazy-test",
        geometry={"type": "POLYLINE", "points": points},
        attributes={
            "strike": 0.0,
            "dip": 70.0,
            "dip_direction": 90.0,
            "orientation_status": "computed_unvalidated",
        },
    )


class LazyCorrelationTests(unittest.TestCase):
    def _store(self, database_path):
        near = _fault("F1", [[0.0, 0.0, 1115.0], [0.0, 30.0, 1115.0], [2.0, 15.0, 1120.0]])
        far = _fault("F2", [[0.0, 110.0, 1115.0], [0.0, 140.0, 1115.0], [2.0, 125.0, 1120.0]])
        other_level = _fault("F3", [[0.0, 0.0, 1200.0], [0.0, 20.0, 1200.0], [2.0, 10.0, 1204.0]])
        replace_project_data([near, far, other_level], [], [], [], database_path)
        return database_path

    def test_stored_geometry_has_no_candidates_until_correlate(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database_path = self._store(Path(temp_dir) / "geology.sqlite3")
            stored = get_project_data(database_path)
            summary = scene_summary(stored)

            self.assertEqual(stored["fault_candidates"], [])
            self.assertFalse(summary["correlation_ready"])
            self.assertEqual(
                [feature["id"] for feature in summary["features"]],
                ["F1", "F2", "F3"],
            )
            first = summary["features"][0]
            self.assertEqual(first["layer"], "FAY")
            self.assertEqual(first["z_min"], 1115.0)
            self.assertEqual(first["z_max"], 1120.0)
            self.assertEqual(len(first["geometry"]["points"]), 3)

            gallery = correlate_project(
                {
                    "z": 1115,
                    "tolerance_m": 6,
                    "scale_profile": "acik_ocak_galeri",
                },
                database_path,
            )
            self.assertEqual(gallery["fault_count"], 2)
            self.assertEqual(gallery["fault_candidate_count"], 0)

            regional = correlate_project(
                {
                    "z": 1115,
                    "tolerance_m": 6,
                    "scale_profile": "bolgesel_tektonik",
                },
                database_path,
            )
            self.assertEqual(regional["fault_candidate_count"], 1)
            self.assertTrue(scene_summary(get_project_data(database_path))["correlation_ready"])

    def test_filtered_dxf_keeps_only_the_elevation_window(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database_path = self._store(Path(temp_dir) / "geology.sqlite3")
            dxf_bytes, count = export_filtered_dxf(
                {"z": 1115, "tolerance_m": 6},
                database_path,
            )

            self.assertEqual(count, 2)
            document = ezdxf.read(io.StringIO(dxf_bytes.decode("utf-8")))
            polylines = list(document.modelspace())
            self.assertEqual(len(polylines), 2)
            elevations = [
                point[2]
                for polyline in polylines
                for point in polyline.points()
            ]
            self.assertTrue(all(1110 <= elevation <= 1121 for elevation in elevations))

    def test_unknown_scale_profile_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database_path = self._store(Path(temp_dir) / "geology.sqlite3")
            with self.assertRaises(ValueError):
                correlate_project({"scale_profile": "yanlis"}, database_path)
