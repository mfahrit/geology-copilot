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
from backend.modeling.filtered_dxf_export import (
    build_filtered_dxf,
    pack_filtered_dxf_zip,
)
from backend.modeling.level_association import (
    associate_fault_contacts,
    associate_faults,
    limits_from_payload,
)
from backend.modeling.trace_grouping import select_model_traces
from backend.modeling.mesh_serializer import (
    serialize_model,
    summarize_fault_contact_intersections,
)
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
    faults, contacts = _model_features(project_data.get("features") or [])
    faults = [feature for feature in faults if _hits_roi(feature, roi)]
    contacts = [feature for feature in contacts if _hits_roi(feature, roi)]
    faults, contacts, grouping = select_model_traces(faults, contacts)
    if not faults and not contacts:
        raise ValueError(
            "Seçilen bölgede örtük yüzeye yetecek gruplanmış fay veya kontak yok."
        )
    model = engine.build(
        faults=faults,
        contacts=contacts,
        roi_bbox=roi,
        elevation=elevation,
        tolerance=tolerance,
    )
    serialized = serialize_model(model)
    intersections = summarize_fault_contact_intersections(serialized["meshes"])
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
        "skipped": list(engine.skipped),
        "mesh_count": len(serialized["meshes"]),
        "intersection_count": sum(pair["intersects"] for pair in intersections),
        "intersections": intersections,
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
    profile = limits_from_payload(payload)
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
    fault_candidates = associate_faults(selected_faults, scale_profile=profile)
    contact_candidates = associate_fault_contacts(
        selected_faults,
        selected_contacts,
        scale_profile=profile,
    )
    contact_continuations = associate_faults(selected_contacts, scale_profile=profile)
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


def export_filtered_dxf(payload, database_path=None):
    """Write string and wireframe DXF files for the elevation window."""
    elevation, tolerance = _z_window(payload)
    if elevation is None:
        raise ValueError("Filtreli DXF için hedef kot gerekir.")
    profile = limits_from_payload(payload)
    cached = implicit_model_meshes()
    meshes = None if cached is None else cached.get("meshes")
    modeled_traces = None if cached is None else cached.get("modeled_traces")
    export = build_filtered_dxf(
        get_project_data(database_path).get("features") or [],
        elevation=elevation,
        tolerance=tolerance,
        scale_profile=profile,
        meshes=meshes,
        modeled_traces=modeled_traces,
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
