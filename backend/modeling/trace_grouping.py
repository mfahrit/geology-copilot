"""Join structural traces the way Datamine merge-string-segments (MRS) does.

Datamine MRS reconnects selected string segments with coincident endpoints
(typical after CAD/DXF import). This module is the in-app counterpart
(0.1 m tolerance for total-station endpoint drift). Samples ``*_gruplu.dxf``
were produced by running MRS on raw fault/contact DXFs in Studio; archive
level DXFs are still pre-MRS 2-point segments. See ``docs/SAHA_README.md``.

Only fragments whose endpoints coincide become one string. Traces that are
merely close, or that share a similar plane, stay separate. Implicit
modeling then keeps every joined trace that defines a plane. The active
elevation window, not a fixed surface count, decides what is built.
"""

import math

from backend.analysis.fault_orientation import analyze_fault_orientation
from backend.analysis.spatial_metrics import plane_normal
from backend.modeling.dip_source import (
    apply_dip_source_attributes,
    has_usable_dip,
    resolve_dip_source,
)
from backend.models.contact import Contact
from backend.models.fault import Fault

_COINCIDENT_ENDPOINT_M = 0.1
_MIN_GROUP_LENGTH_M = 20.0
_MIN_GROUP_MEMBERS = 4


class _UnionFind:
    def __init__(self, count):
        self._parent = list(range(count))
        self._rank = [0] * count

    def find(self, index):
        parent = self._parent
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    def union(self, first, second):
        first = self.find(first)
        second = self.find(second)
        if first == second:
            return
        if self._rank[first] < self._rank[second]:
            first, second = second, first
        self._parent[second] = first
        if self._rank[first] == self._rank[second]:
            self._rank[first] += 1


def merge_coincident_endpoints(features, feature_class):
    """Join fragments that share an endpoint. Every other trace is kept.

    Merged strings receive one field label when the fragments agree. Disagreeing
    labels are stored as a conflict and are not averaged.
    """
    usable = [feature for feature in features if _points(feature)]
    if not usable:
        return []
    merged = []
    for indexes in _components(usable):
        members = [usable[index] for index in indexes]
        if len(members) == 1:
            apply_dip_source_attributes(members[0])
            merged.append(members[0])
            continue
        feature = _group_feature(members, feature_class)
        if feature is None:
            merged.extend(members)
            continue
        _reconcile_labels(feature, members)
        apply_dip_source_attributes(feature)
        merged.append(feature)
    return merged


def _reconcile_labels(feature, members):
    labels = []
    for member in members:
        attributes = member.attributes or {}
        if "datamine_strike" in attributes and "datamine_dip" in attributes:
            labels.append(attributes)
    if not labels:
        feature.attributes["orientation_source"] = "merged_plane"
        feature.attributes["field_measurement_conflict"] = False
        return
    reference = (labels[0]["datamine_strike"], labels[0]["datamine_dip"])
    conflict = any(
        (item["datamine_strike"], item["datamine_dip"]) != reference
        for item in labels
    )
    if conflict:
        for key in (
            "datamine_strike",
            "datamine_dip",
            "datamine_dip_direction",
            "field_code",
            "field_measurement_text",
        ):
            feature.attributes.pop(key, None)
        feature.attributes["field_measurement_conflict"] = True
        feature.attributes["orientation_source"] = "conflicting_field_labels"
        return
    for key in (
        "datamine_strike",
        "datamine_dip",
        "datamine_dip_direction",
        "field_code",
        "field_measurement_text",
    ):
        if key in labels[0]:
            feature.attributes[key] = labels[0][key]
    feature.attributes["field_measurement_conflict"] = False
    feature.attributes["orientation_source"] = "datamine_field_measurements"


def select_model_traces(faults, contacts):
    """Return strings joined only at coincident endpoints.

    A single trace is unchanged. Two traces become one string when an end of
    each lies within 0.1 m and they belong to the same layer. Every resulting
    trace with a usable dip (FIELD/PCA) is kept. Rejected traces are listed in
    the returned stats (intake filter; not LoopStructural ``skipped``).
    """
    selected_faults, fault_stats = _select_kind(list(faults or []), Fault)
    selected_contacts, contact_stats = _select_kind(list(contacts or []), Contact)
    stats = {
        "input_faults": fault_stats["input_count"],
        "input_contacts": contact_stats["input_count"],
        "modeled_faults": len(selected_faults),
        "modeled_contacts": len(selected_contacts),
        "rejected_faults": fault_stats["rejected"],
        "rejected_contacts": contact_stats["rejected"],
        "rejected_fault_count": len(fault_stats["rejected"]),
        "rejected_contact_count": len(contact_stats["rejected"]),
        "rejected_by_reason": _count_reasons(
            fault_stats["rejected"] + contact_stats["rejected"]
        ),
    }
    return selected_faults, selected_contacts, stats


def _select_kind(features, feature_class):
    usable = [feature for feature in features if _points(feature)]
    if not usable:
        return [], {"input_count": 0, "rejected": []}
    components = _components(usable)
    grouped = []
    rejected = []
    for indexes in components:
        members = [usable[index] for index in indexes]
        feature = _group_feature(members, feature_class)
        if feature is None:
            for member in members:
                rejected.append(_intake_rejection(member, "no_usable_dip"))
            continue
        if not _keep_group(members, feature):
            if not has_usable_dip(feature):
                rejected.append(_intake_rejection(feature, "no_usable_dip"))
            else:
                rejected.append(
                    _intake_rejection(feature, "below_length_or_member_threshold")
                )
            continue
        grouped.append(feature)
    grouped.sort(key=_length, reverse=True)
    return grouped, {"input_count": len(usable), "rejected": rejected}


def _intake_rejection(feature, reason_kind):
    resolved = resolve_dip_source(feature)
    if reason_kind == "no_usable_dip":
        reason = f"no_usable_dip:{resolved['dip_src']}"
    else:
        reason = reason_kind
    return {
        "feature_id": str(getattr(feature, "id", "")),
        "reason": reason,
        "dip_src": resolved["dip_src"],
        "dip_status": resolved["status"],
        "stage": "intake",
    }


def _count_reasons(items):
    counts = {}
    for item in items:
        reason = item.get("reason") or "unknown"
        counts[reason] = counts.get(reason, 0) + 1
    return counts


def _components(features):
    union_find = _UnionFind(len(features))
    buckets = {}
    for index, feature in enumerate(features):
        for key in _endpoint_keys(feature):
            buckets.setdefault(key, []).append(index)

    compared = set()
    for index, feature in enumerate(features):
        candidates = []
        for key in _endpoint_keys(feature):
            ix, iy, iz = key
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for dz in (-1, 0, 1):
                        candidates.extend(buckets.get((ix + dx, iy + dy, iz + dz), ()))
        for other in candidates:
            if other <= index:
                continue
            pair = (index, other)
            if pair in compared:
                continue
            compared.add(pair)
            if _should_join(feature, features[other]):
                union_find.union(index, other)

    groups = {}
    for index in range(len(features)):
        groups.setdefault(union_find.find(index), []).append(index)
    return groups.values()


def _should_join(first, second):
    if (first.layer or "") != (second.layer or ""):
        return False
    return _endpoints_coincide(first, second)


def _endpoints_coincide(first, second):
    first_ends = (_points(first)[0], _points(first)[-1])
    second_ends = (_points(second)[0], _points(second)[-1])
    limit = _COINCIDENT_ENDPOINT_M
    return any(
        _distance(start, end) <= limit
        for start in first_ends
        for end in second_ends
    )


def _group_feature(members, feature_class):
    if len(members) == 1:
        return members[0] if _modelable(members[0]) else None

    seed = max(members, key=_length)
    points = _ordered_points(members)
    if len(points) < 2:
        return None

    attributes = dict(seed.attributes or {})
    for key in ("nx", "ny", "nz", "normal"):
        attributes.pop(key, None)
    attributes.update(analyze_fault_orientation(points))
    attributes["grouped_trace_count"] = len(members)
    attributes["length_3d"] = sum(_length(member) for member in members)
    if attributes.get("orientation_status") == "computed_unvalidated":
        normal = plane_normal(attributes["dip"], attributes["dip_direction"])
        attributes["nx"], attributes["ny"], attributes["nz"] = normal
    elif not _has_field_plane(attributes):
        return None

    geometry = {
        "type": "POLYLINE",
        "points": points,
        "z_source": (seed.geometry or {}).get("z_source", "vertex_coordinate"),
    }
    common = {
        "layer": seed.layer,
        "source_file": seed.source_file,
        "geometry": geometry,
        "attributes": attributes,
        "relations": list(seed.relations or []),
        "spatial_reference": seed.spatial_reference,
    }
    if feature_class is Contact:
        feature = Contact(
            contact_id=seed.id,
            geological_context=getattr(seed, "geological_context", None),
            **common,
        )
    else:
        feature = Fault(fault_id=seed.id, **common)
    apply_dip_source_attributes(feature)
    return feature


def _ordered_points(members):
    """Walk segments that share ends so the merged string follows the chain."""
    unused = set(range(len(members)))
    start = max(unused, key=lambda index: _length(members[index]))
    unused.remove(start)
    chain = [[float(value) for value in point] for point in _points(members[start])]
    progressed = True
    while unused and progressed:
        progressed = False
        for index in list(unused):
            attached = _attach_segment(chain, _points(members[index]))
            if attached is None:
                continue
            chain = attached
            unused.remove(index)
            progressed = True
            break
    for index in unused:
        for point in _points(members[index]):
            chain.append([float(value) for value in point])
    return chain


def _attach_segment(chain, points):
    segment = [[float(value) for value in point] for point in points]
    if _distance(segment[0], chain[-1]) <= _COINCIDENT_ENDPOINT_M:
        return chain + segment[1:]
    if _distance(segment[-1], chain[-1]) <= _COINCIDENT_ENDPOINT_M:
        return chain + list(reversed(segment[:-1]))
    if _distance(segment[-1], chain[0]) <= _COINCIDENT_ENDPOINT_M:
        return segment[:-1] + chain
    if _distance(segment[0], chain[0]) <= _COINCIDENT_ENDPOINT_M:
        return list(reversed(segment[1:])) + chain
    return None


def _keep_group(members, feature):
    if not _modelable(feature):
        return False
    if len(members) >= _MIN_GROUP_MEMBERS:
        return True
    return _length(feature) >= _MIN_GROUP_LENGTH_M


def _modelable(feature):
    apply_dip_source_attributes(feature)
    if not has_usable_dip(feature):
        return False
    attributes = feature.attributes or {}
    if _has_field_plane(attributes):
        return True
    if attributes.get("orientation_status") == "computed_unvalidated":
        return _is_number(attributes.get("dip")) and _is_number(attributes.get("dip_direction"))
    return all(_is_number(attributes.get(key)) for key in ("nx", "ny", "nz")) and _is_number(
        attributes.get("dip")
    )


def _has_field_plane(attributes):
    return _is_number(attributes.get("datamine_dip")) and _is_number(
        attributes.get("datamine_strike")
    )


def _endpoint_keys(feature):
    points = _points(feature)
    keys = set()
    for point in (points[0], points[-1]):
        keys.add(
            (
                math.floor(point[0] / _COINCIDENT_ENDPOINT_M),
                math.floor(point[1] / _COINCIDENT_ENDPOINT_M),
                math.floor(point[2] / _COINCIDENT_ENDPOINT_M),
            )
        )
    return keys


def _points(feature):
    geometry = getattr(feature, "geometry", None) or {}
    points = geometry.get("points") if isinstance(geometry, dict) else None
    if points:
        return points
    return list(getattr(feature, "points", []) or [])


def _length(feature):
    attributes = feature.attributes or {}
    value = attributes.get("length_3d")
    if _is_number(value) and value >= 0:
        return float(value)
    return _path_length(_points(feature))


def _path_length(points):
    total = 0.0
    for start, end in zip(points, points[1:]):
        total += _distance(start, end)
    return total


def _distance(first, second):
    return math.dist(
        (float(first[0]), float(first[1]), float(first[2])),
        (float(second[0]), float(second[1]), float(second[2])),
    )


def _is_number(value):
    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and math.isfinite(value)
    )
