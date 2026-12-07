"""Adapt Fault and Contact features to LoopStructural structural data."""

import math

import pandas as pd
from scipy.spatial.distance import euclidean

from backend.analysis.spatial_metrics import plane_normal
from backend.modeling.dip_source import STATUS_READY, resolve_dip_source

DEFAULT_MIN_SPACING_M = 2.0
LOOPSTRUCTURAL_COLUMNS = (
    "X",
    "Y",
    "Z",
    "nx",
    "ny",
    "nz",
    "feature_name",
    "val",
)


def thin_points(points, min_spacing=DEFAULT_MIN_SPACING_M):
    """Keep points so consecutive kept samples are at least min_spacing apart.

    The first vertex is always retained. Later vertices are kept only when
    their Euclidean distance to the last kept vertex is at least min_spacing.
    """
    if isinstance(min_spacing, bool) or not isinstance(min_spacing, (int, float)):
        raise ValueError("min_spacing must be a non-negative finite number.")
    if not math.isfinite(min_spacing) or min_spacing < 0:
        raise ValueError("min_spacing must be a non-negative finite number.")
    if not points:
        return []

    kept = [_as_xyz(points[0])]
    for point in points[1:]:
        candidate = _as_xyz(point)
        if euclidean(kept[-1], candidate) >= min_spacing:
            kept.append(candidate)
    return kept


def features_to_observations(features, min_spacing=DEFAULT_MIN_SPACING_M):
    """Convert features into LoopStructural observation records."""
    observations = []
    for feature in features:
        observations.extend(
            _feature_observations(feature, min_spacing=min_spacing)
        )
    return observations


def features_to_dataframe(features, min_spacing=DEFAULT_MIN_SPACING_M):
    """Return a DataFrame with LoopStructural structural-data columns."""
    observations = features_to_observations(features, min_spacing=min_spacing)
    return pd.DataFrame(observations, columns=list(LOOPSTRUCTURAL_COLUMNS))


def _feature_observations(feature, min_spacing):
    points = thin_points(_feature_points(feature), min_spacing=min_spacing)
    if not points:
        return []

    normal = _orientation_normal(feature)
    value = _scalar_value(feature)
    feature_name = str(feature.id)
    return [
        {
            "X": point[0],
            "Y": point[1],
            "Z": point[2],
            "nx": normal[0],
            "ny": normal[1],
            "nz": normal[2],
            "feature_name": feature_name,
            "val": value,
        }
        for point in points
    ]


def _feature_points(feature):
    geometry = getattr(feature, "geometry", None)
    if isinstance(geometry, dict) and "points" in geometry:
        return geometry["points"]
    points = getattr(feature, "points", None)
    if points is None:
        raise ValueError("Feature geometry does not contain points.")
    return points


def _orientation_normal(feature):
    resolved = resolve_dip_source(feature)
    if resolved["status"] != STATUS_READY:
        raise ValueError(
            f"Feature {getattr(feature, 'id', None)} has no usable dip "
            f"({resolved['dip_src']}/{resolved['status']})."
        )
    attributes = getattr(feature, "attributes", None) or {}
    if resolved["dip_src"] != "FIELD":
        components = _explicit_normal(attributes)
        if components is not None:
            return _unit_normal(components, feature)

    dip = resolved["dip"]
    dip_direction = resolved["dip_direction"]
    if dip is None or dip_direction is None:
        raise ValueError(
            f"Feature {getattr(feature, 'id', None)} has no usable orientation."
        )
    return plane_normal(dip, dip_direction)


def _explicit_normal(attributes):
    if all(key in attributes for key in ("nx", "ny", "nz")):
        return (attributes["nx"], attributes["ny"], attributes["nz"])
    normal = attributes.get("normal")
    if isinstance(normal, (list, tuple)) and len(normal) == 3:
        return tuple(normal)
    return None


def _unit_normal(components, feature):
    values = []
    for component in components:
        if (
            isinstance(component, bool)
            or not isinstance(component, (int, float))
            or not math.isfinite(component)
        ):
            raise ValueError(
                f"Feature {getattr(feature, 'id', None)} has a non-finite normal."
            )
        values.append(float(component))
    magnitude = math.sqrt(sum(value * value for value in values))
    if magnitude == 0.0:
        raise ValueError(
            f"Feature {getattr(feature, 'id', None)} has a zero-length normal."
        )
    return tuple(value / magnitude for value in values)


def _scalar_value(feature):
    attributes = getattr(feature, "attributes", None) or {}
    if "val" in attributes:
        return _finite_float(attributes["val"], "val")
    context = getattr(feature, "geological_context", None) or {}
    order = context.get("stratigraphic_order")
    if _is_finite_number(order):
        return float(order)
    return 0.0


def _finite_float(value, name):
    if not _is_finite_number(value):
        raise ValueError(f"{name} must be a finite number.")
    return float(value)


def _is_finite_number(value):
    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and math.isfinite(value)
    )


def _as_xyz(point):
    if len(point) != 3 or any(not _is_finite_number(value) for value in point):
        raise ValueError("Thinning requires finite XYZ points.")
    return [float(point[0]), float(point[1]), float(point[2])]
