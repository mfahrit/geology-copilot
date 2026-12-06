import unittest

from backend.analysis.enrichment import enrich_feature
from backend.analysis.fault_correlation import (
    PRIORITY_1_SAME_LEVEL,
    PRIORITY_2_CROSS_LEVEL,
    PRIORITY_LEAVE_TO_GEOLOGIST,
)
from backend.analysis.geological_relations import (
    generate_fault_contact_candidates,
)
from backend.config import SPATIAL_REFERENCE
from backend.loaders.geology_loader import load_geology
from backend.models.contact import Contact
from backend.models.fault import Fault


class GeologicalRelationTests(unittest.TestCase):
    def test_fault_contact_pair_remains_unclassified_for_review(self):
        fault = Fault(
            fault_id="F001",
            layer="FAULT",
            source_file="relations-test",
            geometry={
                "type": "POLYLINE",
                "points": [[0, 0, 0], [10, 0, 0], [0, 10, 0]],
            },
            spatial_reference=SPATIAL_REFERENCE,
        )
        contact = Contact(
            contact_id="K001",
            layer="CONTACT",
            source_file="relations-test",
            geometry={"type": "POLYLINE", "points": [[0, 1, 0], [5, 1, 0]]},
            spatial_reference=SPATIAL_REFERENCE,
        )

        candidates = generate_fault_contact_candidates([fault], [contact])

        self.assertEqual(len(candidates), 1)
        candidate = candidates[0]
        self.assertEqual(candidate["priority_tier"], PRIORITY_LEAVE_TO_GEOLOGIST)
        self.assertEqual(candidate["contact_context_status"], "unclassified")
        self.assertEqual(candidate["relationship_type"], "unclassified")
        self.assertEqual(candidate["review_status"], "review_required")
        self.assertFalse(candidate["automatic_relation"])
        self.assertEqual(fault.relations, [])
        self.assertEqual(contact.relations, [])

    def test_prioritizes_same_level_and_cross_level_fault_contact_pairs(self):
        fault = enrich_feature(
            Fault(
                fault_id="F001",
                layer="FAY_HAT",
                source_file="relations-test",
                geometry={
                    "type": "POLYLINE",
                    "points": [[0, -5, -1], [0, 5, -1], [0, -5, 1], [0, 5, 1]],
                },
                spatial_reference=SPATIAL_REFERENCE,
            )
        )
        same_level_contact = enrich_feature(
            Contact(
                contact_id="K001",
                layer="KONTAK_HAT",
                source_file="relations-test",
                geometry={
                    "type": "POLYLINE",
                    "points": [[5, -5, 0], [5, 5, 0], [5, -5, 2], [5, 5, 2]],
                },
                spatial_reference=SPATIAL_REFERENCE,
            )
        )
        cross_level_contact = enrich_feature(
            Contact(
                contact_id="K002",
                layer="KONTAK_HAT",
                source_file="relations-test",
                geometry={
                    "type": "POLYLINE",
                    "points": [[10, -5, 11], [10, 5, 11], [10, -5, 13], [10, 5, 13]],
                },
                spatial_reference=SPATIAL_REFERENCE,
            )
        )
        distant_contact = enrich_feature(
            Contact(
                contact_id="K003",
                layer="KONTAK_HAT",
                source_file="relations-test",
                geometry={
                    "type": "POLYLINE",
                    "points": [[30, -5, 11], [30, 5, 11], [30, -5, 13], [30, 5, 13]],
                },
                spatial_reference=SPATIAL_REFERENCE,
            )
        )

        candidates = generate_fault_contact_candidates(
            [fault],
            [distant_contact, cross_level_contact, same_level_contact],
        )

        self.assertEqual(
            [(c["contact_id"], c["priority_tier"]) for c in candidates],
            [
                ("K001", PRIORITY_1_SAME_LEVEL),
                ("K002", PRIORITY_2_CROSS_LEVEL),
                ("K003", PRIORITY_LEAVE_TO_GEOLOGIST),
            ],
        )

    def test_distinguishes_intersection_termination_proximity_and_offset(self):
        fault = enrich_feature(
            Fault(
                fault_id="F001",
                layer="FAY_HAT",
                source_file="relations-test",
                geometry={
                    "type": "POLYLINE",
                    "points": [[0, -10, -1], [0, 10, -1], [0, -10, 1], [0, 10, 1]],
                },
                spatial_reference=SPATIAL_REFERENCE,
            )
        )
        crossing_contact = enrich_feature(
            Contact(
                contact_id="K_CROSS",
                layer="KONTAK_HAT",
                source_file="relations-test",
                geometry={
                    "type": "POLYLINE",
                    "points": [[-5, 0, 0], [5, 0, 0], [-5, 2, 1], [5, 2, 1]],
                },
                spatial_reference=SPATIAL_REFERENCE,
            )
        )
        terminating_east = enrich_feature(
            Contact(
                contact_id="K_TERM_E",
                layer="KONTAK_HAT",
                source_file="relations-test",
                geometry={
                    "type": "POLYLINE",
                    "points": [[0.1, 3, 0], [5, 3, 0], [5, 5, 1]],
                },
                spatial_reference=SPATIAL_REFERENCE,
            )
        )
        terminating_west = enrich_feature(
            Contact(
                contact_id="K_TERM_W",
                layer="KONTAK_HAT",
                source_file="relations-test",
                geometry={
                    "type": "POLYLINE",
                    "points": [[-5, -5, 1], [-5, -3, 0], [-0.1, -3, 0]],
                },
                spatial_reference=SPATIAL_REFERENCE,
            )
        )
        proximity_contact = enrich_feature(
            Contact(
                contact_id="K_PROX",
                layer="KONTAK_HAT",
                source_file="relations-test",
                geometry={
                    "type": "POLYLINE",
                    "points": [[4, -5, 0], [4, 5, 0], [4, -5, 1]],
                },
                spatial_reference=SPATIAL_REFERENCE,
            )
        )

        candidates = generate_fault_contact_candidates(
            [fault],
            [crossing_contact, terminating_east, terminating_west, proximity_contact],
        )
        by_contact = {candidate["contact_id"]: candidate for candidate in candidates}

        self.assertEqual(by_contact["K_CROSS"]["geometric_relation"], "intersection")
        self.assertEqual(by_contact["K_TERM_E"]["geometric_relation"], "termination")
        self.assertEqual(by_contact["K_TERM_W"]["geometric_relation"], "termination")
        self.assertEqual(by_contact["K_PROX"]["geometric_relation"], "proximity")
        self.assertTrue(by_contact["K_TERM_E"]["possible_offset_candidate"])
        self.assertTrue(by_contact["K_TERM_W"]["possible_offset_candidate"])
        self.assertFalse(by_contact["K_PROX"]["possible_offset_candidate"])
        self.assertFalse(any(c["automatic_relation"] for c in candidates))

    def test_real_dataset_separates_fault_contact_intersections_and_terminations(self):
        faults, contacts = load_geology()
        candidates = generate_fault_contact_candidates(faults, contacts)
        self.assertTrue(
            all(
                candidate["geometry_evidence"]["min_segment_distance_3d_m"] <= 50.0
                for candidate in candidates
            )
        )
        if len(faults) > 80 or len(contacts) > 20:
            self.assertLess(len(candidates), len(faults) * len(contacts))
            return

        self.assertEqual(len(candidates), 275)
        self.assertEqual(
            sum(c["geometric_relation"] == "intersection" for c in candidates),
            8,
        )
        self.assertEqual(
            sum(c["geometric_relation"] == "termination" for c in candidates),
            9,
        )
        self.assertGreater(
            sum(c["possible_offset_candidate"] for c in candidates),
            0,
        )


if __name__ == "__main__":
    unittest.main()
