import gzip
import json
import math
import mimetypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from backend import config
from backend.agents.chief_geologist import build_chief_geologist_report
from backend.database.database import (
    get_project_data,
    replace_project_data,
    save_contact_context,
    save_review,
)
from backend.modeling.level_sets import (
    cross_level_reps_guidance,
    list_saved_level_sets,
    load_representative_features,
    save_representatives_for_window,
)
from backend.dxf.dxf_import import (
    MAX_DXF_BYTES,
    apply_saved_dxf_sources,
    import_project_dxf,
    parse_multipart_files,
)
from backend.analysis.enrichment import enrich_feature
from backend.loaders.geology_loader import load_geology
from backend.modeling.implicit_engine import ImplicitModelEngine, point_in_roi
from backend.modeling.level_card import build_level_card
from backend.modeling.approved_relations import approved_truncation_pairs
from backend.modeling.data_adapter import (
    HOLDOUT_THRESHOLD_M,
    parse_holdout_z,
    partition_features_by_holdout,
)
from backend.modeling.filtered_dxf_export import (
    build_filtered_dxf,
    pack_filtered_dxf_zip,
)
from backend.modeling.model_faults_export import (
    build_model_faults_export,
    pack_model_faults_zip,
)
from backend.modeling.mesh_serializer import (
    evaluate_holdout_qa,
    serialize_model,
    summarize_fault_contact_intersections,
)
from backend.modeling.level_association import (
    associate_fault_contacts,
    associate_faults,
    limits_from_payload,
)
from backend.modeling.trace_grouping import select_model_traces
from backend.models.contact import Contact
from backend.models.fault import Fault


_STATIC_FILES = {
    "/": config.FRONTEND_DIR / "index.html",
    "/index.html": config.FRONTEND_DIR / "index.html",
    "/css/style.css": config.FRONTEND_DIR / "css" / "style.css",
    "/js/app.js": config.FRONTEND_DIR / "js" / "app.js",
    "/js/vendor/plotly.min.js": (
        config.FRONTEND_DIR / "js" / "vendor" / "plotly.min.js"
    ),
    "/raster/index.html": config.FRONTEND_DIR / "raster" / "index.html",
}

_GZIP_CACHE = {}
_IMPLICIT_MODEL = None


def _sanitize_json(value):
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return None
        return value
    if isinstance(value, dict):
        return {k: _sanitize_json(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize_json(v) for v in value]
    return value


class GeologyThreadingHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


_LIGHT_ATTRIBUTE_KEYS = (
    "is_single_trace",
    "field_code",
    "strike",
    "dip",
    "dip_direction",
    "orientation_status",
    "angular_error_deg",
    "datamine_strike",
    "datamine_dip",
    "datamine_dip_direction",
)


def refresh_project_data():
    """Store DXF strings only. Correlation waits for POST /api/correlate."""
    faults, contacts = load_geology()
    replace_project_data(faults, contacts, [], [])
    return len(faults), len(contacts)


def build_implicit_model_result(project_data, payload=None, *, store=True):
    """Run the headless model for the full site or a requested ROI.

    The serialized meshes and fault-contact intersection summary are cached
    for ``GET /api/model/meshes`` and for the chief geologist report.
    """
    global _IMPLICIT_MODEL
    if payload is None:
        payload = {}
    if not isinstance(payload, dict):
        raise ValueError("JSON request body must be an object.")
    if not isinstance(project_data, dict):
        raise ValueError("Project data must be an object.")

    interpolator = payload.get("interpolator", "FDI")
    engine = ImplicitModelEngine(interpolator=interpolator)
    roi = _roi_bbox(payload.get("roi_bbox"))
    elevation, tolerance = _z_window(payload)
    holdout_window = parse_holdout_z(payload.get("holdout_z"))
    faults, contacts = _model_features(project_data.get("features") or [])
    faults = [feature for feature in faults if _hits_roi(feature, roi)]
    contacts = [feature for feature in contacts if _hits_roi(feature, roi)]
    train_faults, holdout_faults = partition_features_by_holdout(
        faults, holdout_window
    )
    train_contacts, holdout_contacts = partition_features_by_holdout(
        contacts, holdout_window
    )
    faults, contacts, grouping = select_model_traces(train_faults, train_contacts)
    if not faults and not contacts:
        raise ValueError(
            "Seçilen bölgede örtük yüzeye yetecek gruplanmış fay veya kontak yok."
        )
    truncations = approved_truncation_pairs(project_data, database_path=None)
    # Allow payload override only as an explicit list (tests); never optimizer dump.
    payload_truncations = payload.get("approved_truncations")
    if isinstance(payload_truncations, list):
        truncations = payload_truncations
    model = engine.build(
        faults=faults,
        contacts=contacts,
        roi_bbox=roi,
        elevation=elevation,
        tolerance=tolerance,
        approved_truncations=truncations,
    )
    serialized = serialize_model(model)
    intersections = summarize_fault_contact_intersections(serialized["meshes"])
    holdout_qa = None
    if holdout_window is not None:
        holdout_qa = evaluate_holdout_qa(
            serialized["meshes"],
            holdout_faults + holdout_contacts,
            threshold_m=HOLDOUT_THRESHOLD_M,
        )
        holdout_qa = {
            **holdout_qa,
            "holdout_z": [holdout_window[0], holdout_window[1]],
            "holdout_fault_count": len(holdout_faults),
            "holdout_contact_count": len(holdout_contacts),
        }
    added = set(engine.added_faults) | set(engine.added_contacts)
    modeled_traces = [
        _modeled_trace(feature, "fault")
        for feature in faults
        if str(feature.id) in added
    ] + [
        _modeled_trace(feature, "contact")
        for feature in contacts
        if str(feature.id) in added
    ]
    skipped = list(engine.skipped)
    intake_rejected = list(grouping.get("rejected_faults") or []) + list(
        grouping.get("rejected_contacts") or []
    )
    result = {
        "built": True,
        "interpolator": engine.interpolator,
        "roi_bbox": roi,
        "origin": [float(value) for value in model.bounding_box.origin],
        "maximum": [float(value) for value in model.bounding_box.maximum],
        "input_fault_count": grouping["input_faults"],
        "input_contact_count": grouping["input_contacts"],
        "modeled_fault_count": grouping["modeled_faults"],
        "modeled_contact_count": grouping["modeled_contacts"],
        "added_faults": list(engine.added_faults),
        "added_contacts": list(engine.added_contacts),
        "added_fault_count": len(engine.added_faults),
        "added_contact_count": len(engine.added_contacts),
        "skipped": skipped,
        "skipped_count": len(skipped),
        "skipped_by_reason": _count_skip_reasons(skipped),
        "intake": {
            "input_fault_count": grouping["input_faults"],
            "input_contact_count": grouping["input_contacts"],
            "modeled_fault_count": grouping["modeled_faults"],
            "modeled_contact_count": grouping["modeled_contacts"],
            "rejected_fault_count": grouping.get("rejected_fault_count", 0),
            "rejected_contact_count": grouping.get("rejected_contact_count", 0),
            "rejected": intake_rejected,
            "rejected_by_reason": dict(grouping.get("rejected_by_reason") or {}),
        },
        "mesh_count": len(serialized["meshes"]),
        "intersection_count": sum(pair["intersects"] for pair in intersections),
        "intersections": intersections,
        "holdout_qa": holdout_qa,
        "approved_truncation_count": len(engine.applied_truncations),
        "approved_truncations": list(engine.applied_truncations),
    }
    cached = {
        "built": True,
        "meshes": serialized["meshes"],
        "intersections": intersections,
        "modeled_traces": modeled_traces,
        "summary": result,
    }
    if store:
        _IMPLICIT_MODEL = cached
    return result


def _modeled_trace(feature, kind):
    attributes = feature.attributes or {}
    count = attributes.get("grouped_trace_count") or 1
    return {
        "id": str(feature.id),
        "kind": kind,
        "grouped_trace_count": int(count),
        "points": [
            [float(point[0]), float(point[1]), float(point[2])]
            for point in feature.points
        ],
    }


def implicit_model_meshes():
    """Return the cached mesh payload, or None when no model has been built."""
    if _IMPLICIT_MODEL is None:
        return None
    return {
        "built": True,
        "meshes": _IMPLICIT_MODEL["meshes"],
        "intersections": _IMPLICIT_MODEL["intersections"],
        "modeled_traces": _IMPLICIT_MODEL.get("modeled_traces") or [],
    }


def project_data_for_report():
    """Project data plus the cached implicit intersection summary."""
    data = get_project_data()
    if _IMPLICIT_MODEL is None:
        return data
    enriched = dict(data)
    enriched["implicit_model"] = {
        "built": True,
        "intersections": _IMPLICIT_MODEL["intersections"],
    }
    return enriched


def _hits_roi(feature, roi):
    if roi is None:
        return True
    return any(point_in_roi(point, roi) for point in feature.points)


def _roi_bbox(value):
    if value is None:
        return None
    if not isinstance(value, (list, tuple)) or len(value) != 6:
        raise ValueError("roi_bbox must contain six numbers.")
    roi = []
    for component in value:
        if isinstance(component, bool) or not isinstance(component, (int, float)):
            raise ValueError("roi_bbox must contain six numbers.")
        if not math.isfinite(component):
            raise ValueError("roi_bbox must contain finite numbers.")
        roi.append(float(component))
    if roi[0] > roi[3] or roi[1] > roi[4] or roi[2] > roi[5]:
        raise ValueError("roi_bbox minimums must not exceed maximums.")
    return tuple(roi)


def _model_features(features):
    if not isinstance(features, list):
        raise ValueError("Project features must be a list.")
    faults = []
    contacts = []
    for feature in features:
        if not isinstance(feature, dict):
            raise ValueError("Each project feature must be an object.")
        kind = feature.get("type")
        geometry = feature.get("geometry") or {"points": []}
        common = {
            "layer": feature.get("layer") or "",
            "source_file": feature.get("source_file") or "project",
            "geometry": geometry,
            "attributes": feature.get("attributes") or {},
            "relations": feature.get("relations") or [],
            "spatial_reference": feature.get("spatial_reference"),
        }
        if kind == "Fault":
            faults.append(Fault(fault_id=feature.get("id"), **common))
        elif kind == "Contact":
            contacts.append(
                Contact(
                    contact_id=feature.get("id"),
                    geological_context=feature.get("geological_context"),
                    **common,
                )
            )
    return faults, contacts


def _count_skip_reasons(items):
    counts = {}
    for item in items or []:
        reason = (item or {}).get("reason") or "unknown"
        counts[reason] = counts.get(reason, 0) + 1
    return counts


def _cross_level_rep_candidates(sets, faults, contacts, profile):
    """PRO only between Z-adjacent level sets (never all selected sets at once)."""
    ordered = sorted(
        [item for item in (sets or []) if item.get("set_id")],
        key=lambda item: float(item.get("z_center") or 0.0),
    )
    if len(ordered) < 2:
        return [], [], []

    faults_by_set = {}
    for feature in faults or []:
        set_id = (feature.attributes or {}).get("level_set_id")
        if set_id:
            faults_by_set.setdefault(str(set_id), []).append(feature)
    contacts_by_set = {}
    for feature in contacts or []:
        set_id = (feature.attributes or {}).get("level_set_id")
        if set_id:
            contacts_by_set.setdefault(str(set_id), []).append(feature)

    fault_candidates = []
    contact_candidates = []
    contact_continuations = []
    seen_fault = set()
    seen_contact = set()
    seen_contact_cont = set()

    def _append_unique(target, seen, items, key_fn):
        for item in items:
            key = key_fn(item)
            if key in seen:
                continue
            seen.add(key)
            target.append(item)

    for lower, upper in zip(ordered, ordered[1:]):
        left_id = str(lower["set_id"])
        right_id = str(upper["set_id"])
        fault_pool = faults_by_set.get(left_id, []) + faults_by_set.get(right_id, [])
        contact_pool = contacts_by_set.get(left_id, []) + contacts_by_set.get(
            right_id, []
        )
        _append_unique(
            fault_candidates,
            seen_fault,
            associate_faults(
                fault_pool,
                scale_profile=profile,
                same_level_only=False,
                different_level_sets_only=True,
            ),
            lambda item: (
                item.get("candidate_id")
                or f"{item.get('fault_a')}::{item.get('fault_b')}"
            ),
        )
        _append_unique(
            contact_candidates,
            seen_contact,
            associate_fault_contacts(
                fault_pool,
                contact_pool,
                scale_profile=profile,
                same_level_only=False,
                different_level_sets_only=True,
            ),
            lambda item: (
                item.get("candidate_id")
                or f"{item.get('fault_id')}::{item.get('contact_id')}"
            ),
        )
        _append_unique(
            contact_continuations,
            seen_contact_cont,
            associate_faults(
                contact_pool,
                scale_profile=profile,
                same_level_only=False,
                different_level_sets_only=True,
            ),
            lambda item: (
                item.get("candidate_id")
                or f"{item.get('fault_a')}::{item.get('fault_b')}"
            ),
        )
    return fault_candidates, contact_candidates, contact_continuations


def _finite_number(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a number.")
    if not math.isfinite(value):
        raise ValueError(f"{name} must be finite.")
    return float(value)


def _z_window(payload):
    """Return (z, tolerance) or (None, None) when the caller did not set a level."""
    if not isinstance(payload, dict):
        raise ValueError("JSON request body must be an object.")
    if payload.get("z") is None:
        return None, None
    elevation = _finite_number(payload.get("z"), "z")
    tolerance = _finite_number(payload.get("tolerance_m", 6), "tolerance_m")
    if tolerance < 0:
        raise ValueError("tolerance_m must be zero or positive.")
    return elevation, tolerance


def _feature_points(feature):
    if isinstance(feature, dict):
        geometry = feature.get("geometry") or {}
        return geometry.get("points") or []
    return feature.points


def _z_bounds(feature):
    elevations = [point[2] for point in _feature_points(feature)]
    if not elevations:
        return None
    return min(elevations), max(elevations)


def _in_z_window(feature, elevation, tolerance):
    if elevation is None:
        return True
    bounds = _z_bounds(feature)
    if bounds is None:
        return False
    lowest, highest = bounds
    return highest >= elevation - tolerance and lowest <= elevation + tolerance


def _has_orientation(feature):
    attributes = feature.attributes or {}
    if "datamine_strike" in attributes and "datamine_dip" in attributes:
        return True
    return (
        attributes.get("orientation_status") == "computed_unvalidated"
        and "strike" in attributes
        and "dip" in attributes
        and "dip_direction" in attributes
    )


def scene_summary(project_data):
    """Light scene payload: identity, layer, elevation span, and the polyline."""
    if not isinstance(project_data, dict):
        raise ValueError("Project data must be an object.")
    features = []
    for feature in project_data.get("features") or []:
        points = _feature_points(feature)
        bounds = _z_bounds(feature)
        attributes = feature.get("attributes") or {}
        features.append(
            {
                "id": feature.get("id"),
                "type": feature.get("type"),
                "layer": feature.get("layer"),
                "source_file": feature.get("source_file"),
                "z_min": None if bounds is None else bounds[0],
                "z_max": None if bounds is None else bounds[1],
                "geometry": {"points": points},
                "attributes": {
                    key: attributes.get(key) for key in _LIGHT_ATTRIBUTE_KEYS
                },
            }
        )
    fault_candidates = project_data.get("fault_candidates") or []
    contact_candidates = project_data.get("fault_contact_candidates") or []
    return {
        "features": features,
        "fault_candidates": fault_candidates,
        "fault_contact_candidates": contact_candidates,
        "correlation_ready": bool(fault_candidates or contact_candidates),
        "latest_run": project_data.get("latest_run"),
    }


def correlate_project(payload, database_path=None):
    """Run correlation for the requested level and scale profile only."""
    if not isinstance(payload, dict):
        raise ValueError("JSON request body must be an object.")
    mode = payload.get("mode") or "same_level_only"
    if mode not in ("same_level_only", "cross_level_reps", "full"):
        raise ValueError(
            "mode must be 'same_level_only', 'cross_level_reps', or 'full'."
        )
    profile = limits_from_payload(payload)
    same_level_only = mode == "same_level_only"

    if mode == "cross_level_reps":
        set_ids = payload.get("level_set_ids")
        saved_sets = list_saved_level_sets(database_path)
        warnings = cross_level_reps_guidance(
            saved_sets=saved_sets,
            level_set_ids=set_ids,
        )
        if warnings:
            return {
                "correlated": False,
                "mode": mode,
                "scale_profile": profile if isinstance(profile, str) else "custom",
                "level_set_ids": list(set_ids) if isinstance(set_ids, list) else [],
                "sets": [],
                "z": None,
                "tolerance_m": None,
                "fault_count": 0,
                "contact_count": 0,
                "faults_with_orientation": 0,
                "contacts_with_orientation": 0,
                "fault_candidate_count": 0,
                "fault_contact_candidate_count": 0,
                "fault_auto_merged_count": 0,
                "contact_auto_merged_count": 0,
                "contact_continuations": [],
                "fault_candidates": [],
                "warning": warnings[0],
                "warnings": warnings,
            }
        loaded = load_representative_features(set_ids, database_path=database_path)
        selected_faults = loaded["faults"]
        selected_contacts = loaded["contacts"]
        fault_candidates, contact_candidates, contact_continuations = (
            _cross_level_rep_candidates(
                loaded["sets"],
                selected_faults,
                selected_contacts,
                profile,
            )
        )
        # Keep raw DXF features; attach current representatives so candidate
        # foreign keys resolve (member ids are not in the original DXF set).
        project_data = get_project_data(database_path)
        faults, contacts = _model_features(project_data.get("features") or [])
        faults = [
            feature
            for feature in faults
            if not (feature.attributes or {}).get("representative")
        ]
        contacts = [
            feature
            for feature in contacts
            if not (feature.attributes or {}).get("representative")
        ]
        replace_project_data(
            faults + selected_faults,
            contacts + selected_contacts,
            fault_candidates,
            contact_candidates,
            database_path,
        )
        return {
            "correlated": True,
            "mode": mode,
            "scale_profile": profile if isinstance(profile, str) else "custom",
            "level_set_ids": list(set_ids),
            "sets": loaded["sets"],
            "z": None,
            "tolerance_m": None,
            "fault_count": len(selected_faults),
            "contact_count": len(selected_contacts),
            "faults_with_orientation": sum(
                1 for feature in selected_faults if _has_orientation(feature)
            ),
            "contacts_with_orientation": sum(
                1 for feature in selected_contacts if _has_orientation(feature)
            ),
            "fault_candidate_count": len(fault_candidates),
            "fault_contact_candidate_count": len(contact_candidates),
            "fault_auto_merged_count": sum(
                1
                for candidate in fault_candidates
                if candidate.get("relation_status") == "AUTO_MERGED"
            ),
            "contact_auto_merged_count": sum(
                1
                for candidate in contact_continuations
                if candidate.get("relation_status") == "AUTO_MERGED"
            ),
            "contact_continuations": contact_continuations,
            "fault_candidates": fault_candidates,
            "warnings": [],
        }

    elevation, tolerance = _z_window(payload)
    project_data = get_project_data(database_path)
    faults, contacts = _model_features(project_data.get("features") or [])
    selected_faults = [
        feature for feature in faults if _in_z_window(feature, elevation, tolerance)
    ]
    selected_contacts = [
        feature
        for feature in contacts
        if _in_z_window(feature, elevation, tolerance)
    ]
    selected_faults = [
        enrich_feature(feature) if not _has_orientation(feature) else feature
        for feature in selected_faults
    ]
    selected_contacts = [
        enrich_feature(feature) if not _has_orientation(feature) else feature
        for feature in selected_contacts
    ]
    fault_candidates = associate_faults(
        selected_faults,
        scale_profile=profile,
        same_level_only=same_level_only,
    )
    contact_candidates = associate_fault_contacts(
        selected_faults,
        selected_contacts,
        scale_profile=profile,
        same_level_only=same_level_only,
    )
    contact_continuations = associate_faults(
        selected_contacts,
        scale_profile=profile,
        same_level_only=same_level_only,
    )
    enriched = {feature.id: feature for feature in selected_faults + selected_contacts}
    faults = [enriched.get(feature.id, feature) for feature in faults]
    contacts = [enriched.get(feature.id, feature) for feature in contacts]
    replace_project_data(
        faults,
        contacts,
        fault_candidates,
        contact_candidates,
        database_path,
    )
    fault_auto_merged = sum(
        1
        for candidate in fault_candidates
        if candidate.get("relation_status") == "AUTO_MERGED"
    )
    contact_auto_merged = sum(
        1
        for candidate in contact_continuations
        if candidate.get("relation_status") == "AUTO_MERGED"
    )
    return {
        "correlated": True,
        "mode": mode,
        "scale_profile": profile if isinstance(profile, str) else "custom",
        "z": elevation,
        "tolerance_m": tolerance,
        "fault_count": len(selected_faults),
        "contact_count": len(selected_contacts),
        "faults_with_orientation": sum(
            1 for feature in selected_faults if _has_orientation(feature)
        ),
        "contacts_with_orientation": sum(
            1 for feature in selected_contacts if _has_orientation(feature)
        ),
        "fault_candidate_count": len(fault_candidates),
        "fault_contact_candidate_count": len(contact_candidates),
        "fault_auto_merged_count": fault_auto_merged,
        "contact_auto_merged_count": contact_auto_merged,
        "contact_continuations": contact_continuations,
    }


def save_level_set_from_payload(payload, database_path=None):
    """Build and store gallery representatives for the current Z window."""
    if not isinstance(payload, dict):
        raise ValueError("JSON request body must be an object.")
    kind = payload.get("kind") or "fault"
    if kind not in ("fault", "contact"):
        raise ValueError("kind must be 'fault' or 'contact'.")
    profile = limits_from_payload(payload)
    elevation, tolerance = _z_window(payload)
    if elevation is None:
        raise ValueError("z is required to save a level set.")
    if tolerance is None:
        tolerance = 5.0
    project_data = get_project_data(database_path)
    faults, contacts = _model_features(project_data.get("features") or [])
    features = faults if kind == "fault" else contacts
    return save_representatives_for_window(
        features,
        kind=kind,
        z_center=elevation,
        tolerance_m=tolerance,
        scale_profile=profile,
        note=str(payload.get("note") or ""),
        database_path=database_path,
    )


def export_filtered_dxf(payload, database_path=None):
    """Write string/wireframe DXF: level window or multilevel-linked QA set."""
    if not isinstance(payload, dict):
        raise ValueError("JSON request body must be an object.")
    export_mode = payload.get("export_mode") or "level_window"
    cached = implicit_model_meshes()
    meshes = None if cached is None else cached.get("meshes")
    modeled_traces = None if cached is None else cached.get("modeled_traces")
    project_data = get_project_data(database_path)

    if export_mode == "multilevel_linked":
        from backend.modeling.filtered_dxf_export import build_multilevel_linked_dxf

        min_faults = payload.get("min_source_faults", 3)
        export = build_multilevel_linked_dxf(
            project_data.get("features") or [],
            project_data.get("fault_candidates") or [],
            min_source_faults=min_faults,
            meshes=meshes,
        )
    elif export_mode == "level_window":
        elevation, tolerance = _z_window(payload)
        if elevation is None:
            raise ValueError("Filtreli DXF için hedef kot gerekir.")
        profile = limits_from_payload(payload)
        export = build_filtered_dxf(
            project_data.get("features") or [],
            elevation=elevation,
            tolerance=tolerance,
            scale_profile=profile,
            meshes=meshes,
            modeled_traces=modeled_traces,
        )
    else:
        raise ValueError(
            "export_mode must be 'multilevel_linked' or 'level_window'."
        )

    counts = export["counts"]
    return (
        pack_filtered_dxf_zip(export),
        counts["feature_count"],
        counts["joined_count"],
        counts["surface_count"],
        counts["strike_dip_count"],
        counts["surface_edge_count"],
    )


def export_model_faults(payload, database_path=None):
    """Build Datamine Model Faults CSV package from stored fault traces."""
    if not isinstance(payload, dict):
        raise ValueError("JSON request body must be an object.")
    profile = limits_from_payload(payload)
    elevation, tolerance = _z_window(payload)
    group_cross_level = payload.get("group_cross_level", True)
    if not isinstance(group_cross_level, bool):
        raise ValueError("group_cross_level must be a boolean.")

    project_data = get_project_data(database_path)
    export = build_model_faults_export(
        project_data.get("features") or [],
        scale_profile=profile,
        elevation=elevation,
        tolerance=tolerance,
        group_cross_level=group_cross_level,
    )
    return pack_model_faults_zip(export), export["counts"]


class GeologyRequestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _write_chunked(self, data):
        view = memoryview(data)
        chunk_size = 65536
        for offset in range(0, len(view), chunk_size):
            self.wfile.write(view[offset : offset + chunk_size])
        self.wfile.flush()

    def _send_bytes(self, data, content_type, status=200, use_gzip=False):
        if use_gzip and "gzip" in self.headers.get("Accept-Encoding", ""):
            data = gzip.compress(data, compresslevel=6)
            self.send_response(status)
            self.send_header("Content-Encoding", "gzip")
        else:
            self.send_response(status)

        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self._write_chunked(data)

    def _send_json(self, payload, status=200):
        clean_payload = _sanitize_json(payload)
        body = json.dumps(
            clean_payload,
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")
        self._send_bytes(
            body,
            "application/json; charset=utf-8",
            status=status,
            use_gzip=True,
        )

    def _read_json(self):
        content_length = self.headers.get("Content-Length")
        if content_length is None:
            raise ValueError("Content-Length is required.")
        try:
            size = int(content_length)
        except ValueError as error:
            raise ValueError("Content-Length must be an integer.") from error
        if size < 1 or size > 65536:
            raise ValueError("Request body must be between 1 and 65536 bytes.")

        payload = json.loads(self.rfile.read(size).decode("utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("JSON request body must be an object.")
        return payload

    def do_GET(self):
        route = urlsplit(self.path).path
        if route == "/favicon.ico":
            self.send_response(204)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if route == "/api/data":
            self._send_json(scene_summary(get_project_data()))
            return
        if route == "/api/report":
            self._send_json(build_chief_geologist_report(project_data_for_report()))
            return
        if route == "/api/level-card":
            self._send_json(build_level_card(get_project_data()))
            return
        if route == "/api/model/meshes":
            meshes = implicit_model_meshes()
            if meshes is None:
                self._send_json(
                    {"error": "Implicit model has not been built."},
                    status=404,
                )
                return
            self._send_json(meshes)
            return
        if route == "/api/level-sets":
            self._send_json({"level_sets": list_saved_level_sets()})
            return

        static_path = _STATIC_FILES.get(route)
        if static_path is None or not static_path.is_file():
            self.send_error(404)
            return

        guessed_type, _ = mimetypes.guess_type(str(static_path))
        content_type = guessed_type or "application/octet-stream"
        if content_type.startswith("text/") or content_type in (
            "application/javascript",
            "text/javascript",
        ):
            content_type = f"{content_type}; charset=utf-8"

        cache_key = (
            str(static_path),
            static_path.stat().st_mtime_ns,
            static_path.stat().st_size,
        )
        if cache_key not in _GZIP_CACHE:
            raw = static_path.read_bytes()
            _GZIP_CACHE[cache_key] = (raw, gzip.compress(raw, compresslevel=6))

        raw_bytes, gz_bytes = _GZIP_CACHE[cache_key]
        if "gzip" in self.headers.get("Accept-Encoding", ""):
            self.send_response(200)
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(gz_bytes)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self._write_chunked(gz_bytes)
        else:
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(raw_bytes)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self._write_chunked(raw_bytes)

    def _read_limited_body(self, limit):
        content_length = self.headers.get("Content-Length")
        if content_length is None:
            raise ValueError("Content-Length is required.")
        try:
            size = int(content_length)
        except ValueError as error:
            raise ValueError("Content-Length must be an integer.") from error
        if size < 1 or size > limit:
            raise ValueError(f"Request body must be between 1 and {limit} bytes.")
        return self.rfile.read(size)

    def do_POST(self):
        route = urlsplit(self.path).path
        try:
            if route == "/api/import/dxf":
                body = self._read_limited_body(MAX_DXF_BYTES)
                files = parse_multipart_files(
                    body,
                    self.headers.get("Content-Type", ""),
                )
                result = import_project_dxf(files)
                global _IMPLICIT_MODEL
                _IMPLICIT_MODEL = None
                result["correlation"] = "deferred"
                result["scene"] = scene_summary(get_project_data())
                self._send_json(result)
                return

            payload = self._read_json()
            if route == "/api/reviews":
                candidate_ids = payload.get("candidate_ids")
                if not isinstance(candidate_ids, list) or not candidate_ids:
                    candidate_ids = [payload.get("candidate_id")]
                saved = 0
                for candidate_id in candidate_ids:
                    save_review(
                        candidate_type=payload.get("candidate_type"),
                        candidate_id=candidate_id,
                        decision=payload.get("decision"),
                        reviewer=payload.get("reviewer", "local"),
                        note=payload.get("note", ""),
                        relation_kind=payload.get("relation_kind"),
                    )
                    saved += 1
                self._send_json({"saved": True, "count": saved})
                return

            if route == "/api/contact-context":
                result = save_contact_context(
                    contact_id=payload.get("contact_id"),
                    context=payload.get("context"),
                )
                self._send_json({"saved": True, "context": result})
                return

            if route == "/api/model/build":
                self._send_json(
                    build_implicit_model_result(get_project_data(), payload)
                )
                return

            if route == "/api/correlate":
                self._send_json(correlate_project(payload))
                return

            if route == "/api/level-set/save":
                self._send_json(save_level_set_from_payload(payload))
                return

            if route == "/api/export/filtered-dxf":
                (
                    zip_bytes,
                    count,
                    joined,
                    surfaces,
                    strike_dip,
                    surface_edges,
                ) = export_filtered_dxf(payload)
                self.send_response(200)
                self.send_header("Content-Type", "application/zip")
                self.send_header(
                    "Content-Disposition",
                    'attachment; filename="filtreli-kot.zip"',
                )
                self.send_header("X-Feature-Count", str(count))
                self.send_header("X-Joined-Count", str(joined))
                self.send_header("X-Surface-Count", str(surfaces))
                self.send_header("X-StrikeDip-Count", str(strike_dip))
                self.send_header("X-Surface-Edge-Count", str(surface_edges))
                self.send_header("Content-Length", str(len(zip_bytes)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self._write_chunked(zip_bytes)
                return

            if route == "/api/export/model-faults":
                zip_bytes, counts = export_model_faults(payload)
                self.send_response(200)
                self.send_header("Content-Type", "application/zip")
                self.send_header(
                    "Content-Disposition",
                    'attachment; filename="model-faults-rm.zip"',
                )
                self.send_header("X-Trace-Count", str(counts["trace_count"]))
                self.send_header("X-FaultId-Count", str(counts["fault_id_count"]))
                self.send_header("X-ReadyDip-Count", str(counts["ready_dip_count"]))
                self.send_header("X-NeedsDip-Count", str(counts["needs_dip_count"]))
                self.send_header(
                    "X-Relation-Count", str(counts["relation_count"])
                )
                self.send_header("Content-Length", str(len(zip_bytes)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self._write_chunked(zip_bytes)
                return

            self.send_error(404)
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError, TypeError) as error:
            self._send_json({"error": str(error)}, status=400)


def serve():
    apply_saved_dxf_sources()
    fault_count, contact_count = refresh_project_data()
    server = GeologyThreadingHTTPServer(
        (config.SERVER_HOST, config.SERVER_PORT),
        GeologyRequestHandler,
    )
    print(
        f"Geology QA: http://{config.SERVER_HOST}:{config.SERVER_PORT} "
        f"({fault_count} faults, {contact_count} contacts)"
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    serve()
