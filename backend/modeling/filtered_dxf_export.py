"""Build Datamine-friendly filtered DXF string and wireframe files."""

from __future__ import annotations

import io
import math
import zipfile

import ezdxf

from backend.analysis.enrichment import enrich_feature
from backend.analysis.spatial_metrics import centroid
from backend.modeling.level_association import (
    _attitude,
    continuation_polylines,
)
from backend.modeling.level_sets import multilevel_merged_feature_ids
from backend.models.contact import Contact
from backend.models.fault import Fault

LAYER_JOINED_FAULT = "JOINED_FAULT"
LAYER_JOINED_CONTACT = "JOINED_CONTACT"
LAYER_TRACE_FAULT = "TRACE_FAULT"
LAYER_TRACE_CONTACT = "TRACE_CONTACT"
LAYER_STRIKE_DIP = "STRIKE_DIP"
LAYER_SURFACE_FAULT = "SURFACE_FAULT"
LAYER_SURFACE_CONTACT = "SURFACE_CONTACT"
LAYER_MODEL_FAULT = "MODEL_FAULT"
LAYER_MODEL_CONTACT = "MODEL_CONTACT"

STRING_DXF_NAME = "filtreli-kot_st.dxf"
WIREFRAME_DXF_NAME = "filtreli-kot_wftr.dxf"
README_NAME = "README.txt"

_FILTERED_README = """Geology Copilot — filtreli DXF ön verisi
=======================================

İçerik
------
* filtreli-kot_st.dxf — string (iz) dosyası
* filtreli-kot_wftr.dxf — wireframe / yüzey kenarı dosyası

Katman anlamı
-------------
* JOINED_FAULT / JOINED_CONTACT
  Aynı yapıya ait parçalar, uçları ≤ 0.1 m çakışınca birleştirilmiş izlerdir
  (Datamine MRS / merge-string-segments karşılığı). Bu birleşme jeolojik
  onay veya yaş sırası değildir.
* TRACE_FAULT / TRACE_CONTACT
  Tekil / birleşmemiş iz parçalarıdır.
* STRIKE_DIP — yönelim metni (ön-veri).
* SURFACE_* / MODEL_* — varsa yüzey kenarı veya model önizlemesi.

Sınırlar
--------
* Yaş, atım veya kesin kesme ilişkisi yazılmaz.
* Aday devam / PRO ilişkileri bu DXF'te kesinlenmez; QA için ayrıdır.
* Üretilen geometri litoloji / tenör / kaynak modeli değildir.
"""

_STRING_LAYERS = (
    LAYER_JOINED_FAULT,
    LAYER_JOINED_CONTACT,
    LAYER_TRACE_FAULT,
    LAYER_TRACE_CONTACT,
    LAYER_MODEL_FAULT,
    LAYER_MODEL_CONTACT,
    LAYER_STRIKE_DIP,
    LAYER_SURFACE_FAULT,
    LAYER_SURFACE_CONTACT,
)
_WIREFRAME_LAYERS = (
    LAYER_SURFACE_FAULT,
    LAYER_SURFACE_CONTACT,
)

_TICK_HALF_LENGTH_M = 5.0
_TEXT_HEIGHT_M = 2.0


def build_filtered_dxf(
    features,
    *,
    elevation,
    tolerance,
    scale_profile,
    meshes=None,
    modeled_traces=None,
):
    """Return separate string and wireframe DXF bytes plus counts.

    ``filtreli-kot_st.dxf`` holds the merged continuation strings, the grouped
    traces that produced a surface, strike/dip labels where a dip exists, and
    the on-screen wireframes as SURFACE_* edge strings. ``filtreli-kot_wftr.dxf``
    holds those same surfaces as 3DFACE triangles inside the elevation window.
    """
    if elevation is None:
        raise ValueError("Filtreli DXF için hedef kot gerekir.")
    selected = [
        feature
        for feature in features or []
        if _in_z_window(feature, elevation, tolerance)
        and len(_feature_points(feature)) >= 2
    ]
    if not selected:
        raise ValueError("Seçilen kot aralığında geometri yok.")

    faults, contacts = _model_features(selected)
    faults = [
        enrich_feature(feature) if not _has_orientation(feature) else feature
        for feature in faults
    ]
    contacts = [
        enrich_feature(feature) if not _has_orientation(feature) else feature
        for feature in contacts
    ]

    fault_polylines = continuation_polylines(faults, scale_profile=scale_profile)
    contact_polylines = continuation_polylines(contacts, scale_profile=scale_profile)

    string_document = _new_document(_STRING_LAYERS)
    string_space = string_document.modelspace()
    feature_count = 0
    joined_count = 0
    for item in fault_polylines:
        layer = (
            LAYER_JOINED_FAULT if item["member_count"] > 1 else LAYER_TRACE_FAULT
        )
        string_space.add_polyline3d(item["points"], dxfattribs={"layer": layer})
        feature_count += 1
        if item["member_count"] > 1:
            joined_count += item["member_count"]

    for item in contact_polylines:
        layer = (
            LAYER_JOINED_CONTACT
            if item["member_count"] > 1
            else LAYER_TRACE_CONTACT
        )
        string_space.add_polyline3d(item["points"], dxfattribs={"layer": layer})
        feature_count += 1
        if item["member_count"] > 1:
            joined_count += item["member_count"]

    _write_modeled_traces(string_space, modeled_traces)

    strike_dip_count = 0
    for feature in faults + contacts:
        if _write_strike_dip(string_space, feature):
            strike_dip_count += 1

    window_triangles = list(
        _iter_window_triangles(
            meshes or [],
            elevation=elevation,
            tolerance=tolerance,
        )
    )
    surface_edge_count = _write_surface_edge_strings(string_space, window_triangles)

    wireframe_document = _new_document(_WIREFRAME_LAYERS)
    surface_count = _write_surfaces(
        wireframe_document.modelspace(),
        window_triangles,
    )

    return {
        "string_dxf": _document_bytes(string_document),
        "wireframe_dxf": _document_bytes(wireframe_document),
        "string_name": STRING_DXF_NAME,
        "wireframe_name": WIREFRAME_DXF_NAME,
        "readme": _FILTERED_README.encode("utf-8"),
        "readme_name": README_NAME,
        "counts": {
            "feature_count": feature_count,
            "joined_count": joined_count,
            "surface_count": surface_count,
            "surface_edge_count": surface_edge_count,
            "strike_dip_count": strike_dip_count,
        },
    }


def build_multilevel_linked_dxf(
    features,
    candidates,
    *,
    min_source_faults=3,
    meshes=None,
):
    """Export only cross-level PRO structures with enough merged source faults.

    This is the QA product path: no TRACE dump of every singleton in a Z window.
    """
    kept_ids = multilevel_merged_feature_ids(
        features,
        candidates,
        min_source_faults=min_source_faults,
    )
    selected = [
        feature
        for feature in features or []
        if (
            (feature.get("id") if isinstance(feature, dict) else feature.id)
            in kept_ids
        )
        and len(_feature_points(feature)) >= 2
    ]
    if not selected:
        raise ValueError(
            "Çok katlı birleşik yapı yok. Önce temsilci setlerde PRO çalıştırın "
            "veya 'Min. birleşen fay' eşiğini düşürün."
        )

    faults, contacts = _model_features(selected)
    faults = [
        enrich_feature(feature) if not _has_orientation(feature) else feature
        for feature in faults
    ]
    contacts = [
        enrich_feature(feature) if not _has_orientation(feature) else feature
        for feature in contacts
    ]

    string_document = _new_document(_STRING_LAYERS)
    string_space = string_document.modelspace()
    feature_count = 0
    joined_count = 0
    for feature in faults:
        points = list(feature.points)
        sources = (feature.attributes or {}).get("source_feature_ids") or [feature.id]
        member_count = len(sources) if isinstance(sources, list) else 1
        layer = LAYER_JOINED_FAULT if member_count > 1 else LAYER_TRACE_FAULT
        string_space.add_polyline3d(points, dxfattribs={"layer": layer})
        feature_count += 1
        if member_count > 1:
            joined_count += member_count
    for feature in contacts:
        points = list(feature.points)
        sources = (feature.attributes or {}).get("source_feature_ids") or [feature.id]
        member_count = len(sources) if isinstance(sources, list) else 1
        layer = LAYER_JOINED_CONTACT if member_count > 1 else LAYER_TRACE_CONTACT
        string_space.add_polyline3d(points, dxfattribs={"layer": layer})
        feature_count += 1
        if member_count > 1:
            joined_count += member_count

    strike_dip_count = 0
    for feature in faults + contacts:
        if _write_strike_dip(string_space, feature):
            strike_dip_count += 1

    name_set = {
        (feature.get("id") if isinstance(feature, dict) else feature.id)
        for feature in selected
    }
    linked_triangles = list(_iter_named_triangles(meshes or [], name_set))
    surface_edge_count = _write_surface_edge_strings(string_space, linked_triangles)

    wireframe_document = _new_document(_WIREFRAME_LAYERS)
    surface_count = _write_surfaces(
        wireframe_document.modelspace(),
        linked_triangles,
    )

    return {
        "string_dxf": _document_bytes(string_document),
        "wireframe_dxf": _document_bytes(wireframe_document),
        "string_name": STRING_DXF_NAME,
        "wireframe_name": WIREFRAME_DXF_NAME,
        "readme": _FILTERED_README.encode("utf-8"),
        "readme_name": README_NAME,
        "counts": {
            "feature_count": feature_count,
            "joined_count": joined_count,
            "surface_count": surface_count,
            "surface_edge_count": surface_edge_count,
            "strike_dip_count": strike_dip_count,
            "structure_count": len(kept_ids),
        },
    }


def pack_filtered_dxf_zip(export):
    """Pack string, wireframe, and README members into one zip archive."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(export["string_name"], export["string_dxf"])
        archive.writestr(export["wireframe_name"], export["wireframe_dxf"])
        archive.writestr(
            export.get("readme_name") or README_NAME,
            export.get("readme") or _FILTERED_README.encode("utf-8"),
        )
    return buffer.getvalue()


def _new_document(layer_names):
    document = ezdxf.new("R2010")
    for layer_name in layer_names:
        document.layers.add(layer_name)
    return document


def _document_bytes(document):
    stream = io.StringIO()
    document.write(stream)
    return stream.getvalue().encode("utf-8")


def _write_strike_dip(modelspace, feature):
    attitude = _attitude(feature)
    if attitude is None:
        return False
    strike, dip, dip_direction, _source = attitude
    if dip is None or dip_direction is None or strike is None:
        return False
    points = list(feature.points)
    if len(points) < 2:
        return False
    center = centroid(points)
    radians = math.radians(strike)
    direction = (math.sin(radians), math.cos(radians))
    start = (
        center[0] - direction[0] * _TICK_HALF_LENGTH_M,
        center[1] - direction[1] * _TICK_HALF_LENGTH_M,
        center[2],
    )
    end = (
        center[0] + direction[0] * _TICK_HALF_LENGTH_M,
        center[1] + direction[1] * _TICK_HALF_LENGTH_M,
        center[2],
    )
    modelspace.add_polyline3d(
        [start, end],
        dxfattribs={"layer": LAYER_STRIKE_DIP},
    )
    label = f"S {strike:.0f} / D {dip:.0f} / DD {dip_direction:.0f}"
    text = modelspace.add_text(
        label,
        dxfattribs={
            "layer": LAYER_STRIKE_DIP,
            "height": _TEXT_HEIGHT_M,
        },
    )
    text.dxf.insert = (float(center[0]), float(center[1]), float(center[2]))
    return True


def _iter_window_triangles(meshes, *, elevation, tolerance):
    z_min = elevation - tolerance
    z_max = elevation + tolerance
    for mesh in meshes:
        kind = mesh.get("kind")
        layer = (
            LAYER_SURFACE_FAULT
            if kind == "fault"
            else LAYER_SURFACE_CONTACT
            if kind == "contact"
            else None
        )
        if layer is None:
            continue
        xs = mesh.get("x") or []
        ys = mesh.get("y") or []
        zs = mesh.get("z") or []
        triangles = zip(mesh.get("i") or [], mesh.get("j") or [], mesh.get("k") or [])
        vertex_count = min(len(xs), len(ys), len(zs))
        for i_index, j_index, k_index in triangles:
            if (
                not 0 <= i_index < vertex_count
                or not 0 <= j_index < vertex_count
                or not 0 <= k_index < vertex_count
            ):
                continue
            triangle_z = (zs[i_index], zs[j_index], zs[k_index])
            if max(triangle_z) < z_min or min(triangle_z) > z_max:
                continue
            yield (
                layer,
                (float(xs[i_index]), float(ys[i_index]), float(zs[i_index])),
                (float(xs[j_index]), float(ys[j_index]), float(zs[j_index])),
                (float(xs[k_index]), float(ys[k_index]), float(zs[k_index])),
            )


def _iter_named_triangles(meshes, feature_ids):
    """Yield mesh triangles whose feature_name is in the kept ID set."""
    if not feature_ids:
        return
    for mesh in meshes:
        name = mesh.get("feature_name") or mesh.get("name") or mesh.get("id")
        if name not in feature_ids:
            continue
        kind = mesh.get("kind")
        layer = (
            LAYER_SURFACE_FAULT
            if kind == "fault"
            else LAYER_SURFACE_CONTACT
            if kind == "contact"
            else None
        )
        if layer is None:
            continue
        xs = mesh.get("x") or []
        ys = mesh.get("y") or []
        zs = mesh.get("z") or []
        triangles = zip(mesh.get("i") or [], mesh.get("j") or [], mesh.get("k") or [])
        vertex_count = min(len(xs), len(ys), len(zs))
        for i_index, j_index, k_index in triangles:
            if (
                not 0 <= i_index < vertex_count
                or not 0 <= j_index < vertex_count
                or not 0 <= k_index < vertex_count
            ):
                continue
            yield (
                layer,
                (float(xs[i_index]), float(ys[i_index]), float(zs[i_index])),
                (float(xs[j_index]), float(ys[j_index]), float(zs[j_index])),
                (float(xs[k_index]), float(ys[k_index]), float(zs[k_index])),
            )


def _write_modeled_traces(modelspace, modeled_traces):
    """Write the grouped traces that were sent to the implicit surface."""
    for item in modeled_traces or []:
        kind = item.get("kind")
        layer = (
            LAYER_MODEL_FAULT
            if kind == "fault"
            else LAYER_MODEL_CONTACT
            if kind == "contact"
            else None
        )
        points = item.get("points") or []
        if layer is None or len(points) < 2:
            continue
        modelspace.add_polyline3d(
            [tuple(float(value) for value in point) for point in points],
            dxfattribs={"layer": layer},
        )


def _write_surfaces(modelspace, triangles):
    written = 0
    for layer, first, second, third in triangles:
        modelspace.add_3dface(
            (first, second, third),
            dxfattribs={"layer": layer},
        )
        written += 1
    return written


def _write_surface_edge_strings(modelspace, triangles):
    """Write unique triangle edges as 2-point polylines for Datamine strings."""
    seen = set()
    written = 0
    for layer, first, second, third in triangles:
        for start, end in ((first, second), (second, third), (third, first)):
            key = (layer, _edge_key(start, end))
            if key in seen:
                continue
            seen.add(key)
            modelspace.add_polyline3d(
                [start, end],
                dxfattribs={"layer": layer},
            )
            written += 1
    return written


def _edge_key(start, end):
    left = tuple(round(float(value), 4) for value in start)
    right = tuple(round(float(value), 4) for value in end)
    return (left, right) if left <= right else (right, left)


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


def _model_features(features):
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
