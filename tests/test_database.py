import tempfile
import unittest
from pathlib import Path

from backend.analysis.fault_correlation import generate_fault_candidates
from backend.analysis.geological_relations import (
    generate_fault_contact_candidates,
)
from backend.config import SPATIAL_REFERENCE
from backend.database.database import (
    get_project_data,
    replace_project_data,
    save_contact_context,
    save_review,
)
from backend.models.contact import Contact
from backend.models.fault import Fault


class DatabaseTests(unittest.TestCase):
    def test_persists_features_candidates_and_review_history(self):
        first_fault = Fault(
            "F001",
            "FAULT",
            "test.dxf",
            {
                "type": "POLYLINE",
                "points": [[0, 0, 0], [0, 10, 0], [10, 0, -10]],
            },
            attributes={
                "orientation_status": "computed_unvalidated",
                "strike": 0,
                "dip": 45,
                "dip_direction": 90,
            },
            spatial_reference=SPATIAL_REFERENCE,
        )
        second_fault = Fault(
            "F002",
            "FAULT",
            "test.dxf",
            {
                "type": "POLYLINE",
                "points": [[100, 0, 0], [100, 10, 0], [110, 0, -10]],
            },
            attributes={
                "orientation_status": "computed_unvalidated",
                "strike": 0,
                "dip": 45,
                "dip_direction": 90,
            },
            spatial_reference=SPATIAL_REFERENCE,
        )
        contact = Contact(
            "K001",
            "CONTACT",
            "test.dxf",
            {"type": "POLYLINE", "points": [[1, 0, 0], [1, 10, 0]]},
            spatial_reference=SPATIAL_REFERENCE,
        )
        fault_candidates = generate_fault_candidates(
            [first_fault, second_fault]
        )
        contact_candidates = generate_fault_contact_candidates(
            [first_fault],
            [contact],
        )

        with tempfile.TemporaryDirectory() as temp_dir:
            database_path = Path(temp_dir) / "geology.sqlite3"
            replace_project_data(
                [first_fault, second_fault],
                [contact],
                fault_candidates,
                contact_candidates,
                database_path,
            )
            initial_data = get_project_data(database_path)
            self.assertEqual(len(initial_data["features"]), 3)
            self.assertEqual(len(initial_data["fault_candidates"]), 1)
            self.assertEqual(len(initial_data["fault_contact_candidates"]), 1)
            self.assertEqual(
                set(initial_data["latest_run"]["source_manifest"]),
                {"faults", "contacts"},
            )
            contact_record = next(
                item for item in initial_data["features"]
                if item["type"] == "Contact"
            )
            self.assertEqual(
                contact_record["geological_context"]["interpretation_status"],
                "unclassified",
            )

            candidate_id = initial_data["fault_candidates"][0]["candidate_id"]
            save_review(
                "fault_fault",
                candidate_id,
                "accept",
                reviewer="geologist",
                note="Reviewed against mapping.",
                relation_kind="TRUNCATION",
                database_path=database_path,
            )
            save_contact_context(
                "K001",
                {"unit_a": "Unit A", "contact_type": "conformable"},
                database_path=database_path,
            )
            replace_project_data(
                [first_fault, second_fault],
                [contact],
                fault_candidates,
                contact_candidates,
                database_path,
            )
            reviewed_data = get_project_data(database_path)
            from backend.database.database import list_approved_truncations

            approved = list_approved_truncations(database_path)
            self.assertEqual(len(approved), 1)
            self.assertEqual(approved[0]["candidate_id"], candidate_id)

        review = reviewed_data["fault_candidates"][0]["latest_review"]
        self.assertEqual(review["decision"], "accept")
        self.assertEqual(review["reviewer"], "geologist")
        self.assertEqual(review["relation_kind"], "TRUNCATION")
        persisted_contact = next(
            item for item in reviewed_data["features"]
            if item["type"] == "Contact"
        )
        self.assertEqual(
            persisted_contact["geological_context"]["unit_a"],
            "Unit A",
        )
        self.assertEqual(
            persisted_contact["geological_context"]["interpretation_status"],
            "reviewed",
        )
        self.assertEqual(first_fault.relations, [])

    def test_rejects_review_for_missing_candidate(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database_path = Path(temp_dir) / "geology.sqlite3"
            with self.assertRaisesRegex(ValueError, "Candidate does not exist"):
                save_review(
                    "fault_fault",
                    "F001::F002",
                    "accept",
                    database_path=database_path,
                )


if __name__ == "__main__":
    unittest.main()
