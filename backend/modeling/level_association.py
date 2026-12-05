"""Associate merged faults and contacts by elevation stage.

Same-level pairs are the elevation ranges that overlap or sit within 6 m.
A wider pair is created only by stepping out from a pair that already exists:
first 6–20 m, then 20–40 m. A reading at 100 m is never paired directly with
one at 1000 m.
"""

import math

from backend.analysis.fault_correlation import (
    PRIORITY_1_SAME_LEVEL,
    PRIORITY_2_CROSS_LEVEL,
    PRIORITY_3_STEP_LEVEL,
    _strike_difference,
)
from backend.analysis.geological_relations import _classify_geometric_relation
from backend.analysis.spatial_metrics import (
    centroid,
    measure_point_clouds,
    measure_polyline_intersection,
)

_SAME_LEVEL_M = 6.0
_BANDS = (
    (_SAME_LEVEL_M, 20.0, "band_6_20", PRIORITY_2_CROSS_LEVEL),
    (20.0, 40.0, "band_20_40", PRIORITY_3_STEP_LEVEL),
)
_MAX_STRIKE_DIFFERENCE_DEG = 20.0
_MAX_DIP_DIFFERENCE_DEG = 20.0
_MAX_NEAREST_DISTANCE_M = 15.0
_ACROSS_STRIKE_MIN_M = 2.0
_MAX_ALONG_STRIKE_ANGLE_DEG = 35.0
_CELL_M = 30.0


def associate_faults(faults):
    """Return same-level, then stepwise cross-level, fault pairs."""
    usable = [feature for feature in faults if _attitude(feature) is not None]
    return _staged_pairs(usable, usable, kind="fault")


def associate_fault_contacts(faults, contacts):
    """Return fault-contact pairs using the same elevation stages."""
    usable_faults = [feature for feature in faults if _attitude(feature) is not None]
    usable_contacts = [
        feature for feature in contacts if _attitude(feature) is not None
    ]
    return _staged_pairs(usable_faults, usable_contacts, kind="contact")


def _staged_pairs(left_features, right_features, kind):
    same_level = []
    for first, second in _candidate_pairs(left_features, right_features, kind):
        gap = _elevation_gap(first, second)
        if gap > _SAME_LEVEL_M or not _structurally_compatible(first, second, kind):
            continue
        same_level.append((first, second, gap, "same_level", PRIORITY_1_SAME_LEVEL))

    anchored = _ids(same_level)
    band_pairs = []
    for lower, upper, stage, tier in _BANDS:
        found = []
        for first, second in _candidate_pairs(left_features, right_features, kind):
            gap = _elevation_gap(first, second)
            if not lower < gap <= upper:
                continue
            if first.id not in anchored and second.id not in anchored:
                continue
            if not _structurally_compatible(first, second, kind):
                continue
            found.append((first, second, gap, stage, tier))
        band_pairs.extend(found)
        anchored = _ids(found)
        if not anchored:
            break

    return [
        _candidate(first, second, gap, stage, tier, kind)
        for first, second, gap, stage, tier in same_level + band_pairs
    ]


def _ids(pairs):
    identified = set()
    for first, second, _gap, _stage, _tier in pairs:
        identified.add(first.id)
        identified.add(second.id)
    return identified


def _candidate_pairs(left_features, right_features, kind):
    if kind == "fault":
        buckets = {}
        for feature in left_features:
            for key in _xy_keys(feature):
                buckets.setdefault(key, []).append(feature)
        seen = set()
        for feature in left_features:
            neighbors = []
            for key in _xy_keys(feature):
                ix, iy = key
                for dx in (-1, 0, 1):
                    for dy in (-1, 0, 1):
                        neighbors.extend(buckets.get((ix + dx, iy + dy), ()))
            for other in neighbors:
                if other.id <= feature.id:
                    continue
                pair = (feature.id, other.id)
                if pair in seen or not _xy_near(feature, other):
                    continue
                seen.add(pair)
                yield feature, other
        return

    right_buckets = {}
    for feature in right_features:
        for key in _xy_keys(feature):
            right_buckets.setdefault(key, []).append(feature)
    seen = set()
    for feature in left_features:
        neighbors = []
        for key in _xy_keys(feature):
            ix, iy = key
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    neighbors.extend(right_buckets.get((ix + dx, iy + dy), ()))
        for other in neighbors:
            pair = (feature.id, other.id)
            if pair in seen or not _xy_near(feature, other):
                continue
            seen.add(pair)
            yield feature, other


def _structurally_compatible(first, second, kind):
    if not _orientation_compatible(first, second):
        return False
    if kind == "fault" and not _continues_along_strike(first, second):
        return False
    return _horizontal_nearest(first, second) <= _MAX_NEAREST_DISTANCE_M


def _horizontal_nearest(first, second):
    best = math.inf
    for origin in first.points:
        for target in second.points:
            best = min(
                best,
                math.hypot(origin[0] - target[0], origin[1] - target[1]),
            )
    return best


def _candidate(first, second, gap, stage, tier, kind):
    point_metrics = measure_point_clouds(first.points, second.points)
    first_attitude = _attitude(first)
    second_attitude = _attitude(second)
    evidence = {
        "level_stage": stage,
        "z_interval_gap_m": gap,
        "orientation_source": first_attitude[3],
        "strike_difference_deg": _strike_difference(first_attitude[0], second_attitude[0]),
        "dip_difference_deg": abs(first_attitude[1] - second_attitude[1]),
        "centroid_z_difference_m": abs(centroid(first.points)[2] - centroid(second.points)[2]),
        "plane_to_centroid_distance_m": None,
        "nearest_sample_distance_m": point_metrics["nearest_sample_distance_m"],
    }
    if kind == "fault":
        return {
            "fault_a": first.id,
            "fault_b": second.id,
            "orientation": {
                "comparable": True,
                "strike_difference_deg": evidence["strike_difference_deg"],
                "dip_difference_deg": evidence["dip_difference_deg"],
            },
            "geometry": point_metrics,
            "continuation_evidence": evidence,
            "priority_tier": tier,
            "review_status": "review_required",
            "automatic_relation": False,
        }

    intersection = measure_polyline_intersection(first.points, second.points)
    geometry = {**point_metrics, **intersection}
    return {
        "fault_id": first.id,
        "contact_id": second.id,
        "geometry_evidence": geometry,
        "continuation_evidence": evidence,
        "priority_tier": tier,
        "geometric_relation": _classify_geometric_relation(intersection, tier),
        "possible_offset_candidate": False,
        "offset_evidence": None,
        "contact_context_status": getattr(second, "geological_context", {}).get(
            "interpretation_status",
            "unclassified",
        ),
        "review_status": "review_required",
        "relationship_type": "unclassified",
        "automatic_relation": False,
    }


def _attitude(feature):
    attributes = feature.attributes or {}
    if attributes.get("field_measurement_conflict"):
        return None
    if attributes.get("is_single_trace") and "datamine_strike" not in attributes:
        return None
    if "datamine_strike" in attributes and "datamine_dip" in attributes:
        strike = float(attributes["datamine_strike"])
        dip = float(attributes["datamine_dip"])
        direction = float(attributes.get("datamine_dip_direction", (strike + 90) % 360))
        return strike, dip, direction, "datamine_field_measurements"
    if (
        attributes.get("orientation_status") == "computed_unvalidated"
        and "strike" in attributes
        and "dip" in attributes
        and "dip_direction" in attributes
    ):
        source = (
            "merged_plane"
            if attributes.get("grouped_trace_count", 1) > 1
            else "pca_estimates"
        )
        return (
            float(attributes["strike"]),
            float(attributes["dip"]),
            float(attributes["dip_direction"]),
            source,
        )
    return None


def _orientation_compatible(first, second):
    first_attitude = _attitude(first)
    second_attitude = _attitude(second)
    if first_attitude is None or second_attitude is None:
        return False
    return (
        _strike_difference(first_attitude[0], second_attitude[0])
        <= _MAX_STRIKE_DIFFERENCE_DEG
        and abs(first_attitude[1] - second_attitude[1]) <= _MAX_DIP_DIFFERENCE_DEG
    )


def _continues_along_strike(first, second):
    first_center = centroid(first.points)
    second_center = centroid(second.points)
    east = second_center[0] - first_center[0]
    north = second_center[1] - first_center[1]
    horizontal = math.hypot(east, north)
    if horizontal <= _ACROSS_STRIKE_MIN_M:
        return True
    bearing = math.degrees(math.atan2(east, north)) % 360
    strike = _attitude(first)[0]
    difference = abs(bearing - strike) % 360
    difference = min(difference, 360 - difference)
    if difference > 90:
        difference = 180 - difference
    return difference <= _MAX_ALONG_STRIKE_ANGLE_DEG


def _elevation_gap(first, second):
    first_z = [point[2] for point in first.points]
    second_z = [point[2] for point in second.points]
    return max(
        0.0,
        min(first_z) - max(second_z),
        min(second_z) - max(first_z),
    )


def _xy_keys(feature):
    points = feature.points
    xs = [point[0] for point in points]
    ys = [point[1] for point in points]
    return {
        (math.floor(min(xs) / _CELL_M), math.floor(min(ys) / _CELL_M)),
        (math.floor(max(xs) / _CELL_M), math.floor(max(ys) / _CELL_M)),
    }


def _xy_near(first, second):
    first_x = [point[0] for point in first.points]
    first_y = [point[1] for point in first.points]
    second_x = [point[0] for point in second.points]
    second_y = [point[1] for point in second.points]
    pad = _MAX_NEAREST_DISTANCE_M
    return not (
        max(first_x) + pad < min(second_x)
        or max(second_x) + pad < min(first_x)
        or max(first_y) + pad < min(second_y)
        or max(second_y) + pad < min(first_y)
    )
