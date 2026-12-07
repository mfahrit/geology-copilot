import json
import math
import re
from collections import defaultdict

import ezdxf

from backend import config
from backend.analysis.enrichment import enrich_feature
from backend.dxf.importer import extract_texts
from backend.models.contact import Contact
from backend.models.fault import Fault


_FAULT_LABEL_LAYER = "FAY_ETIKET"
_FAULT_PLANE_LAYER = "FAY_HAT"
_SINGLE_TRACE_LAYER = "FAY_TEKIL"
_FAULT_LABEL_TOLERANCE_M = 0.05
_LINE_JOIN_TOLERANCE_M = 0.1
_FAULT_LABEL_PATTERN = re.compile(
    r"^\s*(?P<code>\S+)\s+"
    r"(?P<strike>[+-]?(?:\d+(?:\.\d*)?|\.\d+))\s*/\s*"
    r"(?P<dip>[+-]?(?:\d+(?:\.\d*)?|\.\d+))\s*$"
)


def _polyline_points(entity, round_coordinates=False):
    if entity.dxftype() == "POLYLINE":
        points = [
            [vertex.dxf.location.x, vertex.dxf.location.y, vertex.dxf.location.z]
            for vertex in entity.vertices
        ]
    else:
        elevation = entity.dxf.elevation
        points = [
            [point[0], point[1], elevation]
            for point in entity.get_points("xy")
        ]

    _validate_points(points, entity.dxftype(), entity.dxf.layer)

    if round_coordinates:
        return [[round(value, 2) for value in point] for point in points]
    return points


def _validate_points(points, entity_type, layer):
    minimum_points = 2
    if len(points) < minimum_points:
        raise ValueError(
            f"{entity_type} on layer {layer!r} has {len(points)} points; "
            f"at least {minimum_points} are required."
        )

    for point_index, point in enumerate(points):
        if len(point) != 3 or any(
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            for value in point
        ):
            raise ValueError(
                f"{entity_type} on layer {layer!r} has invalid XYZ "
                f"coordinates at point {point_index}."
            )


def _parse_fault_label(text):
    match = _FAULT_LABEL_PATTERN.fullmatch(text)
    if match is None:
        raise ValueError(f"Invalid FAY_ETIKET measurement text: {text!r}.")

    strike = float(match.group("strike"))
    dip = float(match.group("dip"))
    if (
        not math.isfinite(strike)
        or not math.isfinite(dip)
        or not 0 <= strike < 360
        or not 0 <= dip <= 90
    ):
        raise ValueError(f"Out-of-range FAY_ETIKET measurement: {text!r}.")

    return {
        "field_code": match.group("code"),
        "datamine_strike": strike,
        "datamine_dip": dip,
        "datamine_dip_direction": (strike + 90) % 360,
        "field_measurement_text": text,
    }


def _distance(first, second):
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(first, second)))


def _fault_label_attributes(document, entities):
    fault_polylines = [
        (sequence_index, entity, _polyline_points(entity))
        for sequence_index, entity in enumerate(entities)
        if entity.dxf.layer == _FAULT_PLANE_LAYER
        and entity.dxftype() in ("POLYLINE", "LWPOLYLINE")
    ]
    labels = extract_texts(document, layer=_FAULT_LABEL_LAYER)
    if not fault_polylines:
        if labels:
            raise ValueError("FAY_ETIKET text exists without FAY_HAT polylines.")
        return {}
    if not labels:
        raise ValueError("FAY_HAT polylines have no FAY_ETIKET measurements.")

    parsed_labels = []
    seen_codes = set()
    for label in labels:
        parsed = _parse_fault_label(label["text"])
        if parsed["field_code"] in seen_codes:
            raise ValueError(
                f"Duplicate FAY_ETIKET field code {parsed['field_code']!r}."
            )
        seen_codes.add(parsed["field_code"])
        parsed_labels.append({**label, **parsed})

    nearest_by_polyline = {}
    distance_by_pair = {}
    polylines_by_label = {index: [] for index in range(len(parsed_labels))}
    for sequence_index, _, points in fault_polylines:
        candidates = []
        for label_index, label in enumerate(parsed_labels):
            distance = min(
                _distance(point, label["insertion_point"])
                for point in points
            )
            if distance < _FAULT_LABEL_TOLERANCE_M:
                candidates.append((label_index, distance))
                distance_by_pair[(sequence_index, label_index)] = distance
                polylines_by_label[label_index].append(sequence_index)

        if not candidates:
            raise ValueError(
                "FAY_HAT polyline at modelspace index "
                f"{sequence_index} has no FAY_ETIKET within "
                f"{_FAULT_LABEL_TOLERANCE_M} m."
            )

        nearest_distance = min(distance for _, distance in candidates)
        nearest = [
            label_index
            for label_index, distance in candidates
            if math.isclose(distance, nearest_distance, rel_tol=0, abs_tol=1e-9)
        ]
        nearest_by_polyline[sequence_index] = nearest

    matches = {}
    used_labels = set()
    for sequence_index, _, _ in fault_polylines:
        nearest = nearest_by_polyline[sequence_index]
        requires_tiebreak = any(
            len(polylines_by_label[label_index]) > 1
            for label_index in nearest
        )
        if len(nearest) > 1 and not requires_tiebreak:
            raise ValueError(
                "Equally-near FAY_ETIKET texts are ambiguous at modelspace "
                f"index {sequence_index}; no shared-polyline tie exists."
            )
        if requires_tiebreak:
            adjacent = [
                label_index
                for label_index in nearest
                if parsed_labels[label_index]["sequence_index"]
                == sequence_index + 1
            ]
            if len(adjacent) != 1:
                raise ValueError(
                    "Ambiguous FAY_HAT/FAY_ETIKET match at modelspace index "
                    f"{sequence_index}; no unique adjacent label exists."
                )
            label_index = adjacent[0]
            match_method = "distance_plus_sequence_tiebreak"
        else:
            label_index = nearest[0]
            match_method = "distance"

        if label_index in used_labels:
            raise ValueError(
                "A FAY_ETIKET measurement was matched to multiple polylines."
            )
        used_labels.add(label_index)
        label = parsed_labels[label_index]
        matches[sequence_index] = {
            "field_code": label["field_code"],
            "datamine_strike": label["datamine_strike"],
            "datamine_dip": label["datamine_dip"],
            "datamine_dip_direction": label["datamine_dip_direction"],
            "field_measurement_text": label["text"],
            "match_method": match_method,
            "match_distance_m": distance_by_pair[
                (sequence_index, label_index)
            ],
        }

    unmatched_labels = [
        label["text"]
        for index, label in enumerate(parsed_labels)
        if index not in used_labels
    ]
    if unmatched_labels:
        raise ValueError(
            f"Unmatched FAY_ETIKET measurements: {unmatched_labels!r}."
        )
    return matches


def _line_points(entity, round_coordinates=False):
    points = [
        [entity.dxf.start.x, entity.dxf.start.y, entity.dxf.start.z],
        [entity.dxf.end.x, entity.dxf.end.y, entity.dxf.end.z],
    ]
    _validate_points(points, entity.dxftype(), entity.dxf.layer)
    if round_coordinates:
        return [[round(value, 2) for value in point] for point in points]
    return points


def _chain_line_segments(segments):
    """Join LINE entities that meet at an endpoint into polylines.

    A vertex used by exactly two segments is an interior joint. Junctions
    stay broken so a branch does not become one self-overlapping trace.
    """
    if not segments:
        return []
    tolerance = _LINE_JOIN_TOLERANCE_M

    def endpoint_key(point):
        return (
            round(point[0] / tolerance),
            round(point[1] / tolerance),
            round(point[2] / tolerance),
        )

    uses = defaultdict(list)
    for index, segment in enumerate(segments):
        uses[endpoint_key(segment[0])].append((index, 0))
        uses[endpoint_key(segment[1])].append((index, 1))
    link = {}
    for group in uses.values():
        if len(group) == 2 and group[0][0] != group[1][0]:
            link[group[0]] = group[1]
            link[group[1]] = group[0]

    visited = set()
    chains = []
    for start_index in range(len(segments)):
        if start_index in visited:
            continue
        if (start_index, 0) not in link:
            enter_end = 0
        elif (start_index, 1) not in link:
            enter_end = 1
        else:
            enter_end = 0
        points = []
        segment_index = start_index
        while True:
            visited.add(segment_index)
            segment = segments[segment_index]
            if enter_end == 0:
                ordered = segment
                leave_end = 1
            else:
                ordered = [segment[1], segment[0]]
                leave_end = 0
            if not points:
                points.extend(ordered)
            else:
                points.append(ordered[1])
            nxt = link.get((segment_index, leave_end))
            if nxt is None or nxt[0] in visited:
                break
            segment_index, enter_end = nxt
        chains.append(points)
    return chains


def _feature_from_points(
    source_path,
    feature_type,
    id_prefix,
    sequence_number,
    layer,
    points,
    attributes,
    geometry_type,
    z_source,
):
    feature = {
        "id": f"{id_prefix}{sequence_number:03d}",
        "type": feature_type,
        "layer": layer,
        "source_file": source_path.name,
        "vertex_count": len(points),
        "geometry": {
            "type": geometry_type,
            "points": points,
            "z_source": z_source,
        },
        "spatial_reference": dict(config.SPATIAL_REFERENCE),
        "attributes": attributes,
        "relations": [],
    }
    if feature_type == "Contact":
        feature["geological_context"] = {
            "unit_a": None,
            "unit_b": None,
            "contact_type": None,
            "younger_side": None,
            "stratigraphic_order": None,
            "interpretation_status": "unclassified",
        }
        contact = Contact(
            contact_id=feature["id"],
            layer=feature["layer"],
            source_file=feature["source_file"],
            geometry=feature["geometry"],
            attributes=feature["attributes"],
            relations=feature["relations"],
            spatial_reference=feature["spatial_reference"],
            geological_context=feature["geological_context"],
        )
        enrich_feature(contact)
        feature["attributes"] = contact.attributes
    else:
        fault = Fault(
            fault_id=feature["id"],
            layer=feature["layer"],
            source_file=feature["source_file"],
            geometry=feature["geometry"],
            attributes=feature["attributes"],
            relations=feature["relations"],
            spatial_reference=feature["spatial_reference"],
        )
        enrich_feature(fault)
        feature["attributes"] = fault.attributes
    return feature


def _export_features(source_path, output_path, feature_type, id_prefix, round_coordinates=False):
    document = ezdxf.readfile(source_path)
    entities = list(document.modelspace())
    fault_label_attributes = (
        _fault_label_attributes(document, entities)
        if feature_type == "Fault"
        else {}
    )
    features = []
    line_segments = defaultdict(list)
    for sequence_index, entity in enumerate(entities):
        if entity.dxftype() == "LINE":
            points = _line_points(entity, round_coordinates=round_coordinates)
            line_segments[entity.dxf.layer].append(points)
            continue
        if entity.dxftype() not in ("POLYLINE", "LWPOLYLINE"):
            continue

        points = _polyline_points(entity, round_coordinates=round_coordinates)
        attributes = {}
        if feature_type == "Fault":
            attributes["is_single_trace"] = (
                entity.dxf.layer == _SINGLE_TRACE_LAYER
                and len(points) == 2
            )
            if entity.dxf.layer == _FAULT_PLANE_LAYER:
                try:
                    attributes.update(fault_label_attributes[sequence_index])
                except KeyError as error:
                    raise ValueError(
                        "A FAY_HAT polyline has no resolved field label."
                    ) from error

        feature = {
            "id": f"{id_prefix}{len(features) + 1:03d}",
            "type": feature_type,
            "layer": entity.dxf.layer,
            "source_file": source_path.name,
            "vertex_count": len(points),
            "geometry": {
                "type": entity.dxftype(),
                "points": points,
                "z_source": (
                    "entity_elevation"
                    if entity.dxftype() == "LWPOLYLINE"
                    else "vertex_coordinate"
                ),
            },
            "spatial_reference": dict(config.SPATIAL_REFERENCE),
            "attributes": attributes,
            "relations": [],
        }
        if feature_type == "Contact":
            feature["geological_context"] = {
                "unit_a": None,
                "unit_b": None,
                "contact_type": None,
                "younger_side": None,
                "stratigraphic_order": None,
                "interpretation_status": "unclassified",
            }
            contact = Contact(
                contact_id=feature["id"],
                layer=feature["layer"],
                source_file=feature["source_file"],
                geometry=feature["geometry"],
                attributes=feature["attributes"],
                relations=feature["relations"],
                spatial_reference=feature["spatial_reference"],
                geological_context=feature["geological_context"],
            )
            enrich_feature(contact)
            feature["attributes"] = contact.attributes
        else:
            fault = Fault(
                fault_id=feature["id"],
                layer=feature["layer"],
                source_file=feature["source_file"],
                geometry=feature["geometry"],
                attributes=feature["attributes"],
                relations=feature["relations"],
                spatial_reference=feature["spatial_reference"],
            )
            enrich_feature(fault)
            feature["attributes"] = fault.attributes
        features.append(feature)

    for layer, segments in line_segments.items():
        for points in _chain_line_segments(segments):
            attributes = {}
            if feature_type == "Fault":
                attributes["is_single_trace"] = (
                    layer == _SINGLE_TRACE_LAYER and len(points) == 2
                )
            features.append(
                _feature_from_points(
                    source_path,
                    feature_type,
                    id_prefix,
                    len(features) + 1,
                    layer,
                    points,
                    attributes,
                    "POLYLINE",
                    "vertex_coordinate",
                )
            )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as output_file:
        json.dump(features, output_file, indent=2, ensure_ascii=False)

    return features


def export_faults():
    return _export_features(
        config.FAULT_DXF,
        config.FAULTS_JSON,
        "Fault",
        "F",
        round_coordinates=True,
    )


def export_contacts():
    return _export_features(
        config.CONTACT_DXF,
        config.CONTACTS_JSON,
        "Contact",
        "K",
    )


if __name__ == "__main__":
    export_faults()
    export_contacts()
