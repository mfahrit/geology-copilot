import math
from typing import Any, Dict, List

from backend.agents.contact_agent import build_contact_report
from backend.agents.fault_agent import build_fault_report
from backend.modeling.mesh_serializer import summarize_fault_contact_intersections
from backend.analysis.fault_correlation import (
    PRIORITY_1_SAME_LEVEL,
    PRIORITY_2_CROSS_LEVEL,
    is_high_priority_tier,
    measure_correlation_validation,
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


def _correlation_validation_claim(
    faults: List[Dict[str, Any]],
    fault_candidates: List[Dict[str, Any]],
    labelled_pairs: List[Dict[str, Any]],
) -> Dict[str, Any]:
    feature_ids = [fault["id"] for fault in faults]
    base_metrics = {
        "candidate_pair_count": len(fault_candidates),
        "labelled_validation_pair_count": 0,
        "precision": None,
        "recall": None,
    }
    if not labelled_pairs:
        return {
            "claim_type": "correlation_validation_limitation",
            "statement": (
                "No labelled correlation validation pairs are available; "
                "precision and recall are not measured."
            ),
            "feature_ids": feature_ids,
            "metrics": base_metrics,
            "status": "not_validated",
            "uncertainty": UNCERTAINTY_NOTE,
        }

    measured = measure_correlation_validation(fault_candidates, labelled_pairs)
    return {
        "claim_type": "correlation_validation_limitation",
        "statement": (
            "Labelled pairs were scored against Priority 1 and Priority 2 "
            "continuations. Distance and angle thresholds were not recalibrated."
        ),
        "feature_ids": feature_ids,
        "metrics": {
            **base_metrics,
            "labelled_validation_pair_count": measured[
                "labelled_validation_pair_count"
            ],
            "true_positive_count": measured["true_positive_count"],
            "false_positive_count": measured["false_positive_count"],
            "false_negative_count": measured["false_negative_count"],
            "precision": measured["precision"],
            "recall": measured["recall"],
            "false_matches": measured["false_matches"],
            "threshold_calibration": measured["threshold_calibration"],
        },
        "status": "measured_not_calibrated",
        "uncertainty": UNCERTAINTY_NOTE,
    }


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
            _correlation_validation_claim(
                faults,
                fault_candidates,
                project_data.get("labelled_correlation_pairs") or [],
            )
        )

    implicit_pairs = _implicit_intersections(project_data)
    intersecting = [pair for pair in implicit_pairs if pair["intersects"]]
    if intersecting:
        claims.append(
            {
                "claim_type": "implicit_fault_contact_intersection",
                "statement": (
                    "The implicit 3D model brings these fault and contact "
                    "surfaces within the intersection tolerance."
                ),
                "feature_ids": sorted(
                    {
                        pair[key]
                        for pair in intersecting
                        for key in ("fault_id", "contact_id")
                    }
                ),
                "metrics": {
                    "implicit_fault_contact_intersection_count": len(intersecting),
                    "closest_pair_distance_m": min(
                        pair["min_vertex_distance_m"] for pair in intersecting
                    ),
                },
                "status": "model_derived",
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
            "implicit_model_built": project_data.get("implicit_model") is not None,
            "implicit_fault_contact_intersection_count": len(intersecting),
            "claim_count": len(claims),
        },
        "claims": claims,
    }


def _implicit_intersections(project_data):
    model = project_data.get("implicit_model")
    if model is None:
        return []
    if not isinstance(model, dict):
        raise ValueError("implicit_model must be an object.")
    if "intersections" in model:
        pairs = model["intersections"]
    elif "meshes" in model:
        pairs = summarize_fault_contact_intersections(model["meshes"])
    else:
        pairs = []
    if not isinstance(pairs, list) or any(not isinstance(pair, dict) for pair in pairs):
        raise ValueError("Implicit model intersections must be a list of objects.")
    normalized = []
    for pair in pairs:
        fault_id = pair.get("fault_id")
        contact_id = pair.get("contact_id")
        distance = pair.get("min_vertex_distance_m")
        intersects = pair.get("intersects")
        if not isinstance(fault_id, str) or not fault_id:
            raise ValueError("Implicit intersection fault_id must be a non-empty string.")
        if not isinstance(contact_id, str) or not contact_id:
            raise ValueError("Implicit intersection contact_id must be a non-empty string.")
        if (
            isinstance(distance, bool)
            or not isinstance(distance, (int, float))
            or not math.isfinite(distance)
        ):
            raise ValueError("Implicit intersection distance must be a finite number.")
        if not isinstance(intersects, bool):
            raise ValueError("Implicit intersection intersects flag must be a boolean.")
        normalized.append(
            {
                "fault_id": fault_id,
                "contact_id": contact_id,
                "min_vertex_distance_m": float(distance),
                "intersects": intersects,
            }
        )
    return normalized