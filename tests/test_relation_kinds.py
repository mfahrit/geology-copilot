import unittest

from backend.modeling.relation_kinds import (
    CONTINUATION,
    TERMINATION,
    TRUNCATION,
    annotate_relation_kind,
    annotate_relation_kinds,
    normalize_relation_kind,
    propose_relation_kind,
)


class RelationKindTests(unittest.TestCase):
    def test_normalize_and_reject_unknown(self):
        self.assertEqual(normalize_relation_kind("continuation"), CONTINUATION)
        self.assertIsNone(normalize_relation_kind(None))
        with self.assertRaises(ValueError):
            normalize_relation_kind("AGE")

    def test_propose_continuation_from_level_stage(self):
        kind = propose_relation_kind(
            {
                "fault_a": "A",
                "fault_b": "B",
                "continuation_evidence": {"level_stage": "band_pro_15"},
                "priority_tier": "PRIORITY_2_CROSS_LEVEL_CONTINUATION",
            }
        )
        self.assertEqual(kind, CONTINUATION)

    def test_propose_truncation_from_overprinting(self):
        kind = propose_relation_kind(
            {"older_fault": "F1", "younger_fault": "F2"},
            source="overprinting",
        )
        self.assertEqual(kind, TRUNCATION)

    def test_propose_termination_when_marked(self):
        kind = propose_relation_kind(
            {"geometric_relation": "termination", "priority_tier": "TERMINATION"}
        )
        self.assertEqual(kind, TERMINATION)

    def test_annotate_sets_proposal_source(self):
        item = annotate_relation_kind(
            {
                "fault_a": "A",
                "fault_b": "B",
                "relation_status": "AUTO_MERGED",
            }
        )
        self.assertEqual(item["relation_kind"], CONTINUATION)
        self.assertEqual(item["relation_kind_source"], "system_proposal")
        batch = annotate_relation_kinds(
            [{"older_fault": "X", "younger_fault": "Y"}],
            source="overprinting",
        )
        self.assertEqual(batch[0]["relation_kind"], TRUNCATION)


if __name__ == "__main__":
    unittest.main()
