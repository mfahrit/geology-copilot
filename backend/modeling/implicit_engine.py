"""Headless LoopStructural model builder for faults and contacts."""

import math

import numpy as np
from LoopStructural import GeologicalModel

from backend.modeling.data_adapter import features_to_observations
from backend.modeling.fault_optimizer import influence_ellipsoid

SUPPORTED_INTERPOLATORS = ("FDI", "PLI")
_DEFAULT_DISPLACEMENT = 0.0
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
        self.holdout_features = []
        self.holdout_z = None
        self.applied_truncations = []

    def build(
        self,
        faults=None,
        contacts=None,
        roi_bbox=None,
        elevation=None,
        tolerance=None,
        holdout_z=None,
        approved_truncations=None,
    ):
        """Create the model from traces inside the active elevation window.

        There is no fixed fault or contact count. A trace is sent to the
        interpolator only when a field measurement or a fitted plane defines
        its dip. Plan-strike traces stay out of the wireframe.
        Optional ``holdout_z=[z_min, z_max]`` excludes overlapping traces from
        training and stores them on ``self.holdout_features``.
        """
        from backend.modeling.data_adapter import partition_features_by_holdout

        faults = list(faults or [])
        contacts = list(contacts or [])
        faults, held_faults = partition_features_by_holdout(faults, holdout_z)
        contacts, held_contacts = partition_features_by_holdout(contacts, holdout_z)
        self.holdout_features = held_faults + held_contacts
        self.holdout_z = holdout_z
        window = _elevation_window(elevation, tolerance)
        self.skipped = []
        self.added_faults = []
        self.added_contacts = []

        prepared_faults = [
            prepared
            for fault in faults
            if (prepared := self._prepare_feature(fault, roi_bbox, "fault", window))
            is not None
        ]
        prepared_contacts = [
            prepared
            for contact in contacts
            if (prepared := self._prepare_feature(contact, roi_bbox, "contact", window))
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
        self._apply_approved_truncations(approved_truncations)
        return self.model

    def _apply_approved_truncations(self, approved_truncations):
        """Wire only geologist-accepted TRUNCATION pairs into LoopStructural.

        Optimizer lists alone never reach this path. Missing/unknown faults are
        recorded in ``skipped`` rather than inventing relationships.
        """
        self.applied_truncations = []
        if not approved_truncations:
            return
        if self.model is None:
            return
        by_name = {}
        for feature in getattr(self.model, "features", []) or []:
            name = getattr(feature, "name", None)
            if name is not None:
                by_name[str(name)] = feature
        for item in approved_truncations:
            if not isinstance(item, dict):
                continue
            older_id = item.get("older_fault") or item.get("older")
            younger_id = item.get("younger_fault") or item.get("younger")
            if not older_id or not younger_id:
                self._skip(
                    item.get("candidate_id"),
                    "truncation",
                    "missing_older_or_younger",
                )
                continue
            older = by_name.get(str(older_id))
            younger = by_name.get(str(younger_id))
            if older is None or younger is None:
                self._skip(
                    item.get("candidate_id") or f"{older_id}::{younger_id}",
                    "truncation",
                    "fault_not_in_model",
                )
                continue
            if not hasattr(older, "add_abutting_fault"):
                self._skip(
                    item.get("candidate_id") or f"{older_id}::{younger_id}",
                    "truncation",
                    "abutting_api_unavailable",
                )
                continue
            try:
                older.add_abutting_fault(younger)
            except Exception as error:
                self._skip(
                    item.get("candidate_id") or f"{older_id}::{younger_id}",
                    "truncation",
                    f"abutting_failed: {error}",
                )
                continue
            self.applied_truncations.append(
                {
                    "older_fault": str(older_id),
                    "younger_fault": str(younger_id),
                    "candidate_id": item.get("candidate_id"),
                }
            )

    def _prepare_feature(self, feature, roi_bbox, kind, window):
        feature_id = getattr(feature, "id", None)
        try:
            raw_points = _feature_points(feature)
            if not _overlaps_elevation(raw_points, window):
                self._skip(feature_id, kind, "outside_elevation_window")
                return None
            if not _has_defined_plane(feature):
                from backend.modeling.dip_source import resolve_dip_source

                resolved = resolve_dip_source(feature)
                self._skip(
                    feature_id,
                    kind,
                    f"no_usable_dip:{resolved['dip_src']}",
                )
                return None
            points = _roi_points(raw_points, roi_bbox)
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
            view = _FeatureView(feature, item["points"])
            ellipsoid = influence_ellipsoid(view)
            displacement = _displacement(feature, self.displacement)
            dip = _dip(view)
            if dip is None:
                self._skip(feature.id, "fault", "no_defined_plane")
                return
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
                fault_dip=dip,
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
        self.attributes = _surface_attributes(feature)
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


def _elevation_window(elevation, tolerance):
    if elevation is None and tolerance is None:
        return None
    if elevation is None:
        raise ValueError("elevation is required when tolerance is set.")
    if isinstance(elevation, bool) or not isinstance(elevation, (int, float)) or not math.isfinite(elevation):
        raise ValueError("elevation must be a finite number.")
    if tolerance is None:
        tolerance = 0.0
    if isinstance(tolerance, bool) or not isinstance(tolerance, (int, float)) or not math.isfinite(tolerance) or tolerance < 0:
        raise ValueError("tolerance must be zero or a positive finite number.")
    return float(elevation), float(tolerance)


def _overlaps_elevation(points, window):
    if window is None:
        return True
    elevations = [float(point[2]) for point in points]
    if not elevations:
        return False
    center, tolerance = window
    return max(elevations) >= center - tolerance and min(elevations) <= center + tolerance


def _has_defined_plane(feature):
    from backend.modeling.dip_source import has_usable_dip

    return has_usable_dip(feature)


def _surface_attributes(feature):
    attributes = dict(getattr(feature, "attributes", None) or {})
    if _number(attributes.get("dip")) is not None and _number(attributes.get("dip_direction")) is not None:
        return attributes
    dip = _number(attributes.get("datamine_dip"))
    strike = _number(attributes.get("datamine_strike"))
    if dip is None or strike is None:
        return attributes
    attributes["dip"] = dip
    direction = _number(attributes.get("datamine_dip_direction"))
    attributes["dip_direction"] = (strike + 90.0) % 360.0 if direction is None else direction
    return attributes


def _displacement(feature, default):
    value = (feature.attributes or {}).get("displacement", default)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return default
    return float(value)


def _dip(feature):
    attributes = feature.attributes or {}
    dip = _number(attributes.get("dip"))
    if dip is None:
        dip = _number(attributes.get("datamine_dip"))
    return dip


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value)
