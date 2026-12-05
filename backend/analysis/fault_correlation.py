from itertools import combinations
from typing import List, Dict, Any, Optional, Tuple

from backend.analysis.spatial_metrics import (
    acute_plane_angle_deg,
    centroid,
    measure_point_clouds,
    plane_normal,
    require_shared_spatial_reference,
)
from backend.models.fault import Fault


PRIORITY_1_SAME_LEVEL = "PRIORITY_1_SAME_LEVEL_CONTINUATION"
PRIORITY_2_CROSS_LEVEL = "PRIORITY_2_CROSS_LEVEL_CONTINUATION"
PRIORITY_3_STEP_LEVEL = "PRIORITY_3_STEP_LEVEL"
PRIORITY_LEAVE_TO_GEOLOGIST = "LEAVE_TO_GEOLOGIST"

_PRIORITY_RANK = {
    PRIORITY_1_SAME_LEVEL: 0,
    "PRIORITY_1_SAME_LEVEL": 0,
    "HIGH_PROBABILITY_CONTINUATION": 0,
    PRIORITY_2_CROSS_LEVEL: 1,
    "PRIORITY_2_CROSS_LEVEL": 1,
    PRIORITY_3_STEP_LEVEL: 2,
    PRIORITY_LEAVE_TO_GEOLOGIST: 3,
    "UNPRIORITIZED": 3,
}

_SAME_LEVEL_MAX_Z_DIFF_M = 4.0
_SAME_LEVEL_MAX_NEAREST_DISTANCE_M = 10.0
_CROSS_LEVEL_MAX_PLANE_DISTANCE_M = 15.0
_MAX_STRIKE_DIFFERENCE_DEG = 20.0
_MAX_DIP_DIFFERENCE_DEG = 20.0


def priority_rank(priority_tier: str) -> int:
    """Return deterministic sort rank (0=same level, 1=next band, 2=wider band, 3=distant)."""
    return _PRIORITY_RANK.get(priority_tier, 3)


def is_high_priority_tier(priority_tier: str) -> bool:
    """Return True if tier represents Priority 1 or Priority 2 continuation."""
    return priority_rank(priority_tier) < 2


def _strike_difference(first_strike: float, second_strike: float) -> float:
    difference = abs(first_strike - second_strike) % 180
    return min(difference, 180 - difference)


def _azimuth_difference(first_azimuth: float, second_azimuth: float) -> float:
    difference = abs(first_azimuth - second_azimuth) % 360
    return min(difference, 360 - difference)


def _continuation_orientation(first: Fault, second: Fault) -> Optional[Tuple]:
    datamine_fields = ("datamine_strike", "datamine_dip")
    first_has_datamine = any(
        field in first.attributes for field in datamine_fields
    )
    second_has_datamine = any(
        field in second.attributes for field in datamine_fields
    )
    if first_has_datamine and second_has_datamine:
        if any(
            field not in fault.attributes
            for fault in (first, second)
            for field in datamine_fields
        ):
            raise ValueError(
                "Both Datamine strike and dip are required for continuation "
                "prioritization."
            )
        return (
            first.attributes["datamine_strike"],
            first.attributes["datamine_dip"],
            (first.attributes["datamine_strike"] + 90) % 360,
            second.attributes["datamine_strike"],
            second.attributes["datamine_dip"],
            (second.attributes["datamine_strike"] + 90) % 360,
            "datamine_field_measurements",
        )

    if (
        first.attributes.get("orientation_status") == "computed_unvalidated"
        and second.attributes.get("orientation_status") == "computed_unvalidated"
    ):
        return (
            first.attributes["strike"],
            first.attributes["dip"],
            first.attributes["dip_direction"],
            second.attributes["strike"],
            second.attributes["dip"],
            second.attributes["dip_direction"],
            "pca_estimates",
        )
    return None


def _plane_to_centroid_distance(plane_fault: Fault, target_centroid: List[float]) -> Optional[float]:
    attributes = plane_fault.attributes
    if attributes.get("orientation_status") != "computed_unvalidated":
        return None
    normal = plane_normal(
        attributes["dip"],
        attributes["dip_direction"],
    )
    plane_centroid = centroid(plane_fault.points)
    return abs(
        sum(
            (target_centroid[axis] - plane_centroid[axis]) * normal[axis]
            for axis in range(3)
        )
    )


def evaluate_continuation_evidence(first: Fault, second: Fault, geometry_evidence: Dict[str, Any]) -> Dict[str, Any]:
    """Evaluate 3D orientation and spatial continuity evidence for two features."""
    first_centroid = centroid(first.points)
    second_centroid = centroid(second.points)
    orientation = _continuation_orientation(first, second)
    if orientation is None:
        orientation_evidence = {
            "orientation_source": None,
            "strike_difference_deg": None,
            "dip_difference_deg": None,
            "plane_angle_difference_deg": None,
        }
    else:
        (
            first_strike,
            first_dip,
            first_dip_direction,
            second_strike,
            second_dip,
            second_dip_direction,
            source,
        ) = orientation
        orientation_evidence = {
            "orientation_source": source,
            "strike_difference_deg": _strike_difference(
                first_strike,
                second_strike,
            ),
            "dip_difference_deg": abs(first_dip - second_dip),
            "plane_angle_difference_deg": acute_plane_angle_deg(
                first_dip,
                first_dip_direction,
                second_dip,
                second_dip_direction,
            ),
        }

    first_plane_distance = _plane_to_centroid_distance(
        first,
        second_centroid,
    )
    second_plane_distance = _plane_to_centroid_distance(
        second,
        first_centroid,
    )
    available_distances = [
        distance
        for distance in (first_plane_distance, second_plane_distance)
        if distance is not None
    ]
    plane_distance = (
        min(available_distances) if available_distances else None
    )
    centroid_z_difference = abs(first_centroid[2] - second_centroid[2])
    nearest_sample_distance = geometry_evidence["nearest_sample_distance_m"]

    orientation_compatible = (
        orientation_evidence["strike_difference_deg"] is not None
        and orientation_evidence["strike_difference_deg"]
        <= _MAX_STRIKE_DIFFERENCE_DEG
        and orientation_evidence["dip_difference_deg"]
        <= _MAX_DIP_DIFFERENCE_DEG
    )
    if (
        orientation_compatible
        and centroid_z_difference <= _SAME_LEVEL_MAX_Z_DIFF_M
        and nearest_sample_distance <= _SAME_LEVEL_MAX_NEAREST_DISTANCE_M
    ):
        priority_tier = PRIORITY_1_SAME_LEVEL
    elif (
        orientation_compatible
        and centroid_z_difference > _SAME_LEVEL_MAX_Z_DIFF_M
        and plane_distance is not None
        and plane_distance <= _CROSS_LEVEL_MAX_PLANE_DISTANCE_M
    ):
        priority_tier = PRIORITY_2_CROSS_LEVEL
    else:
        priority_tier = PRIORITY_LEAVE_TO_GEOLOGIST

    return {
        **orientation_evidence,
        "centroid_z_difference_m": centroid_z_difference,
        "plane_a_to_centroid_b_distance_m": first_plane_distance,
        "plane_b_to_centroid_a_distance_m": second_plane_distance,
        "plane_to_centroid_distance_m": plane_distance,
        "priority_tier": priority_tier,
    }


def _continuation_evidence(first, second):
    return evaluate_continuation_evidence(
        first,
        second,
        measure_point_clouds(first.points, second.points),
    )


def compare_faults(first: Fault, second: Fault) -> Dict[str, Any]:
    if first.attributes.get("is_single_trace") or second.attributes.get(
        "is_single_trace"
    ):
        raise ValueError(
            "Single-trace faults are excluded from plane correlations."
        )
    require_shared_spatial_reference(first, second)

    first_points = first.points
    second_points = second.points
    geometry_evidence = measure_point_clouds(first_points, second_points)
    continuation_evidence = evaluate_continuation_evidence(
        first,
        second,
        geometry_evidence,
    )
    first_orientation = first.attributes.get("orientation_status")
    second_orientation = second.attributes.get("orientation_status")
    orientation_comparable = (
        first_orientation == "computed_unvalidated"
        and second_orientation == "computed_unvalidated"
    )

    result = {
        "fault_a": first.id,
        "fault_b": second.id,
        "orientation": {
            "comparable": orientation_comparable,
            "strike_difference_deg": None,
            "dip_difference_deg": None,
            "dip_direction_difference_deg": None,
        },
        "geometry": geometry_evidence,
        "continuation_evidence": continuation_evidence,
        "priority_tier": continuation_evidence["priority_tier"],
        "review_status": (
            "review_required"
            if orientation_comparable
            else "orientation_incomplete"
        ),
        "automatic_relation": False,
    }

    if orientation_comparable:
        result["orientation"]["strike_difference_deg"] = _strike_difference(
            first.attributes["strike"],
            second.attributes["strike"],
        )
        result["orientation"]["dip_difference_deg"] = abs(
            first.attributes["dip"] - second.attributes["dip"]
        )
        result["orientation"]["dip_direction_difference_deg"] = (
            _azimuth_difference(
                first.attributes["dip_direction"],
                second.attributes["dip_direction"],
            )
        )
        result["orientation"]["plane_angle_difference_deg"] = (
            acute_plane_angle_deg(
                first.attributes["dip"],
                first.attributes["dip_direction"],
                second.attributes["dip"],
                second.attributes["dip_direction"],
            )
        )

    return result


def generate_fault_candidates(faults: List[Fault]) -> List[Dict[str, Any]]:
    fault_ids = [fault.id for fault in faults]
    if len(fault_ids) != len(set(fault_ids)):
        raise ValueError("Fault IDs must be unique for candidate generation.")

    plane_faults = [
        fault
        for fault in faults
        if not fault.attributes.get("is_single_trace")
    ]
    candidates = [
        compare_faults(first, second)
        for first, second in combinations(plane_faults, 2)
    ]
    return sorted(
        candidates,
        key=lambda candidate: (
            priority_rank(candidate["priority_tier"]),
            candidate["fault_a"],
            candidate["fault_b"],
        ),
    )


def _fault_id(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{field_name} must be a non-empty string.")
    return value


def _pair_key(first_id: str, second_id: str) -> Tuple[str, str]:
    if first_id == second_id:
        raise ValueError("Correlation pair endpoints must be different faults.")
    if first_id < second_id:
        return (first_id, second_id)
    return (second_id, first_id)


def _labelled_continuation_map(
    labelled_pairs: List[Dict[str, Any]],
) -> Dict[Tuple[str, str], bool]:
    if not isinstance(labelled_pairs, list):
        raise ValueError("Labelled correlation pairs must be a list.")
    labels: Dict[Tuple[str, str], bool] = {}
    for pair in labelled_pairs:
        if not isinstance(pair, dict):
            raise ValueError("Each labelled correlation pair must be an object.")
        continuation = pair.get("is_continuation")
        if not isinstance(continuation, bool):
            raise ValueError("Labelled pair is_continuation must be a boolean.")
        key = _pair_key(
            _fault_id(pair.get("fault_a"), "fault_a"),
            _fault_id(pair.get("fault_b"), "fault_b"),
        )
        if key in labels and labels[key] is not continuation:
            raise ValueError("Conflicting labels for the same fault pair.")
        labels[key] = continuation
    return labels


def _candidate_prediction_map(
    candidates: List[Dict[str, Any]],
) -> Dict[Tuple[str, str], bool]:
    predictions: Dict[Tuple[str, str], bool] = {}
    for candidate in candidates:
        if not isinstance(candidate, dict):
            raise ValueError("Each fault candidate must be an object.")
        key = _pair_key(
            _fault_id(candidate.get("fault_a"), "fault_a"),
            _fault_id(candidate.get("fault_b"), "fault_b"),
        )
        if key in predictions:
            raise ValueError("Duplicate fault candidate pair.")
        predictions[key] = is_high_priority_tier(
            str(candidate.get("priority_tier", ""))
        )
    return predictions


def _score_labelled_pairs(
    labels: Dict[Tuple[str, str], bool],
    predictions: Dict[Tuple[str, str], bool],
) -> Tuple[Dict[str, int], List[Dict[str, str]], List[Dict[str, str]]]:
    counts = {
        "true_positive_count": 0,
        "false_positive_count": 0,
        "false_negative_count": 0,
        "true_negative_count": 0,
    }
    false_matches: List[Dict[str, str]] = []
    missed: List[Dict[str, str]] = []
    for key, is_continuation in labels.items():
        if key not in predictions:
            raise ValueError("Labelled pair is not present in the candidate set.")
        predicted = predictions[key]
        pair = {"fault_a": key[0], "fault_b": key[1]}
        if predicted and is_continuation:
            counts["true_positive_count"] += 1
        elif predicted and not is_continuation:
            counts["false_positive_count"] += 1
            false_matches.append(pair)
        elif is_continuation:
            counts["false_negative_count"] += 1
            missed.append(pair)
        else:
            counts["true_negative_count"] += 1
    return counts, false_matches, missed


def _ratio(numerator: int, denominator: int) -> Optional[float]:
    if denominator == 0:
        return None
    return numerator / denominator


def measure_correlation_validation(
    candidates: List[Dict[str, Any]],
    labelled_pairs: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Score Priority 1/2 predictions against geologist continuation labels.

    A predicted match is Priority 1 or Priority 2. Distant pairs stay
    predicted non-matches. This does not create relations or retune thresholds.
    """
    labels = _labelled_continuation_map(labelled_pairs)
    predictions = _candidate_prediction_map(candidates)
    counts, false_matches, missed = _score_labelled_pairs(labels, predictions)
    predicted_positive = (
        counts["true_positive_count"] + counts["false_positive_count"]
    )
    labelled_positive = (
        counts["true_positive_count"] + counts["false_negative_count"]
    )
    return {
        **counts,
        "labelled_validation_pair_count": len(labels),
        "false_matches": false_matches,
        "missed_continuations": missed,
        "precision": _ratio(counts["true_positive_count"], predicted_positive),
        "recall": _ratio(counts["true_positive_count"], labelled_positive),
        "thresholds_m_or_deg": {
            "same_level_max_abs_dz_m": _SAME_LEVEL_MAX_Z_DIFF_M,
            "same_level_max_nearest_m": _SAME_LEVEL_MAX_NEAREST_DISTANCE_M,
            "cross_level_max_plane_m": _CROSS_LEVEL_MAX_PLANE_DISTANCE_M,
            "max_strike_difference_deg": _MAX_STRIKE_DIFFERENCE_DEG,
            "max_dip_difference_deg": _MAX_DIP_DIFFERENCE_DEG,
        },
        "threshold_calibration": "unchanged_pending_field_review",
        "automatic_relation": False,
    }
