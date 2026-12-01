import math


def require_shared_spatial_reference(first, second):
    first_reference = first.spatial_reference
    second_reference = second.spatial_reference
    if first_reference != second_reference:
        raise ValueError("Features use different spatial reference metadata.")
    if (
        first_reference.get("crs") in (None, "", "unknown")
        or first_reference.get("sources_share_reference") is not True
    ):
        raise ValueError("Spatial comparison requires a known shared CRS.")


def measure_point_clouds(first_points, second_points):
    if not first_points or not second_points:
        raise ValueError("Spatial comparison requires non-empty point clouds.")

    for points in (first_points, second_points):
        for point in points:
            if len(point) != 3 or any(
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
                for value in point
            ):
                raise ValueError("Spatial comparison requires finite XYZ points.")

    first_centroid = centroid(first_points)
    second_centroid = centroid(second_points)
    first_z = [point[2] for point in first_points]
    second_z = [point[2] for point in second_points]

    return {
        "centroid_distance_m": _distance(first_centroid, second_centroid),
        "nearest_sample_distance_m": min(
            _distance(first_point, second_point)
            for first_point in first_points
            for second_point in second_points
        ),
        "z_interval_gap_m": max(
            0,
            min(first_z) - max(second_z),
            min(second_z) - max(first_z),
        ),
    }


def centroid(points):
    if not points:
        raise ValueError("Centroid requires a non-empty point cloud.")
    return tuple(
        sum(point[axis] for point in points) / len(points)
        for axis in range(3)
    )


def plane_normal(dip, dip_direction):
    if (
        isinstance(dip, bool)
        or not isinstance(dip, (int, float))
        or not math.isfinite(dip)
        or not 0 <= dip <= 90
        or isinstance(dip_direction, bool)
        or not isinstance(dip_direction, (int, float))
        or not math.isfinite(dip_direction)
        or not 0 <= dip_direction < 360
    ):
        raise ValueError("Plane orientation angles are outside valid ranges.")

    dip_radians = math.radians(dip)
    direction_radians = math.radians(dip_direction)
    sin_dip = 1.0 if dip == 90 else math.sin(dip_radians)
    cos_dip = 0.0 if dip == 90 else math.cos(dip_radians)
    return (
        sin_dip * math.sin(direction_radians),
        sin_dip * math.cos(direction_radians),
        cos_dip,
    )


def acute_plane_angle_deg(
    first_dip,
    first_dip_direction,
    second_dip,
    second_dip_direction,
):
    """Return the acute 3D dihedral angle (0..90 deg) between two planes."""
    first_normal = plane_normal(first_dip, first_dip_direction)
    second_normal = plane_normal(second_dip, second_dip_direction)
    normal_dot = sum(
        first_component * second_component
        for first_component, second_component in zip(first_normal, second_normal)
    )
    return math.degrees(math.acos(min(1.0, abs(normal_dot))))


def _distance(first, second):
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(first, second)))


def _point_to_segment_distance(point, seg_start, seg_end, dimensions=3):
    ab = [seg_end[i] - seg_start[i] for i in range(dimensions)]
    ap = [point[i] - seg_start[i] for i in range(dimensions)]
    denom = sum(component * component for component in ab)
    if denom <= 1e-12:
        t = 0.0
    else:
        t = max(
            0.0,
            min(1.0, sum(a * b for a, b in zip(ap, ab)) / denom),
        )
    projected = [seg_start[i] + t * ab[i] for i in range(dimensions)]
    return math.sqrt(
        sum((point[i] - projected[i]) ** 2 for i in range(dimensions))
    )


def _segment_to_segment_distance(p1, p2, q1, q2, dimensions=3):
    u = [p2[i] - p1[i] for i in range(dimensions)]
    v = [q2[i] - q1[i] for i in range(dimensions)]
    w = [p1[i] - q1[i] for i in range(dimensions)]
    a = sum(x * x for x in u)
    b = sum(x * y for x, y in zip(u, v))
    c = sum(x * x for x in v)
    d = sum(x * y for x, y in zip(u, w))
    e = sum(x * y for x, y in zip(v, w))
    denominator = a * c - b * b
    small = 1e-12
    s_num, s_den = 0.0, denominator
    t_num, t_den = 0.0, denominator

    if denominator < small:
        s_num, s_den = 0.0, 1.0
        t_num, t_den = e, c
    else:
        s_num = b * e - c * d
        t_num = a * e - b * d
        if s_num < 0.0:
            s_num = 0.0
            t_num = e
            t_den = c
        elif s_num > s_den:
            s_num = s_den
            t_num = e + b
            t_den = c

    if t_num < 0.0:
        t_num = 0.0
        if -d < 0.0:
            s_num = 0.0
        elif -d > a:
            s_num = s_den
        else:
            s_num = -d
            s_den = a
    elif t_num > t_den:
        t_num = t_den
        if (-d + b) < 0.0:
            s_num = 0.0
        elif (-d + b) > a:
            s_num = s_den
        else:
            s_num = -d + b
            s_den = a

    sc = 0.0 if abs(s_num) < small or abs(s_den) < small else s_num / s_den
    tc = 0.0 if abs(t_num) < small or abs(t_den) < small else t_num / t_den
    closest_first = [p1[i] + sc * u[i] for i in range(dimensions)]
    closest_second = [q1[i] + tc * v[i] for i in range(dimensions)]
    distance = math.sqrt(
        sum((closest_first[i] - closest_second[i]) ** 2 for i in range(dimensions))
    )
    return distance, closest_first, closest_second


def _min_endpoint_to_polyline_distance(endpoints, polyline_points):
    if len(polyline_points) < 2:
        return min(
            _distance(endpoint, point)
            for endpoint in endpoints
            for point in polyline_points
        )
    return min(
        _point_to_segment_distance(
            endpoint,
            polyline_points[index],
            polyline_points[index + 1],
        )
        for endpoint in endpoints
        for index in range(len(polyline_points) - 1)
    )


def measure_polyline_intersection(first_points, second_points):
    """Measure closest 3D/XY segment approaches and endpoint contacts."""
    if len(first_points) < 2 or len(second_points) < 2:
        raise ValueError(
            "Polyline intersection requires at least two points per feature."
        )

    best_3d = (math.inf, None, None)
    best_xy = math.inf
    for i in range(len(first_points) - 1):
        for j in range(len(second_points) - 1):
            dist_3d, c_a, c_b = _segment_to_segment_distance(
                first_points[i],
                first_points[i + 1],
                second_points[j],
                second_points[j + 1],
                dimensions=3,
            )
            if dist_3d < best_3d[0]:
                best_3d = (dist_3d, c_a, c_b)
            dist_xy, _, _ = _segment_to_segment_distance(
                first_points[i],
                first_points[i + 1],
                second_points[j],
                second_points[j + 1],
                dimensions=2,
            )
            if dist_xy < best_xy:
                best_xy = dist_xy

    first_endpoint_distance = _min_endpoint_to_polyline_distance(
        (first_points[0], first_points[-1]),
        second_points,
    )
    second_endpoint_distance = _min_endpoint_to_polyline_distance(
        (second_points[0], second_points[-1]),
        first_points,
    )
    return {
        "min_segment_distance_3d_m": best_3d[0],
        "min_segment_distance_xy_m": best_xy,
        "first_endpoint_distance_m": first_endpoint_distance,
        "second_endpoint_distance_m": second_endpoint_distance,
        "closest_point_a": best_3d[1],
        "closest_point_b": best_3d[2],
    }
