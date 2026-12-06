"""Strike and dip from a fault or contact trace.

Open LINE and POLYLINE fragments are joined first when their endpoints meet.
A plane is fitted only after that join, and only when the trace can define one.
"""

import math

import numpy as np

from backend.analysis.plane_analysis import PlaneAnalysis

STITCH_TOLERANCE_M = 0.05
_MIN_Z_SPAN_M = 0.5
_MIN_XY_SPAN_M = 0.01
_NEAR_HORIZONTAL_DIP_DEG = 5.0


def stitch_polylines(polylines, tolerance=STITCH_TOLERANCE_M):
    """Join fragments whose endpoints lie within ``tolerance`` metres.

    A point that several fragments meet at stays a junction, so only a
    simple chain becomes one trace. Each returned list is one open trace
    in vertex order.
    """
    cleaned = []
    for polyline in polylines:
        points = [[float(value) for value in point] for point in polyline]
        if len(points) >= 2:
            cleaned.append(points)
    count = len(cleaned)
    if count == 0:
        return []

    partners = {}
    for index in range(count):
        partners[(index, 0)] = []
        partners[(index, 1)] = []
    for index in range(count):
        for other in range(index + 1, count):
            for end in (0, 1):
                for other_end in (0, 1):
                    if _distance(_end_point(cleaned[index], end), _end_point(cleaned[other], other_end)) <= tolerance:
                        partners[(index, end)].append((other, other_end))
                        partners[(other, other_end)].append((index, end))

    links = {}
    for key, options in partners.items():
        if len(options) != 1:
            continue
        other = options[0]
        if len(partners[other]) == 1:
            links[key] = other

    visited = set()
    chains = []
    for start in range(count):
        if start in visited:
            continue
        if (start, 0) not in links:
            enter_end = 0
        elif (start, 1) not in links:
            enter_end = 1
        else:
            enter_end = 0
        points = []
        index = start
        while True:
            visited.add(index)
            if enter_end == 0:
                ordered = cleaned[index]
                leave_end = 1
            else:
                ordered = list(reversed(cleaned[index]))
                leave_end = 0
            if not points:
                points.extend(ordered)
            elif _distance(points[-1], ordered[0]) <= tolerance:
                points.extend(ordered[1:])
            else:
                points.extend(ordered)
            nxt = links.get((index, leave_end))
            if nxt is None or nxt[0] in visited:
                break
            index, enter_end = nxt
        chains.append(points)
    return chains


def orient_stitched_traces(polylines, tolerance=STITCH_TOLERANCE_M):
    """Stitch coincident fragments, then read each resulting trace."""
    return [
        analyze_fault_orientation(points)
        for points in stitch_polylines(polylines, tolerance=tolerance)
    ]


def analyze_fault_orientation(points):
    point_array = np.asarray(points, dtype=float)
    if point_array.ndim != 2 or point_array.shape[1] != 3:
        raise ValueError("Fault orientation requires XYZ point coordinates.")
    if not np.isfinite(point_array).all():
        raise ValueError("Fault orientation contains non-finite coordinates.")
    if len(point_array) < 2:
        return {
            "orientation_status": "not_computed",
            "orientation_reason": "requires_at_least_two_points",
        }

    z_span = float(np.ptp(point_array[:, 2]))
    # A single segment, or a trace that stays inside half a metre of elevation,
    # does not define a plane. Keep the map strike and leave dip empty.
    if len(point_array) < 3 or z_span < _MIN_Z_SPAN_M:
        plan = _plan_strike(point_array, z_span=z_span)
        if plan is not None:
            return plan
        if len(point_array) < 3:
            return {
                "orientation_status": "not_computed",
                "orientation_reason": "requires_at_least_three_points",
            }
        return {
            "orientation_status": "not_computed",
            "orientation_reason": "insufficient_elevation_range",
            "z_span_m": z_span,
        }

    centered = point_array - point_array.mean(axis=0)
    singular_values = np.linalg.svd(centered, compute_uv=False)
    rank_tolerance = (
        np.finfo(float).eps * max(centered.shape) * singular_values[0]
    )
    if singular_values[0] == 0 or singular_values[1] <= rank_tolerance:
        return {
            "orientation_status": "not_computed",
            "orientation_reason": "collinear_points",
        }

    plane = PlaneAnalysis.fit_plane(points)
    if plane is None:
        return {
            "orientation_status": "not_computed",
            "orientation_reason": "plane_fit_unavailable",
        }

    return {
        "orientation_status": "computed_unvalidated",
        "strike": plane["strike"],
        "dip": plane["dip"],
        "dip_direction": plane["dip_direction"],
        "orientation_quality": {
            "normal_stability_ratio": float(
                singular_values[1] / singular_values[0]
            ),
            "planarity_ratio": float(
                singular_values[2] / singular_values[1]
            ),
            "z_span_m": z_span,
            "near_horizontal": bool(plane["dip"] < _NEAR_HORIZONTAL_DIP_DEG),
            "plan_strike_only": False,
            "surface_eligible": True,
            "ground_truth_validated": False,
        },
    }


def _plan_strike(point_array, *, z_span):
    """Map strike from the horizontal extent. Dip stays unknown."""
    xy = point_array[:, :2]
    if len(point_array) == 2:
        east = float(xy[1, 0] - xy[0, 0])
        north = float(xy[1, 1] - xy[0, 1])
    else:
        centered = xy - xy.mean(axis=0)
        _u, singular_values, vt = np.linalg.svd(centered, full_matrices=False)
        if singular_values[0] == 0:
            return None
        east = float(vt[0, 0])
        north = float(vt[0, 1])

    horizontal = math.hypot(east, north)
    if horizontal < _MIN_XY_SPAN_M:
        return None

    strike = math.degrees(math.atan2(east, north)) % 360.0
    return {
        "orientation_status": "plan_strike_only",
        "strike": strike,
        "dip": None,
        "dip_direction": None,
        "orientation_quality": {
            "z_span_m": float(z_span),
            "near_horizontal": True,
            "plan_strike_only": True,
            "surface_eligible": False,
            "ground_truth_validated": False,
        },
    }


def _end_point(points, end):
    return points[0] if end == 0 else points[-1]


def _distance(first, second):
    return math.dist(
        (float(first[0]), float(first[1]), float(first[2])),
        (float(second[0]), float(second[1]), float(second[2])),
    )
