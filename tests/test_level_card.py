import tempfile
import unittest
from pathlib import Path

from backend.config import SPATIAL_REFERENCE
from backend.database.database import (
    get_project_data,
    replace_project_data,
    save_contact_context,
)
from backend.modeling.level_card import build_level_card, parse_ore_note
from backend.models.contact import Contact
from backend.models.fault import Fault


def _fault(feature_id, points):
    return Fault(
        feature_id,
        "FAULT",
        "K1120.dxf",
        {"type": "POLYLINE", "points": points},
        attributes={
            "orientation_status": "computed_unvalidated",
            "strike": 40,
            "dip": 70,
            "dip_direction": 130,
        },
        spatial_reference=SPATIAL_REFERENCE,
    )


def _contact(points):
    return Contact(
        "K001",
        "CONTACT",
        "K1120.dxf",
        {"type": "POLYLINE", "points": points},
        attributes={
            "orientation_status": "computed_unvalidated",
            "strike": 35,
            "dip": 65,
            "dip_direction": 125,
        },
        spatial_reference=SPATIAL_REFERENCE,
    )


class LevelCardTests(unittest.TestCase):
    def test_reads_hanging_wall_and_footwall_notes(self):
        hanging = parse_ore_note("ana cevher kütle sınırı hw")
        footwall = parse_ore_note("kuzey parça cevher sınırı fw")
        self.assertEqual(hanging["body"], "ana cevher kütle")
        self.assertEqual(hanging["wall"], "hw")
        self.assertEqual(hanging["role"], "ore_boundary")
        self.assertEqual(footwall["body"], "kuzey parça")
        self.assertEqual(footwall["wall"], "fw")
        self.assertIsNone(parse_ore_note("galeride süreksizlik var"))

    def test_saved_note_is_a_reading_on_the_card(self):
        fault = _fault("F001", [[0, 0, 1120], [10, 0, 1121]])
        other = _fault("F002", [[20, 0, 1120], [30, 0, 1121]])
        contact = _contact([[0, 5, 1120], [12, 5, 1122]])
        with tempfile.TemporaryDirectory() as temp_dir:
            database_path = Path(temp_dir) / "geology.sqlite3"
            replace_project_data([fault, other], [contact], [], [], database_path)
            save_contact_context(
                "K001",
                {"geologist_note": "kuzey parça cevher sınırı taban"},
                database_path=database_path,
            )
            project = get_project_data(database_path)
            pair_id = "unused"
            project["fault_candidates"] = [
                {
                    "candidate_id": pair_id,
                    "fault_a": "F001",
                    "fault_b": "F002",
                    "latest_review": {
                        "decision": "accept",
                        "reviewer": "geologist",
                        "note": "ana cevher kütle sınırı hw",
                    },
                }
            ]
            card = build_level_card(project)

        self.assertEqual(card["level"]["name"], "K1120")
        self.assertEqual(card["level"]["z_min"], 1120)
        self.assertEqual(card["level"]["z_max"], 1122)
        contact_trace = next(item for item in card["traces"] if item["type"] == "Contact")
        self.assertEqual(
            contact_trace["stable_id"],
            "K1120|CONTACT|0.00,5.00|12.00,5.00",
        )
        self.assertEqual(contact_trace["ore_reading"]["body"], "kuzey parça")
        self.assertEqual(contact_trace["ore_reading"]["wall"], "fw")
        self.assertEqual(contact_trace["geologist_note"], "kuzey parça cevher sınırı taban")
        self.assertEqual(card["decisions"][0]["ore_reading"]["body"], "ana cevher kütle")
        self.assertEqual(card["decisions"][0]["ore_reading"]["wall"], "hw")
        self.assertEqual(
            card["decisions"][0]["stable_ids"],
            [
                "K1120|FAULT|0.00,0.00|10.00,0.00",
                "K1120|FAULT|20.00,0.00|30.00,0.00",
            ],
        )


if __name__ == "__main__":
    unittest.main()
