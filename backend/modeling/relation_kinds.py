"""Geological relation-kind vocabulary and coarse system proposals (V0.8 2B).

Kinds are proposals until a geologist accepts them via ``/api/reviews``.
Length-proxy overprinting is never geological age.
"""

from __future__ import annotations

CONTINUATION = "CONTINUATION"
TRUNCATION = "TRUNCATION"
TERMINATION = "TERMINATION"

RELATION_KINDS = (CONTINUATION, TRUNCATION, TERMINATION)


def normalize_relation_kind(value):
    """Return a known kind or ``None``."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("relation_kind must be text or null.")
    kind = value.strip().upper()
    if not kind:
        return None
    if kind not in RELATION_KINDS:
        raise ValueError(
            f"relation_kind must be one of {', '.join(RELATION_KINDS)}."
        )
    return kind


def propose_relation_kind(candidate, *, source=None):
    """Coarse kind proposal for a candidate dict. Not a confirmed relation."""
    if not isinstance(candidate, dict):
        return None
    if source == "overprinting":
        return TRUNCATION
    if candidate.get("older_fault") and candidate.get("younger_fault"):
        return TRUNCATION

    evidence = candidate.get("continuation_evidence") or {}
    stage = evidence.get("level_stage")
    tier = str(candidate.get("priority_tier") or "")
    if (
        stage
        or "CONTINUATION" in tier
        or candidate.get("relation_status") == "AUTO_MERGED"
        or candidate.get("automatic_relation") is True
    ):
        return CONTINUATION

    # Strict termination only when the candidate itself says so.
    if "TERMINATION" in tier or candidate.get("geometric_relation") == "termination":
        return TERMINATION
    return None


def annotate_relation_kind(candidate, *, source=None, overwrite=False):
    """Return a copy with ``relation_kind`` proposal fields when missing."""
    if not isinstance(candidate, dict):
        raise ValueError("candidate must be an object.")
    item = dict(candidate)
    existing = normalize_relation_kind(item.get("relation_kind")) if item.get("relation_kind") else None
    if existing and not overwrite:
        item["relation_kind"] = existing
        item.setdefault("relation_kind_source", "system_proposal")
        return item
    kind = propose_relation_kind(item, source=source)
    if kind is None:
        item.pop("relation_kind", None)
        item.pop("relation_kind_source", None)
        return item
    item["relation_kind"] = kind
    item["relation_kind_source"] = "system_proposal"
    return item


def annotate_relation_kinds(candidates, *, source=None):
    """Annotate a list of candidate dicts in order."""
    return [
        annotate_relation_kind(candidate, source=source)
        for candidate in (candidates or [])
    ]
