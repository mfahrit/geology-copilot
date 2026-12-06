"""Associate merged faults and contacts by elevation stage.

Same-level pairs are the elevation ranges that overlap or sit within 6 m.
A wider pair is created only by stepping out from a pair that already exists:
first 6–20 m, then 20–40 m. A reading at 100 m is never paired directly with
one at 1000 m.

An optional scale profile widens those distances for field or regional work.
The default, used when no profile is passed, stays the gallery limits above.
"""

import math
from contextvars import ContextVar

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
_AUTO_DISTANCE_M = 3.0
_AUTO_Z_M = 2.0
_AUTO_ANGLE_DEG = 12.0

_profile_limits = ContextVar("level_profile_limits", default=None)

SCALE_PROFILES = {
    "acik_ocak_galeri": {
        "same": _SAME_LEVEL_M,
        "nearest": _MAX_NEAREST_DISTANCE_M,
        "strike": _MAX_STRIKE_DIFFERENCE_DEG,
        "dip": _MAX_DIP_DIFFERENCE_DEG,
        "bands": _BANDS,
    },
    "standart_saha": {
        "same": 15.0,
        "nearest": 40.0,
        "strike": 25.0,
        "dip": 25.0,
        "bands": (
            (15.0, 40.0, "band_15_40", PRIORITY_2_CROSS_LEVEL),
            (40.0, 80.0, "band_40_80", PRIORITY_3_STEP_LEVEL),
        ),
    },
    "bolgesel_tektonik": {
        "same": 40.0,
        "nearest": 150.0,
        "strike": 35.0,
        "dip": 30.0,
        "bands": (
            (40.0, 120.0, "band_40_120", PRIORITY_2_CROSS_LEVEL),
            (120.0, 300.0, "band_120_300", PRIORITY_3_STEP_LEVEL),
        ),
    },
}


def _push_profile(scale_profile):
    if scale_profile is None:
        return _profile_limits.set(None)
    if scale_profile not in SCALE_PROFILES:
        raise ValueError(f"Unknown scale profile: {scale_profile}")
    return _profile_limits.set(SCALE_PROFILES[scale_profile])


def _same_level_m():
    limits = _profile_limits.get()
    return _SAME_LEVEL_M if limits is None else limits["same"]


def _bands():
    limits = _profile_limits.get()
    return _BANDS if limits is None else limits["bands"]


def _max_strike():
    limits = _profile_limits.get()
    return _MAX_STRIKE_DIFFERENCE_DEG if limits is None else limits["strike"]


def _max_dip():
    limits = _profile_limits.get()
    return _MAX_DIP_DIFFERENCE_DEG if limits is None else limits["dip"]


def _max_nearest():
    limits = _profile_limits.get()
    return _MAX_NEAREST_DISTANCE_M if limits is None else limits["nearest"]


def _cell_m():
    limits = _profile_limits.get()
    if limits is None:
        return _CELL_M
    return max(_CELL_M, limits["nearest"])


def associate_faults(faults, scale_profile=None):
    """Return same-level, then stepwise cross-level, fault pairs."""
    token = _push_profile(scale_profile)
    try:
        usable = [feature for feature in faults if _attitude(feature) is not None]
        return _staged_pairs(usable, usable, kind="fault")
    finally:
        _profile_limits.reset(token)


def associate_fault_contacts(faults, contacts, scale_profile=None):
    """Return fault-contact pairs using the same elevation stages."""
    token = _push_profile(scale_profile)
    try:
        usable_faults = [feature for feature in faults if _attitude(feature) is not None]
        usable_contacts = [
            feature for feature in contacts if _attitude(feature) is not None
        ]
        return _staged_pairs(usable_faults, usable_contacts, kind="contact")
    finally:
        _profile_limits.reset(token)


def _staged_pairs(left_features, right_features, kind):
    same_level = []
    for first, second in _candidate_pairs(left_features, right_features, kind):
        gap = _elevation_gap(first, second)
        if gap > _same_level_m() or not _structurally_compatible(first, second, kind):
            continue
        same_level.append((first, second, gap, "same_level", PRIORITY_1_SAME_LEVEL))

    anchored = _ids(same_level)
    band_pairs = []
    for lower, upper, stage, tier in _bands():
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

    selected = same_level + band_pairs
    if kind == "fault":
        selected = _limit_end_neighbors(selected)
    candidates = [
        _candidate(first, second, gap, stage, tier, kind)
        for first, second, gap, stage, tier in selected
    ]
    if kind == "fault":
        _mark_auto_merged(candidates)
        _assign_chains(candidates)
    return candidates


def _limit_end_neighbors(pairs):
    """Keep one continuation beyond each strike tip, plus one stacked neighbor.

    Distant fragments on the same line no longer form an N×N pair set.
    A neighbor whose centroid lies inside this segment is stacked in elevation
    and does not consume either tip.
    """
    if not pairs:
        return []
    classified = []
    for pair in pairs:
        first, second = pair[0], pair[1]
        classified.append(
            (
                pair,
                _strike_place(first, second),
                _strike_place(second, first),
            )
        )
    best = {}
    for index, (pair, place_ab, place_ba) in enumerate(classified):
        first, second = pair[0], pair[1]
        for feature, place in ((first, place_ab), (second, place_ba)):
            key = (feature.id, place[0])
            current = best.get(key)
            if current is None or place[1] < current[0]:
                best[key] = (place[1], index)
    kept = []
    for index, (pair, place_ab, place_ba) in enumerate(classified):
        first, second = pair[0], pair[1]
        if (
            best.get((first.id, place_ab[0]), (None, None))[1] == index
            and best.get((second.id, place_ba[0]), (None, None))[1] == index
        ):
            kept.append(pair)
    return kept


def _strike_place(source, target):
    """Return ``(slot, distance)`` for target relative to source.

    Slots are ``back``, ``forward``, and ``stacked``.
    """
    direction = _strike_vector(source)
    projections = [
        point[0] * direction[0] + point[1] * direction[1]
        for point in source.points
    ]
    start = min(projections)
    end = max(projections)
    center = centroid(target.points)
    target_projection = center[0] * direction[0] + center[1] * direction[1]
    if target_projection < start:
        return ("back", start - target_projection)
    if target_projection > end:
        return ("forward", target_projection - end)
    return ("stacked", _horizontal_nearest(source, target))


def _tip_gap(source, target):
    direction = _strike_vector(source)
    projections = [
        (
            point[0] * direction[0] + point[1] * direction[1],
            point,
        )
        for point in source.points
    ]
    tips = (min(projections)[1], max(projections)[1])
    return min(_horizontal_nearest_from(tip, target) for tip in tips)


def _horizontal_nearest_from(origin, feature):
    return min(
        math.hypot(origin[0] - point[0], origin[1] - point[1])
        for point in feature.points
    )


def _strike_vector(feature):
    strike = math.radians(_attitude(feature)[0])
    return (math.sin(strike), math.cos(strike))


def _mark_auto_merged(candidates):
    for candidate in candidates:
        evidence = candidate["continuation_evidence"]
        geometry = candidate["geometry"]
        endpoint_gap = min(
            evidence["end_gap_a_m"],
            evidence["end_gap_b_m"],
        )
        close = min(endpoint_gap, geometry["centroid_distance_m"]) <= _AUTO_DISTANCE_M
        same_elevation = (
            evidence["z_interval_gap_m"] <= _AUTO_Z_M
            and evidence["centroid_z_difference_m"] <= _AUTO_Z_M
        )
        aligned = (
            evidence["strike_difference_deg"] <= _AUTO_ANGLE_DEG
            and evidence["dip_difference_deg"] <= _AUTO_ANGLE_DEG
        )
        if evidence["level_stage"] == "same_level" and close and same_elevation and aligned:
            candidate["relation_status"] = "AUTO_MERGED"
            candidate["automatic_relation"] = True
            candidate["review_status"] = "AUTO_MERGED"
        else:
            candidate["relation_status"] = "REVIEW"


def _assign_chains(candidates):
    manual = [
        candidate
        for candidate in candidates
        if candidate.get("relation_status") != "AUTO_MERGED"
    ]
    parent = {}

    def find(feature_id):
        parent.setdefault(feature_id, feature_id)
        while parent[feature_id] != feature_id:
            parent[feature_id] = parent[parent[feature_id]]
            feature_id = parent[feature_id]
        return feature_id

    def union(left, right):
        left, right = find(left), find(right)
        if left != right:
            parent[right] = left

    for candidate in manual:
        union(candidate["fault_a"], candidate["fault_b"])
    groups = {}
    for candidate in manual:
        groups.setdefault(find(candidate["fault_a"]), []).append(candidate)
    for number, group in enumerate(groups.values(), start=1):
        member_ids = sorted(
            {candidate["fault_a"] for candidate in group}
            | {candidate["fault_b"] for candidate in group}
        )
        pair_ids = [
            f"{candidate['fault_a']}::{candidate['fault_b']}"
            for candidate in group
        ]
        chain_id = f"Z{number:03d}"
        for candidate in group:
            candidate["chain_id"] = chain_id
            candidate["chain_member_ids"] = member_ids
            candidate["chain_pair_ids"] = pair_ids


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
    return _horizontal_nearest(first, second) <= _max_nearest()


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
        "end_gap_a_m": _tip_gap(first, second),
        "end_gap_b_m": _tip_gap(second, first),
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
        <= _max_strike()
        and abs(first_attitude[1] - second_attitude[1]) <= _max_dip()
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
        (math.floor(min(xs) / _cell_m()), math.floor(min(ys) / _cell_m())),
        (math.floor(max(xs) / _cell_m()), math.floor(max(ys) / _cell_m())),
    }


def _xy_near(first, second):
    first_x = [point[0] for point in first.points]
    first_y = [point[1] for point in first.points]
    second_x = [point[0] for point in second.points]
    second_y = [point[1] for point in second.points]
    pad = _max_nearest()
    return not (
        max(first_x) + pad < min(second_x)
        or max(second_x) + pad < min(first_x)
        or max(first_y) + pad < min(second_y)
        or max(second_y) + pad < min(first_y)
    )
