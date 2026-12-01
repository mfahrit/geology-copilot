UNCERTAINTY_NOTE = "Belirsizlik / saha doğrulaması gerektirir."


def _records(project_data, key):
    if not isinstance(project_data, dict):
        raise ValueError("Project data must be an object.")
    records = project_data.get(key)
    if not isinstance(records, list) or any(
        not isinstance(record, dict) for record in records
    ):
        raise ValueError(f"Project data '{key}' must be a list of objects.")
    return records


def _feature_id(feature):
    feature_id = feature.get("id")
    if not isinstance(feature_id, str) or not feature_id:
        raise ValueError("Fault feature ID is required.")
    return feature_id


def build_fault_report(project_data):
    features = _records(project_data, "features")
    candidates = _records(project_data, "fault_candidates")
    faults = sorted(
        (feature for feature in features if feature.get("type") == "Fault"),
        key=_feature_id,
    )
    fault_ids = {_feature_id(fault) for fault in faults}
    claims = []

    for fault in faults:
        feature_id = _feature_id(fault)
        attributes = fault.get("attributes")
        if not isinstance(attributes, dict):
            raise ValueError(f"Fault {feature_id} attributes must be an object.")

        orientation_status = attributes.get(
            "orientation_status",
            "not_reported",
        )
        is_single_trace = attributes.get("is_single_trace", False)
        claims.append(
            {
                "claim_type": "fault_orientation",
                "statement": (
                    f"Fault {feature_id} orientation status is "
                    f"{orientation_status}."
                ),
                "feature_ids": [feature_id],
                "metrics": {
                    "vertex_count": fault.get("vertex_count"),
                    "strike_deg": attributes.get("strike"),
                    "dip_deg": attributes.get("dip"),
                    "dip_direction_deg": attributes.get("dip_direction"),
                    "orientation_quality": attributes.get(
                        "orientation_quality"
                    ),
                    "is_single_trace": is_single_trace,
                },
                "status": orientation_status,
                "uncertainty": (
                    "Single-trace geometry; plane orientation is not applicable."
                    if is_single_trace
                    else (
                        None
                        if attributes.get("field_comparison_status")
                        == "compared"
                        else UNCERTAINTY_NOTE
                    )
                ),
            }
        )
        if "datamine_strike" in attributes or "datamine_dip" in attributes:
            comparison_status = attributes.get(
                "field_comparison_status",
                "not_reported",
            )
            angular_error = attributes.get("angular_error_deg")
            comparison_statement = (
                f"Fault {feature_id} PCA-to-field plane angular error is "
                f"{angular_error} degrees."
                if comparison_status == "compared"
                else (
                    f"Fault {feature_id} PCA-to-field comparison status is "
                    f"{comparison_status}; angular error is unavailable."
                )
            )
            claims.append(
                {
                    "claim_type": "fault_field_orientation_comparison",
                    "statement": comparison_statement,
                    "feature_ids": [feature_id],
                    "metrics": {
                        "field_code": attributes.get("field_code"),
                        "datamine_strike_deg": attributes.get(
                            "datamine_strike"
                        ),
                        "datamine_dip_deg": attributes.get("datamine_dip"),
                        "datamine_dip_direction_deg": attributes.get(
                            "datamine_dip_direction"
                        ),
                        "pca_dip_direction_deg": attributes.get(
                            "dip_direction"
                        ),
                        "pca_dip_deg": attributes.get("dip"),
                        "datamine_dip_direction_error_deg": attributes.get(
                            "datamine_dip_direction_error_deg"
                        ),
                        "datamine_dip_error_deg": attributes.get(
                            "datamine_dip_error_deg"
                        ),
                        "angular_error_deg": attributes.get(
                            "angular_error_deg"
                        ),
                    },
                    "status": comparison_status,
                    "uncertainty": (
                        None
                        if comparison_status == "compared"
                        else UNCERTAINTY_NOTE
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
        first_id = candidate.get("fault_a")
        second_id = candidate.get("fault_b")
        candidate_id = candidate.get("candidate_id")
        if (
            not isinstance(first_id, str)
            or not isinstance(second_id, str)
            or first_id not in fault_ids
            or second_id not in fault_ids
            or not isinstance(candidate_id, str)
            or not candidate_id
        ):
            raise ValueError("Fault candidate must reference known features.")

        orientation = candidate.get("orientation")
        geometry = candidate.get("geometry")
        continuation = candidate.get("continuation_evidence", {})
        if (
            not isinstance(orientation, dict)
            or not isinstance(geometry, dict)
            or not isinstance(continuation, dict)
        ):
            raise ValueError(
                f"Fault candidate {candidate_id} evidence must be objects."
            )

        review_status = candidate.get("review_status")
        automatic_relation = candidate.get("automatic_relation")
        priority_tier = candidate.get("priority_tier", "LEAVE_TO_GEOLOGIST")
        if not isinstance(review_status, str) or not isinstance(
            automatic_relation,
            bool,
        ) or not isinstance(priority_tier, str):
            raise ValueError(
                f"Fault candidate {candidate_id} status fields are invalid."
            )
        claims.append(
            {
                "claim_type": "fault_correlation_candidate",
                "statement": (
                    f"Fault candidate {candidate_id} has review status "
                    f"{review_status}, priority tier {priority_tier}, and "
                    f"automatic_relation={automatic_relation}."
                ),
                "feature_ids": [first_id, second_id],
                "metrics": {
                    "strike_difference_deg": orientation.get(
                        "strike_difference_deg"
                    ),
                    "dip_difference_deg": orientation.get(
                        "dip_difference_deg"
                    ),
                    "dip_direction_difference_deg": orientation.get(
                        "dip_direction_difference_deg"
                    ),
                    "centroid_distance_m": geometry.get(
                        "centroid_distance_m"
                    ),
                    "nearest_sample_distance_m": geometry.get(
                        "nearest_sample_distance_m"
                    ),
                    "z_interval_gap_m": geometry.get("z_interval_gap_m"),
                    "priority_tier": priority_tier,
                    "priority_orientation_source": continuation.get(
                        "orientation_source"
                    ),
                    "centroid_z_difference_m": continuation.get(
                        "centroid_z_difference_m"
                    ),
                    "plane_to_centroid_distance_m": continuation.get(
                        "plane_to_centroid_distance_m"
                    ),
                },
                "status": review_status,
                "uncertainty": UNCERTAINTY_NOTE,
            }
        )

    return {"claims": claims}