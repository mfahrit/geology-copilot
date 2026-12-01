import numpy as np

from backend.analysis.plane_analysis import PlaneAnalysis

_MIN_Z_SPAN_M = 0.5
_NEAR_HORIZONTAL_DIP_DEG = 5.0


def analyze_fault_orientation(points):
    point_array = np.asarray(points, dtype=float)
    if point_array.ndim != 2 or point_array.shape[1] != 3:
        raise ValueError("Fault orientation requires XYZ point coordinates.")
    if not np.isfinite(point_array).all():
        raise ValueError("Fault orientation contains non-finite coordinates.")
    if len(point_array) < 3:
        return {
            "orientation_status": "not_computed",
            "orientation_reason": "requires_at_least_three_points",
        }

    z_span = float(np.ptp(point_array[:, 2]))
    if z_span < _MIN_Z_SPAN_M:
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
            "ground_truth_validated": False,
        },
    }
