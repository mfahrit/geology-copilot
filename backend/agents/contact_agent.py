UNCERTAINTY_NOTE = "Belirsizlik / saha doğrulaması gerektirir."
_CONTEXT_FIELDS = (
    "unit_a",
    "unit_b",
    "contact_type",
    "stratigraphic_order",
)


def _records(project_data, key):
    if not isinstance(project_data, dict):
        raise ValueError("Project data must be an object.")
    records = project_data.get(key)
    if not isinstance(records, list) or any(
        not isinstance(record, dict) for record in records
    ):
        raise ValueError(f"Project data '{key}' must be a list of objects.")
    return records


def _feature_id(feature, feature_type):
    feature_id = feature.get("id")
    if not isinstance(feature_id, str) or not feature_id:
        raise ValueError(f"{feature_type} feature ID is required.")
    return feature_id


def build_contact_report(project_data):
    features = _records(project_data, "features")
    candidates = _records(project_data, "fault_contact_candidates")
    contacts = sorted(
        (
            feature
            for feature in features
            if feature.get("type") == "Contact"
        ),
        key=lambda feature: _feature_id(feature, "Contact"),
    )
    faults = {
        _feature_id(feature, "Fault")
        for feature in features
        if feature.get("type") == "Fault"
    }
    contact_ids = {
        _feature_id(contact, "Contact")
        for contact in contacts
    }
    claims = []

    for contact in contacts:
        contact_id = _feature_id(contact, "Contact")
        context = contact.get("geological_context")
        if not isinstance(context, dict):
            raise ValueError(
                f"Contact {contact_id} geological context must be an object."
            )
        context_status = context.get("interpretation_status", "not_reported")
        if not isinstance(context_status, str):
            raise ValueError(
                f"Contact {contact_id} interpretation status must be text."
            )
        known_context_fields = sum(
            context.get(field) is not None for field in _CONTEXT_FIELDS
        )
        claims.append(
            {
                "claim_type": "contact_context",
                "statement": (
                    f"Contact {contact_id} context status is "
                    f"{context_status}."
                ),
                "feature_ids": [contact_id],
                "metrics": {
                    "vertex_count": contact.get("vertex_count"),
                    "interpreted_context_field_count": known_context_fields,
                },
                "evidence": {
                    "geological_context": {
                        field: context.get(field)
                        for field in _CONTEXT_FIELDS
                    }
                },
                "status": context_status,
                "uncertainty": (
                    UNCERTAINTY_NOTE
                    if context_status != "reviewed"
                    else None
                ),
            }
        )

    for candidate in sorted(
        candidates,
        key=lambda item: (
            item.get("candidate_id")
            if isinstance(item.get("candidate_id"), str)
            else ""
        ),
    ):
        fault_id = candidate.get("fault_id")
        contact_id = candidate.get("contact_id")
        candidate_id = candidate.get("candidate_id")
        if (
            not isinstance(fault_id, str)
            or not isinstance(contact_id, str)
            or fault_id not in faults
            or contact_id not in contact_ids
            or not isinstance(candidate_id, str)
            or not candidate_id
        ):
            raise ValueError(
                "Fault-contact candidate must reference known features."
            )

        geometry = candidate.get("geometry_evidence")
        if not isinstance(geometry, dict):
            raise ValueError(
                f"Fault-contact candidate {candidate_id} evidence must be an object."
            )
        review_status = candidate.get("review_status")
        relationship_type = candidate.get("relationship_type")
        automatic_relation = candidate.get("automatic_relation")
        if (
            not isinstance(review_status, str)
            or not isinstance(relationship_type, str)
            or not isinstance(automatic_relation, bool)
        ):
            raise ValueError(
                f"Fault-contact candidate {candidate_id} status fields are invalid."
            )
        claims.append(
            {
                "claim_type": "fault_contact_candidate",
                "statement": (
                    f"Fault-contact candidate {candidate_id} has relationship "
                    f"type {relationship_type} and "
                    f"automatic_relation={automatic_relation}."
                ),
                "feature_ids": [fault_id, contact_id],
                "metrics": {
                    "centroid_distance_m": geometry.get(
                        "centroid_distance_m"
                    ),
                    "nearest_sample_distance_m": geometry.get(
                        "nearest_sample_distance_m"
                    ),
                    "z_interval_gap_m": geometry.get("z_interval_gap_m"),
                    "min_segment_distance_3d_m": geometry.get(
                        "min_segment_distance_3d_m"
                    ),
                    "geometric_relation": candidate.get("geometric_relation"),
                    "possible_offset_candidate": bool(
                        candidate.get("possible_offset_candidate", False)
                    ),
                    "priority_tier": candidate.get(
                        "priority_tier",
                        "LEAVE_TO_GEOLOGIST",
                    ),
                },
                "status": review_status,
                "uncertainty": UNCERTAINTY_NOTE,
            }
        )

    return {"claims": claims}