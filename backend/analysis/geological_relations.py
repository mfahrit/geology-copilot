from collections import defaultdict
import math

from backend.analysis.fault_correlation import (
    PRIORITY_LEAVE_TO_GEOLOGIST,
    evaluate_continuation_evidence,
    priority_rank,
)
from backend.analysis.spatial_metrics import (
    centroid,
    measure_point_clouds,
    measure_polyline_intersection,
    plane_normal,
    require_shared_spatial_reference,
)

_INTERSECTION_DISTANCE_M = 0.5
_PROXIMITY_DISTANCE_M = 10.0
_OFFSET_TOUCH_DISTANCE_M = 2.0
_OFFSET_SIDE_THRESHOLD_M = 0.5
_MAX_INTERACTION_DIST_M = 50.0

_GEOMETRIC_RELATION_RANK = {
    "intersection": 0,
    "termination": 0,
    "proximity": 1,
    "distant": 2,
}


def geometric_relation_rank(geometric_relation):
    """Return deterministic sort rank for fault-contact geometric relations."""
    return _GEOMETRIC_RELATION_RANK.get(geometric_relation, 2)


def _classify_geometric_relation(intersection_metrics, priority_tier):
    min_dist = intersection_metrics["min_segment_distance_3d_m"]
    if min_dist <= _INTERSECTION_DISTANCE_M:
        endpoint_touch = (
            intersection_metrics["first_endpoint_distance_m"]
            <= _INTERSECTION_DISTANCE_M
            or intersection_metrics["second_endpoint_distance_m"]
            <= _INTERSECTION_DISTANCE_M
        )
        return "termination" if endpoint_touch else "intersection"
    if (
        min_dist <= _PROXIMITY_DISTANCE_M
        or priority_tier != PRIORITY_LEAVE_TO_GEOLOGIST
    ):
        return "proximity"
    return "distant"


def _annotate_possible_offsets(candidates, fault_by_id, contact_by_id):
    touching_by_fault = defaultdict(list)
    for candidate in candidates:
        min_dist = candidate["geometry_evidence"]["min_segment_distance_3d_m"]
        if min_dist > _OFFSET_TOUCH_DISTANCE_M:
            continue
        fault = fault_by_id[candidate["fault_id"]]
        if fault.attributes.get("orientation_status") != "computed_unvalidated":
            continue
        contact = contact_by_id[candidate["contact_id"]]
        normal = plane_normal(
            fault.attributes["dip"],
            fault.attributes["dip_direction"],
        )
        fault_center = centroid(fault.points)
        contact_center = centroid(contact.points)
        signed_offset = sum(
            (contact_center[axis] - fault_center[axis]) * normal[axis]
            for axis in range(3)
        )
        touching_by_fault[fault.id].append((candidate, signed_offset))

    for entries in touching_by_fault.values():
        positive = [
            item for item in entries if item[1] >= _OFFSET_SIDE_THRESHOLD_M
        ]
        negative = [
            item for item in entries if item[1] <= -_OFFSET_SIDE_THRESHOLD_M
        ]
        if not positive or not negative:
            continue
        involved_ids = sorted(
            candidate["contact_id"] for candidate, _ in entries
        )
        for candidate, signed_offset in entries:
            other_contacts = [
                cid for cid in involved_ids if cid != candidate["contact_id"]
            ]
            candidate["possible_offset_candidate"] = True
            candidate["offset_evidence"] = {
                "paired_contact_ids": other_contacts,
                "signed_plane_offset_m": round(signed_offset, 4),
            }


def _bounds(points):
    min_x = min_y = min_z = math.inf
    max_x = max_y = max_z = -math.inf
    for east, north, elevation in points:
        min_x = min(min_x, east)
        min_y = min(min_y, north)
        min_z = min(min_z, elevation)
        max_x = max(max_x, east)
        max_y = max(max_y, north)
        max_z = max(max_z, elevation)
    return (min_x, min_y, min_z, max_x, max_y, max_z)


def _bounds_distance(first, second):
    gap = 0.0
    for axis in range(3):
        separation = max(
            0.0,
            first[axis] - second[axis + 3],
            second[axis] - first[axis + 3],
        )
        gap += separation * separation
    return math.sqrt(gap)


def _cell_keys(bounds, pad):
    cell = _MAX_INTERACTION_DIST_M
    limits = []
    for axis in range(3):
        limits.append(math.floor((bounds[axis] - pad) / cell))
        limits.append(math.floor((bounds[axis + 3] + pad) / cell))
    for east in range(limits[0], limits[1] + 1):
        for north in range(limits[2], limits[3] + 1):
            for elevation in range(limits[4], limits[5] + 1):
                yield (east, north, elevation)


def _nearby_fault_contacts(faults, contacts):
    """Yield pairs whose expanded 3D boxes meet within the interaction distance.

    Contact boxes are stored in a 50 m grid. Each fault looks up only the cells
    its own box reaches after the same padding, so the N × M pair list is never
    built.
    """
    cell = _MAX_INTERACTION_DIST_M
    buckets = defaultdict(list)
    contact_bounds = []
    for index, contact in enumerate(contacts):
        bounds = _bounds(contact.points)
        contact_bounds.append(bounds)
        for key in _cell_keys(bounds, pad=0.0):
            buckets[key].append(index)

    for fault in faults:
        bounds = _bounds(fault.points)
        seen = set()
        for key in _cell_keys(bounds, pad=cell):
            for index in buckets.get(key, ()):
                if index in seen:
                    continue
                seen.add(index)
                if _bounds_distance(bounds, contact_bounds[index]) <= cell:
                    yield fault, contacts[index]


def _require_one_spatial_reference(faults, contacts):
    anchor = faults[0]
    for feature in faults:
        require_shared_spatial_reference(anchor, feature)
    for feature in contacts:
        require_shared_spatial_reference(anchor, feature)


def generate_fault_contact_candidates(faults, contacts):
    if not faults or not contacts:
        return []
    _require_one_spatial_reference(faults, contacts)
    fault_by_id = {fault.id: fault for fault in faults}
    contact_by_id = {contact.id: contact for contact in contacts}
    candidates = []
    for fault, contact in _nearby_fault_contacts(faults, contacts):
        intersection_metrics = measure_polyline_intersection(
            fault.points,
            contact.points,
        )
        if intersection_metrics["min_segment_distance_3d_m"] > _MAX_INTERACTION_DIST_M:
            continue
        point_metrics = measure_point_clouds(
            fault.points,
            contact.points,
        )
        geometry_evidence = {
            **point_metrics,
            **intersection_metrics,
        }
        continuation_evidence = evaluate_continuation_evidence(
            fault,
            contact,
            geometry_evidence,
        )
        priority_tier = continuation_evidence["priority_tier"]
        geometric_relation = _classify_geometric_relation(
            intersection_metrics,
            priority_tier,
        )
        candidates.append(
            {
                "fault_id": fault.id,
                "contact_id": contact.id,
                "geometry_evidence": geometry_evidence,
                "continuation_evidence": continuation_evidence,
                "priority_tier": priority_tier,
                "geometric_relation": geometric_relation,
                "possible_offset_candidate": False,
                "offset_evidence": None,
                "contact_context_status": contact.geological_context.get(
                    "interpretation_status",
                    "unclassified",
                ),
                "review_status": "review_required",
                "relationship_type": "unclassified",
                "automatic_relation": False,
            }
        )

    _annotate_possible_offsets(candidates, fault_by_id, contact_by_id)
    return sorted(
        candidates,
        key=lambda candidate: (
            priority_rank(candidate["priority_tier"]),
            geometric_relation_rank(candidate["geometric_relation"]),
            candidate["fault_id"],
            candidate["contact_id"],
        ),
    )
