"""Headless LoopStructural model builder for faults and contacts."""

import math

import numpy as np
from LoopStructural import GeologicalModel

from backend.modeling.data_adapter import features_to_observations
from backend.modeling.fault_optimizer import influence_ellipsoid

SUPPORTED_INTERPOLATORS = ("FDI", "PLI")
_DEFAULT_DISPLACEMENT = 1.0
_DEFAULT_MARGIN_FRACTION = 0.1
_DEFAULT_NELEMENTS = 1000


class ImplicitModelEngine:
    """Build a GeologicalModel from project Fault and Contact features.

    The model box is derived from the structural samples that remain after the
    optional ROI filter. Features with missing orientation, empty geometry, or
    a LoopStructural build error are skipped and recorded in ``skipped``.
    """

    def __init__(
        self,
        interpolator="FDI",
        margin_fraction=_DEFAULT_MARGIN_FRACTION,
        nelements=_DEFAULT_NELEMENTS,
        displacement=_DEFAULT_DISPLACEMENT,
    ):
        if interpolator not in SUPPORTED_INTERPOLATORS:
            raise ValueError(
                f"interpolator must be one of {SUPPORTED_INTERPOLATORS}."
            )
        if (
            isinstance(margin_fraction, bool)
            or not isinstance(margin_fraction, (int, float))
            or not math.isfinite(margin_fraction)
            or margin_fraction < 0
        ):
            raise ValueError("margin_fraction must be a non-negative finite number.")
        self.interpolator = interpolator
        self.margin_fraction = float(margin_fraction)
        self.nelements = int(nelements)
        self.displacement = float(displacement)
        self.model = None
        self.skipped = []
        self.added_faults = []
        self.added_contacts = []

    def build(self, faults=None, contacts=None, roi_bbox=None):
        """Create the model and add every usable fault and contact."""
        faults = list(faults or [])
        contacts = list(contacts or [])
        self.skipped = []
        self.added_faults = []
        self.added_contacts = []

        prepared_faults = [
            prepared
            for fault in faults
            if (prepared := self._prepare_feature(fault, roi_bbox, "fault"))
            is not None
        ]
        prepared_contacts = [
            prepared
            for contact in contacts
            if (prepared := self._prepare_feature(contact, roi_bbox, "contact"))
            is not None
        ]
        prepared = prepared_faults + prepared_contacts
        if not prepared:
            raise ValueError("No usable structural data inside the model region.")

        points = [
            (row["X"], row["Y"], row["Z"])
            for item in prepared
            for row in item["observations"]
        ]
        origin, maximum = model_bounds(points, margin_fraction=self.margin_fraction)
        self.model = GeologicalModel(np.asarray(origin, dtype=float), np.asarray(maximum, dtype=float))
        self.model.data = _concat_observations(prepared)

        for item in prepared_faults:
            self._add_fault(item)
        for item in prepared_contacts:
            self._add_contact(item)
        return self.model

    def _prepare_feature(self, feature, roi_bbox, kind):
        feature_id = getattr(feature, "id", None)
        try:
            points = _roi_points(_feature_points(feature), roi_bbox)
            if not points:
                self._skip(feature_id, kind, "outside_roi")
                return None
            view = _FeatureView(feature, points)
            observations = features_to_observations([view])
        except ValueError as error:
            self._skip(feature_id, kind, str(error))
            return None
        if not observations:
            self._skip(feature_id, kind, "no_observations")
            return None
        return {
            "feature": feature,
            "kind": kind,
            "observations": observations,
            "points": points,
        }

    def _add_fault(self, item):
        feature = item["feature"]
        try:
            ellipsoid = influence_ellipsoid(_FeatureView(feature, item["points"]))
            displacement = _displacement(feature, self.displacement)
            normal = (
                item["observations"][0]["nx"],
                item["observations"][0]["ny"],
                item["observations"][0]["nz"],
            )
            fault = self.model.create_and_add_fault(
                str(feature.id),
                displacement,
                interpolatortype=self.interpolator,
                nelements=self.nelements,
                major_axis=ellipsoid["major_axis"] or None,
                intermediate_axis=ellipsoid["intermediate_axis"] or None,
                minor_axis=ellipsoid["minor_axis"] or None,
                fault_center=_centroid(item["points"]),
                fault_normal_vector=normal,
                fault_dip=_dip(feature),
            )
        except Exception as error:
            self._skip(feature.id, "fault", f"build_failed: {error}")
            return
        if fault is None:
            self._skip(feature.id, "fault", "build_failed: no fault returned")
            return
        self.added_faults.append(str(feature.id))

    def _add_contact(self, item):
        feature = item["feature"]
        try:
            foliation = self.model.create_and_add_foliation(
                str(feature.id),
                interpolatortype=self.interpolator,
                nelements=self.nelements,
            )
        except Exception as error:
            self._skip(feature.id, "contact", f"build_failed: {error}")
            return
        if foliation is None:
            self._skip(feature.id, "contact", "build_failed: no foliation returned")
            return
        self.added_contacts.append(str(feature.id))

    def _skip(self, feature_id, kind, reason):
        self.skipped.append(
            {"feature_id": feature_id, "kind": kind, "reason": reason}
        )


def model_bounds(points, margin_fraction=_DEFAULT_MARGIN_FRACTION):
    """Return padded ``(origin, maximum)`` covering every XYZ sample."""
    array = np.asarray(points, dtype=float)
    if array.ndim != 2 or array.shape[1] != 3 or array.shape[0] == 0:
        raise ValueError("Model bounds require at least one XYZ point.")
    if not np.isfinite(array).all():
        raise ValueError("Model bounds require finite XYZ points.")
    origin = array.min(axis=0)
    maximum = array.max(axis=0)
    span = np.maximum(maximum - origin, 1.0)
    pad = span * float(margin_fraction)
    return origin - pad, maximum + pad


def point_in_roi(point, roi_bbox):
    """Return True when ``point`` lies inside the closed ROI box."""
    xmin, ymin, zmin, xmax, ymax, zmax = roi_bbox
    x, y, z = point
    return xmin <= x <= xmax and ymin <= y <= ymax and zmin <= z <= zmax


class _FeatureView:
    def __init__(self, feature, points):
        self.id = feature.id
        self.attributes = feature.attributes
        self.geological_context = getattr(feature, "geological_context", None)
        self.points = points
        self.geometry = {"points": points}


def _feature_points(feature):
    geometry = getattr(feature, "geometry", None)
    if isinstance(geometry, dict) and geometry.get("points"):
        return geometry["points"]
    points = getattr(feature, "points", None)
    if not points:
        raise ValueError("Feature geometry does not contain points.")
    return points


def _roi_points(points, roi_bbox):
    if roi_bbox is None:
        return list(points)
    return [point for point in points if point_in_roi(point, roi_bbox)]


def _concat_observations(prepared):
    import pandas as pd

    rows = [row for item in prepared for row in item["observations"]]
    return pd.DataFrame(rows)


def _centroid(points):
    count = float(len(points))
    return (
        sum(point[0] for point in points) / count,
        sum(point[1] for point in points) / count,
        sum(point[2] for point in points) / count,
    )


def _displacement(feature, default):
    value = (feature.attributes or {}).get("displacement", default)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return default
    return float(value)


def _dip(feature):
    dip = (feature.attributes or {}).get("dip", 90.0)
    if isinstance(dip, bool) or not isinstance(dip, (int, float)) or not math.isfinite(dip):
        return 90.0
    return float(dip)
