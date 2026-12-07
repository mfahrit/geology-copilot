"""Resolve geologist-accepted TRUNCATION reviews into motor pairs."""

from __future__ import annotations

from backend.database.database import list_approved_truncations


def approved_truncation_pairs(project_data, database_path=None):
    """Map accepted TRUNCATION reviews to ``{older_fault, younger_fault}``.

    Candidates without explicit older/younger roles are skipped — length is
    never used here to invent age.
    """
    approved = list_approved_truncations(database_path=database_path)
    if not approved:
        return []
    by_id = {}
    for candidate in project_data.get("fault_candidates") or []:
        if not isinstance(candidate, dict):
            continue
        candidate_id = candidate.get("candidate_id")
        if candidate_id:
            by_id[str(candidate_id)] = candidate
    pairs = []
    for item in approved:
        candidate = by_id.get(str(item.get("candidate_id")))
        if not candidate:
            continue
        older = candidate.get("older_fault")
        younger = candidate.get("younger_fault")
        if not older or not younger:
            continue
        pairs.append(
            {
                "candidate_id": item.get("candidate_id"),
                "older_fault": str(older),
                "younger_fault": str(younger),
            }
        )
    return pairs
