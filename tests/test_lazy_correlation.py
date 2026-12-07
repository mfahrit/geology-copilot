import io
import tempfile
import unittest
import zipfile
from pathlib import Path

import ezdxf

from backend.database.database import get_project_data, replace_project_data
from backend.modeling.filtered_dxf_export import (
    README_NAME,
    STRING_DXF_NAME,
    WIREFRAME_DXF_NAME,
)
from backend.models.contact import Contact
from backend.models.fault import Fault
from backend.server import correlate_project, export_filtered_dxf, scene_summary


def _zip_member(zip_bytes, name):
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as archive:
        return archive.read(name)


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
            self.assertEqual(gallery["faults_with_orientation"], 2)
            self.assertEqual(gallery["fault_candidate_count"], 0)
            self.assertEqual(gallery["fault_auto_merged_count"], 0)

            with self.assertRaises(ValueError):
                correlate_project(
                    {
                        "z": 1115,
                        "tolerance_m": 6,
                        "scale_profile": "bolgesel_tektonik",
                    },
                    database_path,
                )
            self.assertFalse(scene_summary(get_project_data(database_path))["correlation_ready"])

    def test_filtered_dxf_keeps_only_the_elevation_window(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database_path = self._store(Path(temp_dir) / "geology.sqlite3")
            zip_bytes, count, joined, surfaces, strike_dip, edges = export_filtered_dxf(
                {"z": 1115, "tolerance_m": 6},
                database_path,
            )

            self.assertEqual(count, 2)
            self.assertEqual(joined, 0)
            self.assertEqual(surfaces, 0)
            self.assertEqual(strike_dip, 2)
            self.assertEqual(edges, 0)
            document = ezdxf.read(
                io.StringIO(_zip_member(zip_bytes, STRING_DXF_NAME).decode("utf-8"))
            )
            traces = [
                entity
                for entity in document.modelspace()
                if entity.dxftype() == "POLYLINE"
                and entity.dxf.layer in {"TRACE_FAULT", "JOINED_FAULT"}
            ]
            self.assertEqual(len(traces), 2)
            elevations = [
                point[2]
                for polyline in traces
                for point in polyline.points()
            ]
            self.assertTrue(all(1110 <= elevation <= 1121 for elevation in elevations))
            with zipfile.ZipFile(io.BytesIO(zip_bytes)) as archive:
                self.assertEqual(
                    sorted(archive.namelist()),
                    [README_NAME, STRING_DXF_NAME, WIREFRAME_DXF_NAME],
                )

    def test_filtered_dxf_joins_fault_and_contact_continuations(self):
        def trace(feature_id, points, layer, feature_class):
            common = {
                "layer": layer,
                "source_file": "join-test",
                "geometry": {"type": "POLYLINE", "points": points},
                "attributes": {
                    "strike": 0.0,
                    "dip": 70.0,
                    "dip_direction": 90.0,
                    "orientation_status": "computed_unvalidated",
                },
            }
            if feature_class is Contact:
                return Contact(contact_id=feature_id, **common)
            return Fault(fault_id=feature_id, **common)

        faults = [
            trace("F1", [[0.0, 0.0, 1115.0], [0.0, 10.0, 1115.0], [0.0, 20.0, 1115.0]], "FAY", Fault),
            trace("F2", [[0.0, 22.0, 1115.0], [0.0, 32.0, 1115.0], [0.0, 42.0, 1115.0]], "FAY", Fault),
            trace("F3", [[80.0, 0.0, 1115.0], [80.0, 20.0, 1115.0], [80.0, 40.0, 1115.0]], "FAY", Fault),
        ]
        contacts = [
            trace("C1", [[10.0, 0.0, 1115.0], [10.0, 20.0, 1115.0]], "KONTAK", Contact),
            trace("C2", [[10.0, 22.0, 1115.0], [10.0, 40.0, 1115.0]], "KONTAK", Contact),
        ]
        with tempfile.TemporaryDirectory() as temp_dir:
            database_path = Path(temp_dir) / "geology.sqlite3"
            replace_project_data(faults, contacts, [], [], database_path)
            zip_bytes, count, joined, surfaces, strike_dip, edges = export_filtered_dxf(
                {
                    "z": 1115,
                    "tolerance_m": 6,
                    "scale_profile": "acik_ocak_galeri",
                },
                database_path,
            )

            self.assertEqual(count, 3)
            self.assertEqual(joined, 4)
            self.assertEqual(surfaces, 0)
            self.assertEqual(strike_dip, 5)
            self.assertEqual(edges, 0)
            document = ezdxf.read(
                io.StringIO(_zip_member(zip_bytes, STRING_DXF_NAME).decode("utf-8"))
            )
            traces = [
                entity
                for entity in document.modelspace()
                if entity.dxftype() == "POLYLINE"
                and entity.dxf.layer.startswith(("JOINED_", "TRACE_"))
            ]
            self.assertEqual(
                sorted(len(list(polyline.points())) for polyline in traces),
                [3, 4, 6],
            )
            self.assertEqual(
                sorted(polyline.dxf.layer for polyline in traces),
                ["JOINED_CONTACT", "JOINED_FAULT", "TRACE_FAULT"],
            )

    def test_custom_limits_join_a_gap_the_fixed_rule_leaves_apart(self):
        left = _fault("F1", [[0.0, 0.0, 1115.0], [0.0, 10.0, 1115.0], [0.0, 20.0, 1115.0]])
        right = _fault("F2", [[0.0, 30.0, 1115.0], [0.0, 40.0, 1115.0], [0.0, 50.0, 1115.0]])
        wide = {
            "same_m": 15,
            "nearest_m": 40,
            "strike_deg": 25,
            "dip_deg": 25,
            "band_m": 40,
            "far_m": 80,
        }
        tight = dict(wide, nearest_m=5)
        with tempfile.TemporaryDirectory() as temp_dir:
            database_path = Path(temp_dir) / "geology.sqlite3"
            replace_project_data([left, right], [], [], [], database_path)
            _bytes, wide_count, wide_joined, _s, _sd, _e = export_filtered_dxf(
                {"z": 1115, "tolerance_m": 6, "limits": wide},
                database_path,
            )
            _bytes, tight_count, tight_joined, _s, _sd, _e = export_filtered_dxf(
                {"z": 1115, "tolerance_m": 6, "limits": tight},
                database_path,
            )

            self.assertEqual(wide_count, 1)
            self.assertEqual(wide_joined, 2)
            self.assertEqual(tight_count, 2)
            self.assertEqual(tight_joined, 0)

    def test_limits_must_increase(self):
        with self.assertRaises(ValueError):
            export_filtered_dxf(
                {
                    "z": 1115,
                    "tolerance_m": 6,
                    "limits": {
                        "same_m": 40,
                        "nearest_m": 10,
                        "strike_deg": 20,
                        "dip_deg": 20,
                        "band_m": 20,
                        "far_m": 80,
                    },
                }
            )

    def test_unknown_scale_profile_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database_path = self._store(Path(temp_dir) / "geology.sqlite3")
            with self.assertRaises(ValueError):
                correlate_project({"scale_profile": "yanlis"}, database_path)
