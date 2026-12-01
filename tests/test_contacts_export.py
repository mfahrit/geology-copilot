import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend import config
from backend.dxf.export_json import export_contacts


class ContactExportTests(unittest.TestCase):
    def test_contacts_json_matches_common_data_model(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = Path(temp_dir) / "contacts.json"
            with patch.object(config, "CONTACTS_JSON", output_path):
                contacts = export_contacts()

            self.assertTrue(output_path.is_file())
            with output_path.open("r", encoding="utf-8") as input_file:
                exported_contacts = json.load(input_file)

        self.assertTrue(exported_contacts)
        self.assertEqual(exported_contacts, contacts)
        for contact in exported_contacts:
            self.assertEqual(contact["type"], "Contact")
            self.assertEqual(contact["source_file"], config.CONTACT_DXF.name)
            self.assertEqual(
                contact["vertex_count"],
                len(contact["geometry"]["points"]),
            )
            self.assertEqual(
                contact["geometry"]["z_source"],
                "vertex_coordinate",
            )
            self.assertEqual(contact["spatial_reference"], config.SPATIAL_REFERENCE)
            self.assertEqual(
                contact["geological_context"]["interpretation_status"],
                "unclassified",
            )
            self.assertTrue(
                all(len(point) == 3 for point in contact["geometry"]["points"])
            )
            self.assertEqual(
                contact["attributes"]["orientation_status"],
                "computed_unvalidated",
            )
            self.assertIn("strike", contact["attributes"])
            self.assertIn("dip", contact["attributes"])
            self.assertEqual(
                set(contact),
                {
                    "id",
                    "type",
                    "layer",
                    "source_file",
                    "vertex_count",
                    "geometry",
                    "spatial_reference",
                    "geological_context",
                    "attributes",
                    "relations",
                },
            )


if __name__ == "__main__":
    unittest.main()
