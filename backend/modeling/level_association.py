"""Associate merged faults and contacts by elevation stage.

Gallery default mirrors Datamine Studio RM practice on production levels:

* same-level pairs sit within ±5 m
* cross-level probe uses two separate Datamine commands:
  - FNG ``set-face-angle`` — projection face angle (default 60°)
  - PRO ``project-string-at-angle`` — Relative projection distance (15 m)
* then a wider stepwise band 15–40 m

A reading at 100 m is never paired directly with one at 1000 m.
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

_SAME_LEVEL_M = 5.0
_PRO_RELATIVE_M = 15.0
_FNG_DEFAULT_FACE_ANGLE_DEG = 60.0
_BANDS = (
    (_SAME_LEVEL_M, _PRO_RELATIVE_M, "band_pro_15", PRIORITY_2_CROSS_LEVEL),
    (_PRO_RELATIVE_M, 40.0, "band_15_40", PRIORITY_3_STEP_LEVEL),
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
_MIN_FACE_ANGLE_FOR_SEARCH_DEG = 20.0

_profile_limits = ContextVar("level_profile_limits", default=None)

SCALE_PROFILES = {
    "acik_ocak_galeri": {
        "same": _SAME_LEVEL_M,
        "nearest": _MAX_NEAREST_DISTANCE_M,
        "strike": _MAX_STRIKE_DIFFERENCE_DEG,
        "dip": _MAX_DIP_DIFFERENCE_DEG,
        "face_angle": _FNG_DEFAULT_FACE_ANGLE_DEG,
        "pro_relative": _PRO_RELATIVE_M,
        "bands": _BANDS,
    },
    "standart_saha": {
        "same": 15.0,
        "nearest": 40.0,
        "strike": 25.0,
        "dip": 25.0,
        "face_angle": _FNG_DEFAULT_FACE_ANGLE_DEG,
        "pro_relative": 40.0,
        "bands": (
            (15.0, 40.0, "band_pro_40", PRIORITY_2_CROSS_LEVEL),
            (40.0, 80.0, "band_40_80", PRIORITY_3_STEP_LEVEL),
        ),
    },
}


def _push_profile(scale_profile):
    if scale_profile is None:
        return _profile_limits.set(None)
    if isinstance(scale_profile, dict):
        if "same" not in scale_profile or "bands" not in scale_profile:
            raise ValueError("Ölçek sınırları eksik.")
        return _profile_limits.set(scale_profile)
    if scale_profile not in SCALE_PROFILES:
        raise ValueError(f"Unknown scale profile: {scale_profile}")
    return _profile_limits.set(SCALE_PROFILES[scale_profile])


def limits_from_payload(payload):
    """Named profile, or the six numbers typed in the filter boxes."""
    if not isinstance(payload, dict):
        raise ValueError("JSON request body must be an object.")
    raw = payload.get("limits")
    if not raw:
        profile = payload.get("scale_profile") or "acik_ocak_galeri"
        if profile not in SCALE_PROFILES:
            raise ValueError("Bilinmeyen ölçek profili.")
        return profile
    if not isinstance(raw, dict):
        raise ValueError("Sınırlar bir nesne olmalı.")

    def number(name, low, high):
        value = raw.get(name)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{name} sayı olmalı.")
        if not math.isfinite(value) or not low <= float(value) <= high:
            raise ValueError(f"{name} {low} ile {high} arasında olmalı.")
        return float(value)

    same = number("same_m", 0, 5000)
    nearest = number("nearest_m", 0, 5000)
    strike = number("strike_deg", 0, 180)
    dip = number("dip_deg", 0, 90)
    band = number("band_m", 0, 10000)
    far = number("far_m", 0, 10000)
    if not same < band < far:
        raise ValueError("Aynı kot, ara kot ve uzak kot küçükten büyüğe olmalı.")
    return {
        "custom": True,
        "same": same,
        "nearest": nearest,
        "strike": strike,
        "dip": dip,
        "face_angle": _FNG_DEFAULT_FACE_ANGLE_DEG,
        "pro_relative": band,
        "bands": (
            (same, band, "band_pro_custom", PRIORITY_2_CROSS_LEVEL),
            (band, far, "band_custom_2", PRIORITY_3_STEP_LEVEL),
        ),
    }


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


def _fng_default_face_angle():
    """Datamine FNG default when the feature has no usable dip."""
    limits = _profile_limits.get()
    if limits is None:
        return _FNG_DEFAULT_FACE_ANGLE_DEG
    return float(limits.get("face_angle", _FNG_DEFAULT_FACE_ANGLE_DEG))


def _pro_relative_m():
    """Datamine PRO Relative projection-distance ceiling for the first step-out."""
    limits = _profile_limits.get()
    if limits is None:
        return _PRO_RELATIVE_M
    return float(limits.get("pro_relative", limits["bands"][0][1]))


def _cell_m():
    return max(_CELL_M, _search_pad_m())


def _search_pad_m():
    """XY pad must cover PRO setback at a gentle FNG face angle."""
    face = max(_MIN_FACE_ANGLE_FOR_SEARCH_DEG, _fng_default_face_angle())
    setback = _pro_relative_m() / math.tan(math.radians(face))
    return _max_nearest() + setback


def associate_faults(
    faults,
    scale_profile=None,
    same_level_only=False,
    different_level_sets_only=False,
):
    """Return same-level, then stepwise cross-level, fault pairs.

    ``different_level_sets_only`` is for saved gallery representatives: skip
    within-set same-level work (already done when the set was saved) and only
    pair traces that carry distinct ``level_set_id`` attributes.
    """
    token = _push_profile(scale_profile)
    try:
        usable = [feature for feature in faults if _attitude(feature) is not None]
        return _staged_pairs(
            usable,
            usable,
            kind="fault",
            same_level_only=same_level_only,
            different_level_sets_only=different_level_sets_only,
        )
    finally:
        _profile_limits.reset(token)


def associate_fault_contacts(
    faults,
    contacts,
    scale_profile=None,
    same_level_only=False,
    different_level_sets_only=False,
):
    """Return fault-contact pairs using the same elevation stages."""
    token = _push_profile(scale_profile)
    try:
        usable_faults = [feature for feature in faults if _attitude(feature) is not None]
        usable_contacts = [
            feature for feature in contacts if _attitude(feature) is not None
        ]
        return _staged_pairs(
            usable_faults,
            usable_contacts,
            kind="contact",
            same_level_only=same_level_only,
            different_level_sets_only=different_level_sets_only,
        )
    finally:
        _profile_limits.reset(token)


def _staged_pairs(
    left_features,
    right_features,
    kind,
    same_level_only=False,
    different_level_sets_only=False,
):
    same_level = []
    if not different_level_sets_only:
        for first, second in _candidate_pairs(left_features, right_features, kind):
            gap = _elevation_gap(first, second)
            if gap > _same_level_m() or not _structurally_compatible(first, second, kind):
                continue
            same_level.append((first, second, gap, "same_level", PRIORITY_1_SAME_LEVEL))

    if same_level_only:
        selected = same_level
        if kind == "fault":
            selected = _limit_end_neighbors(selected)
        candidates = [
            _candidate(first, second, gap, stage, tier, kind)
            for first, second, gap, stage, tier in selected
        ]
        if kind == "fault":
            _mark_auto_merged(candidates)
            _assign_chains(candidates)
        from backend.modeling.relation_kinds import annotate_relation_kinds

        return annotate_relation_kinds(candidates)

    anchored = _ids(same_level)
    band_pairs = []
    for index, (lower, upper, stage, tier) in enumerate(_bands()):
        found = []
        for first, second in _candidate_pairs(left_features, right_features, kind):
            if different_level_sets_only and not _different_level_sets(first, second):
                continue
            gap = _elevation_gap(first, second)
            if not lower < gap <= upper:
                continue
            # PRO Relative band (index 0): Datamine-style lone up/down probe is
            # allowed without a same-level pair. Wider bands stay stepwise.
            if index > 0 and first.id not in anchored and second.id not in anchored:
                continue
            if index == 0 and anchored and (
                first.id not in anchored and second.id not in anchored
            ):
                # When same-level anchors exist, PRO still extends from them;
                # unpaired remote pairs wait for a later stepwise link.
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
    from backend.modeling.relation_kinds import annotate_relation_kinds

    return annotate_relation_kinds(candidates)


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


def _custom_limits():
    limits = _profile_limits.get()
    if isinstance(limits, dict) and limits.get("custom"):
        return limits
    return None


def _mark_auto_merged(candidates):
    custom = _custom_limits()
    distance_limit = custom["nearest"] if custom else _AUTO_DISTANCE_M
    z_limit = custom["same"] if custom else _AUTO_Z_M
    for candidate in candidates:
        evidence = candidate["continuation_evidence"]
        geometry = candidate["geometry"]
        endpoint_gap = min(
            evidence["end_gap_a_m"],
            evidence["end_gap_b_m"],
        )
        close = min(endpoint_gap, geometry["centroid_distance_m"]) <= distance_limit
        same_elevation = (
            evidence["z_interval_gap_m"] <= z_limit
            and evidence["centroid_z_difference_m"] <= z_limit
        )
        strike_limit = custom["strike"] if custom else _AUTO_ANGLE_DEG
        dip_limit = custom["dip"] if custom else _AUTO_ANGLE_DEG
        dip_difference = evidence["dip_difference_deg"]
        aligned = evidence["strike_difference_deg"] <= strike_limit and (
            dip_difference is None or dip_difference <= dip_limit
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


def _level_set_id(feature):
    attributes = getattr(feature, "attributes", None) or {}
    value = attributes.get("level_set_id")
    if value is None or value == "":
        return None
    return str(value)


def _different_level_sets(first, second):
    left = _level_set_id(first)
    right = _level_set_id(second)
    if left is None or right is None:
        return True
    return left != right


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
    gap = _elevation_gap(first, second)
    if gap <= _same_level_m():
        if kind == "fault" and not _continues_along_strike(first, second):
            return False
        return _horizontal_nearest(first, second) <= _max_nearest()
    # Cross-level: Datamine PRO after FNG face angle, not raw plan distance.
    return _pro_projected_nearest(first, second) <= _max_nearest()


def _face_angle_deg(feature):
    """FNG face angle: usable dip, else Datamine default (60°)."""
    attitude = _attitude(feature)
    if attitude is not None and attitude[1] is not None:
        dip = float(attitude[1])
        if 0.0 < dip <= 90.0:
            return dip
    return _fng_default_face_angle()


def _dip_direction_xy(feature):
    """Unit vector in dip direction (east, north); 0° = north, clockwise."""
    attitude = _attitude(feature)
    if attitude is None:
        return (0.0, 1.0)
    direction = attitude[2]
    if direction is None:
        direction = (float(attitude[0]) + 90.0) % 360.0
    radians = math.radians(float(direction) % 360.0)
    return (math.sin(radians), math.cos(radians))


def _project_points_pro(points, delta_z, face_angle_deg, dip_dir_xy):
    """Project points by vertical ΔZ using FNG face angle (Datamine PRO).

    Help text: projection is vertical in Z; face angle from ``set-face-angle``.
    Horizontal setback = |ΔZ| / tan(face_angle). Up-dip when rising, down-dip
    when falling. Near-vertical faces keep XY fixed.
    """
    if abs(delta_z) <= 1e-12:
        return [list(point) for point in points]
    face = min(90.0, max(0.1, float(face_angle_deg)))
    if face >= 89.999:
        return [[point[0], point[1], point[2] + delta_z] for point in points]
    setback = abs(delta_z) / math.tan(math.radians(face))
    # Rising → move opposite dip direction (up-dip); falling → down-dip.
    sign = -1.0 if delta_z > 0.0 else 1.0
    shift_e = sign * setback * dip_dir_xy[0]
    shift_n = sign * setback * dip_dir_xy[1]
    return [
        [point[0] + shift_e, point[1] + shift_n, point[2] + delta_z]
        for point in points
    ]


def _horizontal_nearest_points(left_points, right_points):
    best = math.inf
    for origin in left_points:
        for target in right_points:
            best = min(
                best,
                math.hypot(origin[0] - target[0], origin[1] - target[1]),
            )
    return best


def _pro_projected_nearest(first, second):
    """Nearest plan distance after PRO-projecting each string onto the other Z."""
    first_z = centroid(first.points)[2]
    second_z = centroid(second.points)[2]
    toward_second = _project_points_pro(
        first.points,
        second_z - first_z,
        _face_angle_deg(first),
        _dip_direction_xy(first),
    )
    toward_first = _project_points_pro(
        second.points,
        first_z - second_z,
        _face_angle_deg(second),
        _dip_direction_xy(second),
    )
    return min(
        _horizontal_nearest_points(toward_second, second.points),
        _horizontal_nearest_points(first.points, toward_first),
    )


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
    strike_difference, dip_difference = _pair_angles(first, second)
    evidence = {
        "level_stage": stage,
        "z_interval_gap_m": gap,
        "orientation_source": first_attitude[3],
        "strike_difference_deg": strike_difference,
        "dip_difference_deg": dip_difference,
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
    if attributes.get("orientation_status") == "plan_strike_only" and "strike" in attributes:
        return (
            float(attributes["strike"]),
            _finite_or_none(attributes.get("dip")),
            _finite_or_none(attributes.get("dip_direction")),
            "plan_strike",
        )
    if (
        attributes.get("orientation_status") == "computed_unvalidated"
        and "strike" in attributes
        and _finite_or_none(attributes.get("dip")) is not None
        and _finite_or_none(attributes.get("dip_direction")) is not None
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


def _finite_or_none(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not math.isfinite(value):
        return None
    return float(value)


def _pair_angles(first, second):
    """Compare the tips that face each other, not the mean of each trace.

    A curved fault can change direction along its length. The strike and the
    plunge used here belong to the end segment nearest the other trace.
    """
    first_tip = _end_segment_angles(first, second)
    second_tip = _end_segment_angles(second, first)
    first_attitude = _attitude(first)
    second_attitude = _attitude(second)
    if first_tip is not None and second_tip is not None:
        return (
            _strike_difference(first_tip[0], second_tip[0]),
            abs(first_tip[1] - second_tip[1]),
        )
    strike_difference = _strike_difference(first_attitude[0], second_attitude[0])
    if first_attitude[1] is None or second_attitude[1] is None:
        return strike_difference, None
    return strike_difference, abs(first_attitude[1] - second_attitude[1])


def _end_segment_angles(feature, other):
    points = list(getattr(feature, "points", ()) or [])
    other_points = list(getattr(other, "points", ()) or [])
    if len(points) < 2 or not other_points:
        return None
    tip_index = min(
        range(len(points)),
        key=lambda index: min(
            _horizontal_point_distance(points[index], point) for point in other_points
        ),
    )
    if tip_index == 0:
        incident = ((points[0], points[1]),)
    elif tip_index == len(points) - 1:
        incident = ((points[-2], points[-1]),)
    else:
        incident = (
            (points[tip_index - 1], points[tip_index]),
            (points[tip_index], points[tip_index + 1]),
        )
    best = None
    best_key = None
    for start, end in incident:
        east = float(end[0]) - float(start[0])
        north = float(end[1]) - float(start[1])
        rise = float(end[2]) - float(start[2])
        horizontal = math.hypot(east, north)
        if horizontal < 0.01:
            continue
        plunge = math.degrees(math.atan2(abs(rise), horizontal))
        strike = math.degrees(math.atan2(east, north)) % 360.0
        key = (horizontal, -plunge)
        if best_key is None or key > best_key:
            best_key = key
            best = (strike, plunge)
    return best


def _orientation_compatible(first, second):
    first_attitude = _attitude(first)
    second_attitude = _attitude(second)
    if first_attitude is None or second_attitude is None:
        return False
    strike_difference, dip_difference = _pair_angles(first, second)
    if strike_difference > _max_strike():
        return False
    if dip_difference is None:
        return True
    return dip_difference <= _max_dip()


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


def continuation_polylines(features, scale_profile=None):
    """Join same-kind traces the auto-merge rule already treats as one string.

    Only pairs whose polyline ends lie within the auto-merge distance are
    written as one 3D polyline. A close centroid with distant ends stays
    separate, so stacked traces are not bridged.
    """
    usable = [feature for feature in features if len(getattr(feature, "points", ())) >= 2]
    if not usable:
        return []
    parent = list(range(len(usable)))

    def find(index):
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    def union(left, right):
        left, right = find(left), find(right)
        if left != right:
            parent[right] = left

    join_limit = _AUTO_DISTANCE_M
    if isinstance(scale_profile, dict) and scale_profile.get("custom"):
        join_limit = float(scale_profile["nearest"])
    index_by_id = {feature.id: index for index, feature in enumerate(usable)}
    for candidate in associate_faults(usable, scale_profile=scale_profile):
        if candidate.get("relation_status") != "AUTO_MERGED":
            continue
        left = index_by_id.get(candidate.get("fault_a"))
        right = index_by_id.get(candidate.get("fault_b"))
        if left is None or right is None:
            continue
        if _endpoint_distance(usable[left], usable[right]) > join_limit:
            continue
        union(left, right)

    groups = {}
    for index, feature in enumerate(usable):
        groups.setdefault(find(index), []).append(feature)

    polylines = []
    for members in groups.values():
        for used, points in _stitch_members(members, join_limit):
            seed = max(used, key=_polyline_length)
            polylines.append(
                {
                    "layer": seed.layer or "0",
                    "points": points,
                    "member_count": len(used),
                }
            )
    return polylines


def _endpoint_distance(first, second):
    first_ends = (first.points[0], first.points[-1])
    second_ends = (second.points[0], second.points[-1])
    return min(
        _point_distance(start, end)
        for start in first_ends
        for end in second_ends
    )


def _point_distance(left, right):
    return math.hypot(
        float(left[0]) - float(right[0]),
        float(left[1]) - float(right[1]),
        float(left[2]) - float(right[2]),
    )


def _horizontal_point_distance(left, right):
    return math.hypot(
        float(left[0]) - float(right[0]),
        float(left[1]) - float(right[1]),
    )


def _copy_points(feature):
    return [
        (float(point[0]), float(point[1]), float(point[2]))
        for point in feature.points
    ]


def _polyline_length(feature):
    points = feature.points
    return sum(
        _point_distance(points[index - 1], points[index])
        for index in range(1, len(points))
    )


def _attach_open_string(chain, points, limit):
    segment = list(points)
    options = (
        (_point_distance(chain[-1], segment[0]), "end", segment),
        (_point_distance(chain[-1], segment[-1]), "end", list(reversed(segment))),
        (_point_distance(chain[0], segment[-1]), "start", segment),
        (_point_distance(chain[0], segment[0]), "start", list(reversed(segment))),
    )
    gap, side, ordered = min(options, key=lambda item: item[0])
    if gap > limit:
        return None
    if side == "end":
        if gap <= 1e-4:
            return chain + ordered[1:]
        return chain + ordered
    if gap <= 1e-4:
        return ordered[:-1] + chain
    return ordered + chain


def _stitch_members(members, limit=_AUTO_DISTANCE_M):
    remaining = sorted(members, key=_polyline_length, reverse=True)
    chains = []
    while remaining:
        seed = remaining.pop(0)
        chain = _copy_points(seed)
        used = [seed]
        progressed = True
        while progressed and remaining:
            progressed = False
            for index, member in enumerate(remaining):
                attached = _attach_open_string(
                    chain,
                    _copy_points(member),
                    limit,
                )
                if attached is None:
                    continue
                chain = attached
                used.append(remaining.pop(index))
                progressed = True
                break
        chains.append((used, chain))
    return chains


def _xy_near(first, second):
    first_x = [point[0] for point in first.points]
    first_y = [point[1] for point in first.points]
    second_x = [point[0] for point in second.points]
    second_y = [point[1] for point in second.points]
    pad = _search_pad_m()
    return not (
        max(first_x) + pad < min(second_x)
        or max(second_x) + pad < min(first_x)
        or max(first_y) + pad < min(second_y)
        or max(second_y) + pad < min(first_y)
    )
