import gzip
import json
import math
import mimetypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from itertools import combinations
from collections import defaultdict

from backend import config
from backend.agents.chief_geologist import build_chief_geologist_report
from backend.analysis.fault_correlation import (
    compare_faults,
    generate_fault_candidates,
    priority_rank,
)
from backend.analysis.geological_relations import (
    generate_fault_contact_candidates,
    geometric_relation_rank,
)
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
from backend.loaders.geology_loader import load_geology
from backend.modeling.implicit_engine import ImplicitModelEngine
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


_FULL_PAIR_LIMIT = 250
_NEIGHBOR_CELL_M = 30.0


def refresh_project_data():
    faults, contacts = load_geology()
    if len(faults) <= _FULL_PAIR_LIMIT and len(contacts) <= _FULL_PAIR_LIMIT:
        fault_candidates = generate_fault_candidates(faults)
        fault_contact_candidates = generate_fault_contact_candidates(
            faults,
            contacts,
        )
    else:
        fault_candidates = _nearby_fault_candidates(faults)
        fault_contact_candidates = _nearby_fault_contact_candidates(
            faults,
            contacts,
        )
    replace_project_data(
        faults,
        contacts,
        fault_candidates,
        fault_contact_candidates,
    )
    return len(faults), len(contacts)


def _cell_keys(feature):
    points = feature.points
    xs = [point[0] for point in points]
    ys = [point[1] for point in points]
    zs = [point[2] for point in points]
    x0 = math.floor((min(xs) - _NEIGHBOR_CELL_M) / _NEIGHBOR_CELL_M)
    x1 = math.floor((max(xs) + _NEIGHBOR_CELL_M) / _NEIGHBOR_CELL_M)
    y0 = math.floor((min(ys) - _NEIGHBOR_CELL_M) / _NEIGHBOR_CELL_M)
    y1 = math.floor((max(ys) + _NEIGHBOR_CELL_M) / _NEIGHBOR_CELL_M)
    z0 = math.floor((min(zs) - _NEIGHBOR_CELL_M) / _NEIGHBOR_CELL_M)
    z1 = math.floor((max(zs) + _NEIGHBOR_CELL_M) / _NEIGHBOR_CELL_M)
    return [
        (ix, iy, iz)
        for ix in range(x0, x1 + 1)
        for iy in range(y0, y1 + 1)
        for iz in range(z0, z1 + 1)
    ]


def _index_features(features):
    cells = defaultdict(list)
    for index, feature in enumerate(features):
        for key in _cell_keys(feature):
            cells[key].append(index)
    return cells


def _nearby_fault_candidates(faults):
    plane_faults = [
        fault for fault in faults if not fault.attributes.get("is_single_trace")
    ]
    if len({fault.id for fault in plane_faults}) != len(plane_faults):
        raise ValueError("Fault IDs must be unique for candidate generation.")
    cells = _index_features(plane_faults)
    seen = set()
    candidates = []
    for indexes in cells.values():
        for first, second in combinations(indexes, 2):
            key = (first, second) if first < second else (second, first)
            if key in seen:
                continue
            seen.add(key)
            candidates.append(compare_faults(plane_faults[key[0]], plane_faults[key[1]]))
    return sorted(
        candidates,
        key=lambda candidate: (
            priority_rank(candidate["priority_tier"]),
            candidate["fault_a"],
            candidate["fault_b"],
        ),
    )


def _nearby_fault_contact_candidates(faults, contacts):
    fault_cells = _index_features(faults)
    candidates = []
    seen = set()
    for contact_index, contact in enumerate(contacts):
        neighbor_indexes = set()
        for key in _cell_keys(contact):
            neighbor_indexes.update(fault_cells.get(key, ()))
        if not neighbor_indexes:
            continue
        nearby_faults = [faults[index] for index in sorted(neighbor_indexes)]
        for candidate in generate_fault_contact_candidates(nearby_faults, [contact]):
            pair = (candidate["fault_id"], candidate["contact_id"])
            if pair in seen:
                continue
            seen.add(pair)
            candidates.append(candidate)
    return sorted(
        candidates,
        key=lambda candidate: (
            priority_rank(candidate["priority_tier"]),
            geometric_relation_rank(candidate["geometric_relation"]),
            candidate["fault_id"],
            candidate["contact_id"],
        ),
    )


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
    faults, contacts = _model_features(project_data.get("features") or [])
    model = engine.build(
        faults=faults,
        contacts=contacts,
        roi_bbox=_roi_bbox(payload.get("roi_bbox")),
    )
    serialized = serialize_model(model)
    intersections = summarize_fault_contact_intersections(serialized["meshes"])
    result = {
        "built": True,
        "interpolator": engine.interpolator,
        "roi_bbox": _roi_bbox(payload.get("roi_bbox")),
        "origin": [float(value) for value in model.bounding_box.origin],
        "maximum": [float(value) for value in model.bounding_box.maximum],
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
        "summary": result,
    }
    if store:
        _IMPLICIT_MODEL = cached
    return result


def implicit_model_meshes():
    """Return the cached mesh payload, or None when no model has been built."""
    if _IMPLICIT_MODEL is None:
        return None
    return {
        "built": True,
        "meshes": _IMPLICIT_MODEL["meshes"],
        "intersections": _IMPLICIT_MODEL["intersections"],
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
            self._send_json(get_project_data())
            return
        if route == "/api/report":
            self._send_json(build_chief_geologist_report(project_data_for_report()))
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
                self._send_json(result)
                return

            payload = self._read_json()
            if route == "/api/reviews":
                save_review(
                    candidate_type=payload.get("candidate_type"),
                    candidate_id=payload.get("candidate_id"),
                    decision=payload.get("decision"),
                    reviewer=payload.get("reviewer", "local"),
                    note=payload.get("note", ""),
                )
                self._send_json({"saved": True})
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
