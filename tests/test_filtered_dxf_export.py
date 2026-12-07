import io
import tempfile
import unittest
import zipfile
from pathlib import Path

import ezdxf

from backend.database.database import replace_project_data
from backend.modeling.filtered_dxf_export import (
    LAYER_JOINED_FAULT,
    LAYER_MODEL_FAULT,
    LAYER_STRIKE_DIP,
    LAYER_SURFACE_CONTACT,
    LAYER_SURFACE_FAULT,
    LAYER_TRACE_FAULT,
    README_NAME,
    STRING_DXF_NAME,
    WIREFRAME_DXF_NAME,
    build_filtered_dxf,
)
from backend.models.contact import Contact
from backend.models.fault import Fault
from backend.server import export_filtered_dxf


def _fault(fault_id, points, **attributes):
    attrs = {
        "strike": 0.0,
        "dip": 70.0,
        "dip_direction": 90.0,
        "orientation_status": "computed_unvalidated",
    }
    attrs.update(attributes)
    return Fault(
        fault_id=fault_id,
        layer="FAY",
        source_file="export-test",
        geometry={"type": "POLYLINE", "points": points},
        attributes=attrs,
    )


def _contact(contact_id, points):
    return Contact(
        contact_id=contact_id,
        layer="KONTAK",
        source_file="export-test",
        geometry={"type": "POLYLINE", "points": points},
        attributes={
            "strike": 0.0,
            "dip": 45.0,
            "dip_direction": 90.0,
            "orientation_status": "computed_unvalidated",
        },
    )


def _zip_member(zip_bytes, name):
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as archive:
        return archive.read(name)


class FilteredDxfExportTests(unittest.TestCase):
    def test_joined_and_trace_layers_and_strike_dip_text(self):
        faults = [
            _fault("F1", [[0.0, 0.0, 1115.0], [0.0, 10.0, 1115.0], [0.0, 20.0, 1115.0]]),
            _fault("F2", [[0.0, 22.0, 1115.0], [0.0, 32.0, 1115.0], [0.0, 42.0, 1115.0]]),
            _fault("F3", [[80.0, 0.0, 1115.0], [80.0, 20.0, 1115.0], [80.0, 40.0, 1115.0]]),
        ]
        with tempfile.TemporaryDirectory() as temp_dir:
            database_path = Path(temp_dir) / "geology.sqlite3"
            replace_project_data(faults, [], [], [], database_path)
            zip_bytes, count, joined, surfaces, strike_dip, edges = export_filtered_dxf(
                {
                    "z": 1115,
                    "tolerance_m": 6,
                    "scale_profile": "acik_ocak_galeri",
                },
                database_path,
            )

            self.assertEqual(count, 2)
            self.assertEqual(joined, 2)
            self.assertEqual(surfaces, 0)
            self.assertEqual(strike_dip, 3)
            self.assertEqual(edges, 0)
            with zipfile.ZipFile(io.BytesIO(zip_bytes)) as archive:
                self.assertEqual(
                    sorted(archive.namelist()),
                    [README_NAME, STRING_DXF_NAME, WIREFRAME_DXF_NAME],
                )
            readme = _zip_member(zip_bytes, README_NAME).decode("utf-8")
            self.assertIn("JOINED_FAULT", readme)
            self.assertIn("TRACE_FAULT", readme)
            self.assertIn("0.1 m", readme)
            document = ezdxf.read(
                io.StringIO(_zip_member(zip_bytes, STRING_DXF_NAME).decode("utf-8"))
            )
            layers = {
                entity.dxf.layer
                for entity in document.modelspace()
                if entity.dxftype() == "POLYLINE"
                and entity.dxf.layer.startswith(("JOINED_", "TRACE_"))
            }
            self.assertEqual(layers, {LAYER_JOINED_FAULT, LAYER_TRACE_FAULT})
            texts = [
                entity.dxf.text
                for entity in document.modelspace()
                if entity.dxftype() == "TEXT"
            ]
            self.assertEqual(len(texts), 3)
            self.assertTrue(
                all(
                    entity.dxf.layer == LAYER_STRIKE_DIP
                    for entity in document.modelspace()
                    if entity.dxftype() == "TEXT"
                )
            )
            self.assertTrue(any("D 70" in text and "DD 90" in text for text in texts))
            wireframe = ezdxf.read(
                io.StringIO(_zip_member(zip_bytes, WIREFRAME_DXF_NAME).decode("utf-8"))
            )
            self.assertEqual(list(wireframe.modelspace()), [])

    def test_surfaces_use_z_window_and_kind_layers(self):
        features = [
            {
                "id": "F1",
                "type": "Fault",
                "layer": "FAY",
                "source_file": "mesh-test",
                "geometry": {
                    "type": "POLYLINE",
                    "points": [[0.0, 0.0, 1115.0], [10.0, 0.0, 1115.0]],
                },
                "attributes": {
                    "strike": 90.0,
                    "dip": 60.0,
                    "dip_direction": 180.0,
                    "orientation_status": "computed_unvalidated",
                },
            }
        ]
        meshes = [
            {
                "feature_name": "fault_a",
                "kind": "fault",
                "x": [0.0, 1.0, 0.0, 0.0, 1.0, 0.0],
                "y": [0.0, 0.0, 1.0, 0.0, 0.0, 1.0],
                "z": [1115.0, 1115.0, 1115.0, 2000.0, 2000.0, 2000.0],
                "i": [0, 3],
                "j": [1, 4],
                "k": [2, 5],
            },
            {
                "feature_name": "contact_a",
                "kind": "contact",
                "x": [2.0, 3.0, 2.0],
                "y": [2.0, 2.0, 3.0],
                "z": [1114.0, 1115.0, 1116.0],
                "i": [0],
                "j": [1],
                "k": [2],
            },
        ]
        export = build_filtered_dxf(
            features,
            elevation=1115.0,
            tolerance=6.0,
            scale_profile="acik_ocak_galeri",
            meshes=meshes,
        )
        self.assertEqual(export["counts"]["surface_count"], 2)
        self.assertEqual(export["counts"]["surface_edge_count"], 6)
        self.assertEqual(export["string_name"], STRING_DXF_NAME)
        self.assertEqual(export["wireframe_name"], WIREFRAME_DXF_NAME)
        document = ezdxf.read(io.StringIO(export["wireframe_dxf"].decode("utf-8")))
        faces = [
            entity
            for entity in document.modelspace()
            if entity.dxftype() == "3DFACE"
        ]
        self.assertEqual(len(faces), 2)
        self.assertEqual(
            sorted(face.dxf.layer for face in faces),
            [LAYER_SURFACE_CONTACT, LAYER_SURFACE_FAULT],
        )
        string_document = ezdxf.read(io.StringIO(export["string_dxf"].decode("utf-8")))
        self.assertFalse(
            any(entity.dxftype() == "3DFACE" for entity in string_document.modelspace())
        )
        surface_strings = [
            entity
            for entity in string_document.modelspace()
            if entity.dxftype() == "POLYLINE"
            and entity.dxf.layer in {LAYER_SURFACE_FAULT, LAYER_SURFACE_CONTACT}
        ]
        self.assertEqual(len(surface_strings), 6)
        self.assertEqual(
            sorted({entity.dxf.layer for entity in surface_strings}),
            [LAYER_SURFACE_CONTACT, LAYER_SURFACE_FAULT],
        )

    def test_missing_dip_does_not_block_wireframe_strings_or_model_traces(self):
        features = [
            {
                "id": "F1",
                "type": "Fault",
                "layer": "FAY",
                "source_file": "plan-test",
                "geometry": {
                    "type": "POLYLINE",
                    "points": [[0.0, 0.0, 1115.0], [8.0, 0.0, 1115.0]],
                },
                "attributes": {
                    "orientation_status": "plan_strike_only",
                    "strike": 90.0,
                    "dip": None,
                    "dip_direction": None,
                },
            }
        ]
        meshes = [
            {
                "feature_name": "F1",
                "kind": "fault",
                "x": [0.0, 4.0, 0.0],
                "y": [0.0, 0.0, 2.0],
                "z": [1115.0, 1115.0, 1116.0],
                "i": [0],
                "j": [1],
                "k": [2],
            }
        ]
        modeled = [
            {
                "id": "F1",
                "kind": "fault",
                "grouped_trace_count": 4,
                "points": [[0.0, 0.0, 1115.0], [2.0, 0.0, 1115.2], [8.0, 0.0, 1115.4]],
            }
        ]
        export = build_filtered_dxf(
            features,
            elevation=1115.0,
            tolerance=6.0,
            scale_profile="acik_ocak_galeri",
            meshes=meshes,
            modeled_traces=modeled,
        )
        self.assertEqual(export["counts"]["strike_dip_count"], 0)
        self.assertEqual(export["counts"]["surface_count"], 1)
        self.assertEqual(export["counts"]["surface_edge_count"], 3)
        document = ezdxf.read(io.StringIO(export["string_dxf"].decode("utf-8")))
        layers = {entity.dxf.layer for entity in document.modelspace()}
        self.assertIn(LAYER_SURFACE_FAULT, layers)
        self.assertIn(LAYER_MODEL_FAULT, layers)
        self.assertNotIn(LAYER_STRIKE_DIP, layers)

    def test_missing_model_exports_zero_surfaces(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database_path = Path(temp_dir) / "geology.sqlite3"
            replace_project_data(
                [_fault("F1", [[0.0, 0.0, 1115.0], [0.0, 20.0, 1115.0]])],
                [_contact("C1", [[10.0, 0.0, 1115.0], [10.0, 20.0, 1115.0]])],
                [],
                [],
                database_path,
            )
            zip_bytes, _count, _joined, surfaces, strike_dip, edges = export_filtered_dxf(
                {"z": 1115, "tolerance_m": 6},
                database_path,
            )
            self.assertEqual(surfaces, 0)
            self.assertEqual(strike_dip, 2)
            self.assertEqual(edges, 0)
            with zipfile.ZipFile(io.BytesIO(zip_bytes)) as archive:
                self.assertEqual(
                    sorted(archive.namelist()),
                    [README_NAME, STRING_DXF_NAME, WIREFRAME_DXF_NAME],
                )


if __name__ == "__main__":
    unittest.main()
