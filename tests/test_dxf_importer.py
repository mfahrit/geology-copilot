import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import ezdxf

from backend import config
from backend.dxf import importer
from backend.dxf.export_json import _polyline_points, _validate_points
from backend.loaders import geology_loader


class DxfImporterTests(unittest.TestCase):
    def test_imports_faults_and_contacts_to_configured_paths(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            faults_path = Path(temp_dir) / "faults.json"
            contacts_path = Path(temp_dir) / "contacts.json"

            with patch.object(config, "FAULTS_JSON", faults_path):
                with patch.object(config, "CONTACTS_JSON", contacts_path):
                    importer.import_faults()
                    importer.import_contacts()
                    first_run = (
                        json.loads(faults_path.read_text(encoding="utf-8")),
                        json.loads(contacts_path.read_text(encoding="utf-8")),
                    )
                    importer.import_faults()
                    importer.import_contacts()
                    second_run = (
                        json.loads(faults_path.read_text(encoding="utf-8")),
                        json.loads(contacts_path.read_text(encoding="utf-8")),
                    )

            self.assertEqual(first_run, second_run)
            for features, expected_type, source_path in (
                (first_run[0], "Fault", config.FAULT_DXF),
                (first_run[1], "Contact", config.CONTACT_DXF),
            ):
                self.assertTrue(features)
                for feature in features:
                    self.assertEqual(feature["type"], expected_type)
                    self.assertEqual(feature["source_file"], source_path.name)
                    self.assertEqual(
                        feature["spatial_reference"],
                        config.SPATIAL_REFERENCE,
                    )
                    self.assertEqual(
                        feature["vertex_count"],
                        len(feature["geometry"]["points"]),
                    )
                    self.assertTrue(
                        all(
                            len(point) == 3
                            for point in feature["geometry"]["points"]
                        )
                    )

            with patch.object(geology_loader, "FAULTS_JSON", faults_path):
                with patch.object(geology_loader, "CONTACTS_JSON", contacts_path):
                    faults, contacts = geology_loader.load_geology()

            self.assertEqual(faults[0].spatial_reference, config.SPATIAL_REFERENCE)
            self.assertEqual(contacts[0].spatial_reference, config.SPATIAL_REFERENCE)
            self.assertEqual(
                contacts[0].geological_context["interpretation_status"],
                "unclassified",
            )

    def test_rejects_empty_or_non_finite_geometry(self):
        with self.assertRaisesRegex(ValueError, "at least 2"):
            _validate_points([], "POLYLINE", "FAULT")

        with self.assertRaisesRegex(ValueError, "invalid XYZ"):
            _validate_points(
                [[1, 2, float("nan")], [2, 3, 4]],
                "POLYLINE",
                "FAULT",
            )

    def test_lwpolyline_uses_entity_elevation_for_z(self):
        document = ezdxf.new()
        entity = document.modelspace().add_lwpolyline([(1, 2), (3, 4)])
        entity.dxf.elevation = 5

        self.assertEqual(
            _polyline_points(entity),
            [[1.0, 2.0, 5.0], [3.0, 4.0, 5.0]],
        )


if __name__ == "__main__":
    unittest.main()
