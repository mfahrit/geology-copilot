"""Shared dip-source vocabulary for export, motor, and UI.

Codes match ``docs/SAHA_README.md``:

* ``FIELD`` — Datamine / FAY_ETIKET field measurement
* ``PCA`` — plane from merged or sufficient 3D points
* ``PLAN_STRIKE`` — strike only; no usable dip
* ``NONE`` — no usable orientation

Status: ``READY`` (dip usable) or ``NEEDS_DIP`` (do not invent a steep plane).
"""

from __future__ import annotations

FIELD = "FIELD"
PCA = "PCA"
PLAN_STRIKE = "PLAN_STRIKE"
NONE = "NONE"

STATUS_READY = "READY"
STATUS_NEEDS_DIP = "NEEDS_DIP"

DIP_SOURCE_CODES = (FIELD, PCA, PLAN_STRIKE, NONE)


def resolve_dip_source(feature):
    """Return dip fields and vocabulary codes for one feature.

    Does not invent dip for plan-strike or unlabeled two-point fragments.
    """
    attributes = getattr(feature, "attributes", None) or {}
    if attributes.get("field_measurement_conflict"):
        return _result(NONE, STATUS_NEEDS_DIP)

    if attributes.get("is_single_trace") and "datamine_strike" not in attributes:
        return _result(NONE, STATUS_NEEDS_DIP)

    if "datamine_strike" in attributes and "datamine_dip" in attributes:
        strike = _finite(attributes.get("datamine_strike"))
        dip = _finite(attributes.get("datamine_dip"))
        direction = _finite(
            attributes.get(
                "datamine_dip_direction",
                None if strike is None else (strike + 90.0) % 360.0,
            )
        )
        if strike is None or dip is None or direction is None:
            return _result(NONE, STATUS_NEEDS_DIP)
        return _result(
            FIELD,
            STATUS_READY,
            strike=strike,
            dip=dip,
            dip_direction=direction,
        )

    if attributes.get("orientation_status") == "plan_strike_only":
        strike = _finite(attributes.get("strike"))
        return _result(
            PLAN_STRIKE,
            STATUS_NEEDS_DIP,
            strike=strike,
            dip=None,
            dip_direction=None,
        )

    if attributes.get("orientation_status") == "computed_unvalidated":
        strike = _finite(attributes.get("strike"))
        dip = _finite(attributes.get("dip"))
        direction = _finite(attributes.get("dip_direction"))
        if dip is None or direction is None:
            return _result(
                PLAN_STRIKE if strike is not None else NONE,
                STATUS_NEEDS_DIP,
                strike=strike,
            )
        return _result(
            PCA,
            STATUS_READY,
            strike=strike,
            dip=dip,
            dip_direction=direction,
        )

    dip = _finite(attributes.get("dip"))
    direction = _finite(attributes.get("dip_direction"))
    strike = _finite(attributes.get("strike"))
    if dip is not None and direction is not None:
        return _result(
            PCA,
            STATUS_READY,
            strike=strike,
            dip=dip,
            dip_direction=direction,
        )
    if strike is not None:
        return _result(PLAN_STRIKE, STATUS_NEEDS_DIP, strike=strike)
    return _result(NONE, STATUS_NEEDS_DIP)


def apply_dip_source_attributes(feature):
    """Stamp ``dip_src`` / ``dip_status`` on the feature attributes in place."""
    resolved = resolve_dip_source(feature)
    attributes = getattr(feature, "attributes", None)
    if attributes is None:
        feature.attributes = {}
        attributes = feature.attributes
    attributes["dip_src"] = resolved["dip_src"]
    attributes["dip_status"] = resolved["status"]
    return resolved


def has_usable_dip(feature):
    """True when the feature may feed a plane normal into the implicit model."""
    return resolve_dip_source(feature)["status"] == STATUS_READY


def _result(dip_src, status, *, strike=None, dip=None, dip_direction=None):
    return {
        "dip_src": dip_src,
        "status": status,
        "strike": strike,
        "dip": dip,
        "dip_direction": dip_direction,
    }


def _finite(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if value != value:  # NaN
        return None
    return float(value)
