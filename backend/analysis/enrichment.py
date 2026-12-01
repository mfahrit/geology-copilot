import math

from backend.analysis.spatial_metrics import acute_plane_angle_deg
from backend.analysis.structure_analysis import StructureAnalysis
from backend.analysis.fault_orientation import analyze_fault_orientation


def _validate_field_angle(value, field_name, minimum, maximum):
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or not minimum <= value <= maximum
    ):
        raise ValueError(f"{field_name} must be between {minimum} and {maximum}.")


def _compare_field_orientation(feature):
    attributes = feature.attributes
    if attributes.get("is_single_trace"):
        return {}

    has_datamine_strike = "datamine_strike" in attributes
    has_datamine_dip = "datamine_dip" in attributes
    if not has_datamine_strike and not has_datamine_dip:
        return {}
    if not has_datamine_strike or not has_datamine_dip:
        raise ValueError("Both datamine_strike and datamine_dip are required.")

    datamine_strike = attributes["datamine_strike"]
    datamine_dip = attributes["datamine_dip"]
    _validate_field_angle(datamine_strike, "datamine_strike", 0, 360)
    if datamine_strike == 360:
        raise ValueError("datamine_strike must be less than 360.")
    _validate_field_angle(datamine_dip, "datamine_dip", 0, 90)
    datamine_direction = (datamine_strike + 90) % 360
    attributes["datamine_dip_direction"] = datamine_direction

    if attributes.get("orientation_status") != "computed_unvalidated":
        return {
            "field_comparison_status": "pca_orientation_unavailable",
            "datamine_dip_error_deg": None,
            "datamine_dip_direction_error_deg": None,
            "angular_error_deg": None,
        }

    pca_dip = attributes["dip"]
    pca_direction = attributes["dip_direction"]
    _validate_field_angle(pca_dip, "dip", 0, 90)
    _validate_field_angle(pca_direction, "dip_direction", 0, 360)
    if pca_direction == 360:
        raise ValueError("dip_direction must be less than 360.")

    angular_error = acute_plane_angle_deg(
        pca_dip,
        pca_direction,
        datamine_dip,
        datamine_direction,
    )
    direction_error = abs(pca_direction - datamine_direction) % 360
    direction_error = min(direction_error, 360 - direction_error)

    return {
        "field_comparison_status": "compared",
        "datamine_dip_error_deg": round(abs(pca_dip - datamine_dip), 6),
        "datamine_dip_direction_error_deg": round(direction_error, 6),
        "angular_error_deg": round(angular_error, 6),
    }


def enrich_feature(feature):

    results = StructureAnalysis.analyze(feature)

    feature.attributes.update(results)
    if feature.type in ("Fault", "Contact"):
        feature.attributes.update(analyze_fault_orientation(feature.points))
        if feature.type == "Fault":
            feature.attributes.update(_compare_field_orientation(feature))

    return feature