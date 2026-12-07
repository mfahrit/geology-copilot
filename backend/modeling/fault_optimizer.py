"""Local fault influence radii and bbox-limited overprinting pairs.

Full-model correlation is limited to fault pairs whose 3D bounding boxes
intersect. Only pairs approved by the V0.6 continuation tiers (Priority 1
or Priority 2) are emitted as overprinting relations.
"""

import math
from statistics import median

from backend.analysis.fault_correlation import compare_faults, is_high_priority_tier

PRIMARY = "PRIMARY"
SECONDARY = "SECONDARY"
_INTERMEDIATE_LENGTH_RATIO = 0.25
_MINOR_AXIS_RATIO = 0.1


def trace_length(points):
    """Return the polyline arc length in the same units as the coordinates."""
    if not points:
        return 0.0
    length = 0.0
    previous = _xyz(points[0])
    for point in points[1:]:
        current = _xyz(point)
        length += math.dist(previous, current)
        previous = current
    return length


def influence_ellipsoid(fault):
    """Radius of a local influence ellipsoid scaled by the fault trace.

    ``major_axis`` is half the trace length, so a short fault cannot span the
    model. ``intermediate_axis`` follows the down-dip extent when elevation
    and dip are available, otherwise a quarter of the major radius.
    ``minor_axis`` stays an order of magnitude smaller than the intermediate
    radius.
    """
    length = trace_length(fault.points)
    major_axis = length / 2.0
    intermediate_axis = _intermediate_axis(fault, major_axis)
    minor_axis = intermediate_axis * _MINOR_AXIS_RATIO
    return {
        "fault_id": fault.id,
        "trace_length_m": length,
        "major_axis": major_axis,
        "intermediate_axis": intermediate_axis,
        "minor_axis": minor_axis,
    }


def optimize_faults(faults):
    """Classify faults and list correlation-approved cutting pairs.

    Size class uses the median trace length: faults at or above the median are
    PRIMARY and shorter faults are SECONDARY. Overprinting is reported only
    when the bounding boxes intersect and ``compare_faults`` assigns Priority
    1 or Priority 2.
    """
    if len({fault.id for fault in faults}) != len(faults):
        raise ValueError("Fault IDs must be unique.")

    profiles = [influence_ellipsoid(fault) for fault in faults]
    threshold = median(profile["trace_length_m"] for profile in profiles) if profiles else 0.0
    for profile in profiles:
        profile["size_class"] = (
            PRIMARY if profile["trace_length_m"] >= threshold else SECONDARY
        )

    by_id = {profile["fault_id"]: profile for profile in profiles}
    boxes = {fault.id: bounding_box(fault.points) for fault in faults}
    overprinting = []
    for index, older_candidate in enumerate(faults):
        for younger_candidate in faults[index + 1 :]:
            if not boxes_intersect(boxes[older_candidate.id], boxes[younger_candidate.id]):
                continue
            approved = _approved_correlation(older_candidate, younger_candidate)
            if approved is None:
                continue
            first_profile = by_id[older_candidate.id]
            second_profile = by_id[younger_candidate.id]
            older_id, younger_id = _overprinting_roles(first_profile, second_profile)
            fault_a, fault_b = sorted((older_candidate.id, younger_candidate.id))
            from backend.modeling.relation_kinds import (
                TRUNCATION,
                annotate_relation_kind,
            )

            overprinting.append(
                annotate_relation_kind(
                    {
                        "fault_a": fault_a,
                        "fault_b": fault_b,
                        "older_fault": older_id,
                        "younger_fault": younger_id,
                        "priority_tier": approved["priority_tier"],
                        "correlation_approved": True,
                        "relation_kind": TRUNCATION,
                    },
                    source="overprinting",
                )
            )

    overprinting.sort(key=lambda item: (item["fault_a"], item["fault_b"]))
    return {
        "length_threshold_m": threshold,
        "faults": profiles,
        "overprinting": overprinting,
    }


def bounding_box(points):
    """Axis-aligned XYZ bounds ``(xmin, ymin, zmin, xmax, ymax, zmax)``."""
    if not points:
        raise ValueError("Bounding box requires at least one point.")
    xs, ys, zs = zip(*(_xyz(point) for point in points))
    return (min(xs), min(ys), min(zs), max(xs), max(ys), max(zs))


def boxes_intersect(first, second):
    """Return True when two closed axis-aligned boxes touch or overlap."""
    return not (
        first[3] < second[0]
        or second[3] < first[0]
        or first[4] < second[1]
        or second[4] < first[1]
        or first[5] < second[2]
        or second[5] < first[2]
    )


def _intermediate_axis(fault, major_axis):
    if major_axis == 0.0:
        return 0.0
    fallback = major_axis * _INTERMEDIATE_LENGTH_RATIO
    attributes = fault.attributes or {}
    dip = attributes.get("dip")
    if not _is_finite_number(dip) or not 0 < dip <= 90:
        return fallback
    elevations = [point[2] for point in fault.points]
    z_span = max(elevations) - min(elevations)
    sin_dip = math.sin(math.radians(dip))
    if z_span <= 0.0 or sin_dip <= 1e-12:
        return fallback
    down_dip_radius = (z_span / sin_dip) / 2.0
    return min(major_axis, down_dip_radius)


def _approved_correlation(first, second):
    if first.attributes.get("is_single_trace") or second.attributes.get("is_single_trace"):
        return None
    result = compare_faults(first, second)
    if not is_high_priority_tier(result["priority_tier"]):
        return None
    return result


def _overprinting_roles(first, second):
    """Return ``(older_id, younger_id)`` for a cutting pair.

    A SECONDARY fault is treated as the younger cutter of a PRIMARY fault.
    Equal classes break the tie toward the shorter trace, then the later id.
    """
    if first["size_class"] != second["size_class"]:
        if first["size_class"] == SECONDARY:
            return second["fault_id"], first["fault_id"]
        return first["fault_id"], second["fault_id"]
    if first["trace_length_m"] != second["trace_length_m"]:
        if first["trace_length_m"] < second["trace_length_m"]:
            return second["fault_id"], first["fault_id"]
        return first["fault_id"], second["fault_id"]
    ordered = sorted((first["fault_id"], second["fault_id"]))
    return ordered[0], ordered[1]


def _xyz(point):
    if len(point) != 3 or any(not _is_finite_number(value) for value in point):
        raise ValueError("Fault geometry requires finite XYZ points.")
    return (float(point[0]), float(point[1]), float(point[2]))


def _is_finite_number(value):
    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and math.isfinite(value)
    )
