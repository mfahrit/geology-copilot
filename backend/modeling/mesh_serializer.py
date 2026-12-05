"""Convert LoopStructural isosurfaces to Plotly mesh3d payloads."""

import math

import numpy as np
from scipy.spatial import cKDTree

MESH3D_KEYS = ("x", "y", "z", "i", "j", "k")
INTERSECTION_DISTANCE_M = 5.0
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


def serialize_model(model):
    """Extract fault and contact isosurfaces as lightweight mesh records."""
    meshes = []
    for feature in getattr(model, "features", []):
        value = _iso_value(model, feature)
        try:
            surfaces = feature.surfaces(value)
        except Exception:
            continue
        for surface in surfaces or []:
            vertices = getattr(surface, "vertices", None)
            triangles = getattr(surface, "triangles", None)
            if vertices is None or triangles is None:
                continue
            mesh = mesh3d_from_surface(vertices, triangles)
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
