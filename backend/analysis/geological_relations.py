from collections import defaultdict
from itertools import product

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


def generate_fault_contact_candidates(faults, contacts):
    fault_by_id = {fault.id: fault for fault in faults}
    contact_by_id = {contact.id: contact for contact in contacts}
    candidates = []
    for fault, contact in product(faults, contacts):
        require_shared_spatial_reference(fault, contact)
        point_metrics = measure_point_clouds(
            fault.points,
            contact.points,
        )
        intersection_metrics = measure_polyline_intersection(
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
