from backend.agents.contact_agent import build_contact_report
from backend.agents.fault_agent import build_fault_report
from backend.analysis.fault_correlation import (
    PRIORITY_1_SAME_LEVEL,
    PRIORITY_2_CROSS_LEVEL,
    is_high_priority_tier,
)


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


def build_chief_geologist_report(project_data):
    features = _records(project_data, "features")
    fault_candidates = _records(project_data, "fault_candidates")
    fault_contact_candidates = _records(
        project_data,
        "fault_contact_candidates",
    )
    faults = sorted(
        (
            feature
            for feature in features
            if feature.get("type") == "Fault"
        ),
        key=lambda feature: feature.get("id", ""),
    )
    contacts = sorted(
        (
            feature
            for feature in features
            if feature.get("type") == "Contact"
        ),
        key=lambda feature: feature.get("id", ""),
    )
    review_counts = {
        "approved_candidate_count": 0,
        "rejected_candidate_count": 0,
        "uncertain_candidate_count": 0,
    }
    review_decisions = {
        "accept": "approved_candidate_count",
        "reject": "rejected_candidate_count",
        "needs_more_data": "uncertain_candidate_count",
    }
    for candidate in fault_candidates + fault_contact_candidates:
        latest_review = candidate.get("latest_review")
        if latest_review is None:
            continue
        if not isinstance(latest_review, dict):
            raise ValueError("Candidate latest_review must be an object.")
        decision = latest_review.get("decision")
        if decision not in review_decisions:
            raise ValueError("Candidate review decision is invalid.")
        review_counts[review_decisions[decision]] += 1

    claims = (
        build_fault_report(project_data)["claims"]
        + build_contact_report(project_data)["claims"]
    )
    faults_without_field_comparison = [
        fault
        for fault in faults
        if not fault.get("attributes", {}).get("is_single_trace")
        and fault.get("attributes", {}).get("field_comparison_status")
        != "compared"
    ]
    if faults_without_field_comparison:
        claims.append(
            {
                "claim_type": "field_validation_limitation",
                "statement": (
                    "PCA-to-field comparison is unavailable for these main "
                    "fault features."
                ),
                "feature_ids": [
                    fault["id"] for fault in faults_without_field_comparison
                ],
                "metrics": {
                    "uncompared_main_fault_count": len(
                        faults_without_field_comparison
                    ),
                    "field_measurement_count": sum(
                        "datamine_strike" in fault.get("attributes", {})
                        and "datamine_dip"
                        in fault.get("attributes", {})
                        for fault in faults_without_field_comparison
                    ),
                },
                "status": "not_validated",
                "uncertainty": UNCERTAINTY_NOTE,
            }
        )

    if faults:
        claims.append(
            {
                "claim_type": "correlation_validation_limitation",
                "statement": (
                    "No labelled correlation validation pairs are available; "
                    "precision and recall are not measured."
                ),
                "feature_ids": [fault["id"] for fault in faults],
                "metrics": {
                    "candidate_pair_count": len(fault_candidates),
                    "labelled_validation_pair_count": 0,
                    "precision": None,
                    "recall": None,
                },
                "status": "not_validated",
                "uncertainty": UNCERTAINTY_NOTE,
            }
        )

    return {
        "report_version": "0.6",
        "method": "deterministic_local_evidence",
        "summary": {
            "fault_count": len(faults),
            "contact_count": len(contacts),
            "main_fault_count": sum(
                not fault.get("attributes", {}).get("is_single_trace")
                for fault in faults
            ),
            "single_trace_count": sum(
                bool(fault.get("attributes", {}).get("is_single_trace"))
                for fault in faults
            ),
            "field_orientation_comparison_count": sum(
                fault.get("attributes", {}).get("field_comparison_status")
                == "compared"
                for fault in faults
            ),
            "fault_candidate_count": len(fault_candidates),
            "high_priority_continuation_count": sum(
                is_high_priority_tier(candidate.get("priority_tier"))
                for candidate in fault_candidates
            ),
            "same_level_continuation_count": sum(
                candidate.get("priority_tier")
                in (PRIORITY_1_SAME_LEVEL, "PRIORITY_1_SAME_LEVEL")
                for candidate in fault_candidates
            ),
            "cross_level_continuation_count": sum(
                candidate.get("priority_tier")
                in (PRIORITY_2_CROSS_LEVEL, "PRIORITY_2_CROSS_LEVEL")
                for candidate in fault_candidates
            ),
            "geologist_decision_count": sum(
                not is_high_priority_tier(candidate.get("priority_tier"))
                for candidate in fault_candidates
            ),
            **review_counts,
            "reviewed_candidate_count": sum(review_counts.values()),
            "fault_contact_candidate_count": len(fault_contact_candidates),
            "fault_contact_intersection_count": sum(
                candidate.get("geometric_relation") == "intersection"
                for candidate in fault_contact_candidates
            ),
            "fault_contact_termination_count": sum(
                candidate.get("geometric_relation") == "termination"
                for candidate in fault_contact_candidates
            ),
            "fault_contact_possible_offset_count": sum(
                bool(candidate.get("possible_offset_candidate"))
                for candidate in fault_contact_candidates
            ),
            "claim_count": len(claims),
        },
        "claims": claims,
    }