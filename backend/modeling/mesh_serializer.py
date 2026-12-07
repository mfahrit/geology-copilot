"""Convert LoopStructural isosurfaces to Plotly mesh3d payloads."""

import math

import numpy as np
from scipy.spatial import cKDTree

MESH3D_KEYS = ("x", "y", "z", "i", "j", "k")
INTERSECTION_DISTANCE_M = 5.0
DEFAULT_CLIP_RADIUS_M = 10.0
_MAX_INTERSECTION_SAMPLES = 4000


def mesh3d_from_surface(vertices, triangles):
    """Return a finite Plotly ``mesh3d`` dictionary.

    Vertices containing NaN or Inf are removed. Triangles that referenced a
    removed vertex are dropped, and the remaining indices are remapped.
    """
    vertex_array = np.asarray(vertices, dtype=float)
    triangle_array = np.asarray(triangles, dtype=int)
    if vertex_array.size == 0:
        vertex_array = np.zeros((0, 3), dtype=float)
    if vertex_array.ndim != 2 or vertex_array.shape[1] != 3:
        raise ValueError("Surface vertices must have shape (N, 3).")
    if triangle_array.size == 0:
        triangle_array = np.zeros((0, 3), dtype=int)
    if triangle_array.ndim != 2 or triangle_array.shape[1] != 3:
        raise ValueError("Surface triangles must have shape (M, 3).")

    finite = np.isfinite(vertex_array).all(axis=1)
    index_map = np.full(vertex_array.shape[0], -1, dtype=int)
    index_map[finite] = np.arange(int(finite.sum()))
    kept = vertex_array[finite]

    if triangle_array.shape[0] == 0:
        remapped = triangle_array
    else:
        in_range = np.logical_and(triangle_array >= 0, triangle_array < len(index_map)).all(axis=1)
        mapped = np.full(triangle_array.shape, -1, dtype=int)
        mapped[in_range] = index_map[triangle_array[in_range]]
        remapped = mapped[(mapped >= 0).all(axis=1)]

    return {
        "x": [float(value) for value in kept[:, 0]],
        "y": [float(value) for value in kept[:, 1]],
        "z": [float(value) for value in kept[:, 2]],
        "i": [int(value) for value in remapped[:, 0]],
        "j": [int(value) for value in remapped[:, 1]],
        "k": [int(value) for value in remapped[:, 2]],
    }


def clip_mesh_to_points(mesh, points, clip_radius=DEFAULT_CLIP_RADIUS_M):
    """Drop triangles that leave the neighbourhood of the measured points.

    A triangle stays only when every vertex is within ``clip_radius`` metres
    of at least one anchor point. The radius is the gallery influence around
    the trace that built the surface. An empty anchor set leaves the mesh
    unchanged.
    """
    if isinstance(clip_radius, bool) or not isinstance(clip_radius, (int, float)):
        raise ValueError("clip_radius must be a non-negative finite number.")
    if not math.isfinite(clip_radius) or clip_radius < 0:
        raise ValueError("clip_radius must be a non-negative finite number.")

    vertices = np.column_stack(
        (
            np.asarray(mesh.get("x", []), dtype=float),
            np.asarray(mesh.get("y", []), dtype=float),
            np.asarray(mesh.get("z", []), dtype=float),
        )
    ) if mesh.get("x") else np.zeros((0, 3), dtype=float)
    triangles = np.column_stack(
        (
            np.asarray(mesh.get("i", []), dtype=int),
            np.asarray(mesh.get("j", []), dtype=int),
            np.asarray(mesh.get("k", []), dtype=int),
        )
    ) if mesh.get("i") else np.zeros((0, 3), dtype=int)
    anchors = _finite_anchors(points)
    if len(vertices) == 0 or len(anchors) == 0 or len(triangles) == 0:
        return mesh3d_from_surface(vertices, triangles)

    distances, _ = cKDTree(anchors).query(vertices, k=1)
    inside = np.asarray(distances, dtype=float) <= float(clip_radius)
    kept = triangles[inside[triangles].all(axis=1)]
    if len(kept) == 0:
        return mesh3d_from_surface(np.zeros((0, 3), dtype=float), np.zeros((0, 3), dtype=int))
    used = np.unique(kept)
    index_map = np.full(len(vertices), -1, dtype=int)
    index_map[used] = np.arange(len(used))
    return mesh3d_from_surface(vertices[used], index_map[kept])


def serialize_model(model, clip_radius=DEFAULT_CLIP_RADIUS_M):
    """Extract fault and contact isosurfaces as lightweight mesh records.

    Each surface is clipped to ``clip_radius`` metres around the structural
    observations that belong to that feature.
    """
    meshes = []
    for feature in getattr(model, "features", []):
        value = _iso_value(model, feature)
        try:
            surfaces = feature.surfaces(value)
        except Exception:
            continue
        anchors = _observation_points(model, getattr(feature, "name", ""))
        for surface in surfaces or []:
            vertices = getattr(surface, "vertices", None)
            triangles = getattr(surface, "triangles", None)
            if vertices is None or triangles is None:
                continue
            mesh = clip_mesh_to_points(
                mesh3d_from_surface(vertices, triangles),
                anchors,
                clip_radius=clip_radius,
            )
            if not mesh["x"] or not mesh["i"]:
                continue
            meshes.append(
                {
                    "feature_name": str(getattr(feature, "name", "")),
                    "kind": _feature_kind(feature),
                    "value": float(value),
                    **mesh,
                }
            )
    return {"meshes": meshes}


def _finite_anchors(points):
    array = np.asarray(points, dtype=float)
    if array.size == 0:
        return np.zeros((0, 3), dtype=float)
    if array.ndim != 2 or array.shape[1] != 3:
        raise ValueError("Clip anchors must have shape (N, 3).")
    return array[np.isfinite(array).all(axis=1)]


def _observation_points(model, feature_name):
    data = getattr(model, "data", None)
    columns = getattr(data, "columns", [])
    if data is None or not {"feature_name", "X", "Y", "Z"}.issubset(set(columns)):
        return np.zeros((0, 3), dtype=float)
    rows = data.loc[data["feature_name"] == feature_name, ["X", "Y", "Z"]]
    return rows.to_numpy(dtype=float)


def _iso_value(model, feature):
    if _feature_kind(feature) == "fault":
        return 0.0
    data = getattr(model, "data", None)
    if data is None or "feature_name" not in getattr(data, "columns", []):
        return 0.0
    values = data.loc[data["feature_name"] == feature.name, "val"]
    array = np.asarray(values, dtype=float)
    finite = array[np.isfinite(array)]
    if finite.size == 0:
        return 0.0
    return float(np.median(finite))


def _feature_kind(feature):
    if type(feature).__name__ == "FaultSegment":
        return "fault"
    return "contact"


def evaluate_holdout_qa(
    meshes,
    holdout_features,
    threshold_m=INTERSECTION_DISTANCE_M,
):
    """Distance of held-out field traces to the solved mesh vertices.

    Returns ``min_m`` / ``mean_m`` / ``max_m`` over hold-out sample points and
    ``status`` ``pass`` when ``mean_m <= threshold_m``, else ``fail``.
    """
    if isinstance(threshold_m, bool) or not isinstance(threshold_m, (int, float)):
        raise ValueError("threshold_m must be a non-negative finite number.")
    if not math.isfinite(threshold_m) or threshold_m < 0:
        raise ValueError("threshold_m must be a non-negative finite number.")

    holdout_points = []
    for feature in holdout_features or []:
        geometry = getattr(feature, "geometry", None)
        if isinstance(geometry, dict) and "points" in geometry:
            points = geometry["points"]
        else:
            points = getattr(feature, "points", None) or ()
        for point in points:
            try:
                holdout_points.append(
                    [float(point[0]), float(point[1]), float(point[2])]
                )
            except (TypeError, ValueError, IndexError):
                continue
    holdout_points = np.asarray(holdout_points, dtype=float)
    if holdout_points.size:
        holdout_points = holdout_points[np.isfinite(holdout_points).all(axis=1)]

    mesh_points = []
    for mesh in meshes or []:
        sample = _sample_vertices(mesh)
        if len(sample):
            mesh_points.append(sample)
    if mesh_points:
        mesh_points = np.vstack(mesh_points)
        mesh_points = mesh_points[np.isfinite(mesh_points).all(axis=1)]
    else:
        mesh_points = np.zeros((0, 3), dtype=float)

    if len(holdout_points) == 0:
        return {
            "min_m": None,
            "mean_m": None,
            "max_m": None,
            "threshold_m": float(threshold_m),
            "status": "pass",
            "point_count": 0,
            "mesh_vertex_count": int(len(mesh_points)),
        }
    if len(mesh_points) == 0:
        return {
            "min_m": None,
            "mean_m": None,
            "max_m": None,
            "threshold_m": float(threshold_m),
            "status": "fail",
            "point_count": int(len(holdout_points)),
            "mesh_vertex_count": 0,
        }

    distances, _ = cKDTree(mesh_points).query(holdout_points, k=1)
    distances = np.asarray(distances, dtype=float)
    distances = distances[np.isfinite(distances)]
    if len(distances) == 0:
        return {
            "min_m": None,
            "mean_m": None,
            "max_m": None,
            "threshold_m": float(threshold_m),
            "status": "fail",
            "point_count": int(len(holdout_points)),
            "mesh_vertex_count": int(len(mesh_points)),
        }
    min_m = float(np.min(distances))
    mean_m = float(np.mean(distances))
    max_m = float(np.max(distances))
    return {
        "min_m": min_m,
        "mean_m": mean_m,
        "max_m": max_m,
        "threshold_m": float(threshold_m),
        "status": "pass" if mean_m <= float(threshold_m) else "fail",
        "point_count": int(len(distances)),
        "mesh_vertex_count": int(len(mesh_points)),
    }


def summarize_fault_contact_intersections(
    meshes,
    max_distance=INTERSECTION_DISTANCE_M,
):
    """Pair fault and contact meshes by the closest sampled vertices.

    A pair counts as an intersection when that distance is within
    ``max_distance`` metres. Sampling keeps the check local to the solved
    surfaces without requiring a triangle-triangle intersection kernel.
    """
    if isinstance(max_distance, bool) or not isinstance(max_distance, (int, float)):
        raise ValueError("max_distance must be a non-negative finite number.")
    if not math.isfinite(max_distance) or max_distance < 0:
        raise ValueError("max_distance must be a non-negative finite number.")

    faults = [mesh for mesh in meshes if mesh.get("kind") == "fault"]
    contacts = [mesh for mesh in meshes if mesh.get("kind") == "contact"]
    pairs = []
    for fault in faults:
        fault_points = _sample_vertices(fault)
        if len(fault_points) == 0:
            continue
        tree = cKDTree(fault_points)
        for contact in contacts:
            contact_points = _sample_vertices(contact)
            if len(contact_points) == 0:
                continue
            distances, _ = tree.query(contact_points, k=1)
            distance = float(np.min(distances))
            if not math.isfinite(distance):
                continue
            pairs.append(
                {
                    "fault_id": str(fault.get("feature_name")),
                    "contact_id": str(contact.get("feature_name")),
                    "min_vertex_distance_m": distance,
                    "intersects": distance <= max_distance,
                }
            )
    pairs.sort(key=lambda item: (item["fault_id"], item["contact_id"]))
    return pairs


def _sample_vertices(mesh):
    count = min(len(mesh.get("x", [])), len(mesh.get("y", [])), len(mesh.get("z", [])))
    if count == 0:
        return np.zeros((0, 3), dtype=float)
    step = max(1, count // _MAX_INTERSECTION_SAMPLES)
    points = np.column_stack(
        (
            mesh["x"][:count:step],
            mesh["y"][:count:step],
            mesh["z"][:count:step],
        )
    ).astype(float)
    finite = np.isfinite(points).all(axis=1)
    return points[finite]
