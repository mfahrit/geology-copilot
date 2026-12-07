"""Build and persist gallery-level representative fault/contact strings."""

from __future__ import annotations

import math

from backend.analysis.enrichment import enrich_feature
from backend.database.database import (
    list_level_sets,
    load_level_set_members,
    save_level_set,
)
from backend.modeling.level_association import (
    _AUTO_DISTANCE_M,
    _attitude,
    _endpoint_distance,
    _polyline_length,
    _stitch_members,
    associate_faults,
)
from backend.models.contact import Contact
from backend.models.fault import Fault


def level_set_id(kind, z_center, tolerance_m):
    """Stable id so re-saving the same gallery window replaces the set."""
    return (
        f"{kind}_z{int(round(float(z_center) * 100))}"
        f"_t{int(round(float(tolerance_m) * 100))}"
    )


def build_representatives(features, scale_profile=None):
    """Materialize AUTO_MERGED chains plus unpaired traces as polylines.

    Returns a list of member dicts ready for ``save_level_set``.
    Features without usable attitude are skipped (same rule as correlation).
    """
    usable = [
        feature
        for feature in features
        if len(getattr(feature, "points", ()) or ()) >= 2
        and _attitude(feature) is not None
    ]
    if not usable:
        return []

    parent = list(range(len(usable)))

    def find(index):
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    def union(left, right):
        left, right = find(left), find(right)
        if left != right:
            parent[right] = left

    join_limit = _AUTO_DISTANCE_M
    if isinstance(scale_profile, dict) and scale_profile.get("custom"):
        join_limit = float(scale_profile["nearest"])

    index_by_id = {feature.id: index for index, feature in enumerate(usable)}
    for candidate in associate_faults(
        usable,
        scale_profile=scale_profile,
        same_level_only=True,
    ):
        if candidate.get("relation_status") != "AUTO_MERGED":
            continue
        left = index_by_id.get(candidate.get("fault_a"))
        right = index_by_id.get(candidate.get("fault_b"))
        if left is None or right is None:
            continue
        union(left, right)

    groups = {}
    for index, feature in enumerate(usable):
        groups.setdefault(find(index), []).append(feature)

    members = []
    for members_in_group in sorted(
        groups.values(),
        key=lambda group: min(item.id for item in group),
    ):
        chains = _stitch_members(members_in_group, join_limit)
        # AUTO_MERGED groups must stay one representative even when vertex
        # order puts the strike tip in the middle of the polyline.
        if len(members_in_group) > 1 and len(chains) != 1:
            chains = [_force_stitch_group(members_in_group)]
        for used, points in chains:
            seed = max(used, key=_polyline_length)
            attributes = dict(seed.attributes or {})
            attributes["representative"] = True
            attributes["source_feature_ids"] = [item.id for item in used]
            attributes["grouped_trace_count"] = len(used)
            members.append(
                {
                    "member_id": f"R_{seed.id}",
                    "source_feature_ids": [item.id for item in used],
                    "geometry": {
                        "type": "POLYLINE",
                        "points": [list(point) for point in points],
                    },
                    "attributes": attributes,
                    "layer": seed.layer or "0",
                }
            )
    for index, member in enumerate(members, start=1):
        seed_id = member["source_feature_ids"][0]
        member["member_id"] = f"R{index:03d}_{seed_id}"
    return members


def _force_stitch_group(members):
    """Join an AUTO_MERGED group by nearest open ends without a distance cap."""
    from backend.modeling.level_association import _attach_open_string, _copy_points

    remaining = sorted(members, key=_polyline_length, reverse=True)
    seed = remaining.pop(0)
    chain = _copy_points(seed)
    used = [seed]
    while remaining:
        best_index = 0
        best_chain = None
        best_gap = math.inf
        for index, member in enumerate(remaining):
            gap = _endpoint_distance(
                type("Pts", (), {"points": chain})(),
                member,
            )
            attached = _attach_open_string(chain, _copy_points(member), math.inf)
            if attached is None:
                continue
            if gap < best_gap:
                best_gap = gap
                best_index = index
                best_chain = attached
        if best_chain is None:
            break
        chain = best_chain
        used.append(remaining.pop(best_index))
    return used, chain


def members_to_features(members, kind="fault"):
    """Rebuild Fault/Contact objects from saved representative members."""
    features = []
    for member in members:
        geometry = member["geometry"]
        attributes = dict(member.get("attributes") or {})
        set_id = member.get("set_id")
        if set_id:
            attributes["level_set_id"] = str(set_id)
        attributes["representative"] = True
        feature_id = member["member_id"]
        layer = member.get("layer") or "0"
        source_file = f"level_set:{member.get('set_id', 'unknown')}"
        if kind == "contact":
            feature = Contact(
                contact_id=feature_id,
                layer=layer,
                source_file=source_file,
                geometry=geometry,
                attributes=attributes,
            )
        else:
            feature = Fault(
                fault_id=feature_id,
                layer=layer,
                source_file=source_file,
                geometry=geometry,
                attributes=attributes,
            )
        if _attitude(feature) is None:
            feature = enrich_feature(feature)
            attrs = feature.attributes or {}
            if set_id:
                attrs["level_set_id"] = str(set_id)
            attrs["representative"] = True
        features.append(feature)
    return features


def save_representatives_for_window(
    features,
    *,
    kind,
    z_center,
    tolerance_m,
    scale_profile,
    note="",
    database_path=None,
):
    """Build representatives in the elevation window and persist them."""
    if z_center is None:
        raise ValueError("z_center is required to save a level set.")
    if (
        isinstance(tolerance_m, bool)
        or not isinstance(tolerance_m, (int, float))
        or not math.isfinite(tolerance_m)
        or tolerance_m < 0
    ):
        raise ValueError("tolerance_m must be a non-negative number.")
    profile_label = (
        scale_profile
        if isinstance(scale_profile, str)
        else "custom"
    )
    windowed = [
        feature
        for feature in features
        if _in_z_window(feature, float(z_center), float(tolerance_m))
    ]
    enriched = [
        enrich_feature(feature) if _attitude(feature) is None else feature
        for feature in windowed
    ]
    members = build_representatives(enriched, scale_profile=scale_profile)
    set_id = level_set_id(kind, z_center, tolerance_m)
    # Prefix member ids with set tag for uniqueness across levels
    z_tag = int(round(float(z_center)))
    for index, member in enumerate(members, start=1):
        member["member_id"] = f"LS{z_tag}_{kind[0].upper()}{index:03d}"
    saved = save_level_set(
        set_id=set_id,
        kind=kind,
        z_center=float(z_center),
        tolerance_m=float(tolerance_m),
        scale_profile=profile_label,
        members=members,
        note=note,
        database_path=database_path,
    )
    return {**saved, "members": members}


def load_representative_features(set_ids, database_path=None):
    """Load saved members as Fault/Contact features for PRO correlation."""
    payload = load_level_set_members(set_ids, database_path=database_path)
    by_set = {item["set_id"]: item for item in payload["sets"]}
    faults = []
    contacts = []
    for member in payload["members"]:
        meta = by_set[member["set_id"]]
        kind = meta["kind"]
        feature_list = members_to_features([member], kind=kind)
        if kind == "contact":
            contacts.extend(feature_list)
        else:
            faults.extend(feature_list)
    return {
        "sets": payload["sets"],
        "faults": faults,
        "contacts": contacts,
        "member_count": len(payload["members"]),
    }


def list_saved_level_sets(database_path=None):
    return list_level_sets(database_path=database_path)


def cross_level_reps_guidance(*, saved_sets, level_set_ids):
    """Return warning strings when cross-level PRO cannot run yet.

    Empty saved sets or an empty selection should guide the user to
    ``same_level_only`` → ``level-set/save`` before ``cross_level_reps``.
    """
    warnings = []
    if not saved_sets:
        warnings.append(
            "Kayıtlı kat seti yok. Önce aynı katta korelasyon (same_level_only) "
            "çalıştırıp level-set/save ile temsilci set kaydedin; sonra en az "
            "iki set seçerek katlar arası PRO (cross_level_reps) çalıştırın. "
            "Üretilen adaylar inceleme önceliğidir; jeolog onayı olmadan kesin ilişki değildir."
        )
        return warnings
    if not isinstance(level_set_ids, list) or not level_set_ids:
        warnings.append(
            "Katlar arası PRO için en az iki kayıtlı level_set seçin. "
            "Aday sonuçlar inceleme önceliğidir; onaylanmadan kesin sayılmaz."
        )
    return warnings


def _feature_id(feature):
    return feature["id"] if isinstance(feature, dict) else feature.id


def _feature_attributes(feature):
    if isinstance(feature, dict):
        return feature.get("attributes") or {}
    return feature.attributes or {}


def _source_fault_count(feature):
    attributes = _feature_attributes(feature)
    sources = attributes.get("source_feature_ids")
    if isinstance(sources, list) and sources:
        return len(sources)
    grouped = attributes.get("grouped_trace_count")
    if isinstance(grouped, (int, float)) and not isinstance(grouped, bool) and grouped >= 1:
        return int(grouped)
    return 1


def multilevel_merged_feature_ids(features, candidates, min_source_faults=3):
    """IDs in cross-level PRO components with enough merged source faults.

    Singletons that only touch one other singleton are dropped when the total
    source-fault count of the component is below ``min_source_faults``.
    """
    if (
        isinstance(min_source_faults, bool)
        or not isinstance(min_source_faults, (int, float))
        or int(min_source_faults) < 2
    ):
        raise ValueError("min_source_faults must be an integer >= 2.")
    min_source_faults = int(min_source_faults)
    by_id = {_feature_id(feature): feature for feature in features or []}
    parent = {}

    def find(item):
        parent.setdefault(item, item)
        while parent[item] != item:
            parent[item] = parent[parent[item]]
            item = parent[item]
        return item

    def union(left, right):
        a, b = find(left), find(right)
        if a != b:
            parent[b] = a

    for candidate in candidates or []:
        if not isinstance(candidate, dict):
            continue
        evidence = candidate.get("continuation_evidence") or {}
        stage = evidence.get("level_stage")
        if not stage or stage == "same_level":
            continue
        members = [
            candidate.get("fault_a"),
            candidate.get("fault_b"),
            *(candidate.get("chain_member_ids") or ()),
        ]
        members = [item for item in members if isinstance(item, str) and item]
        if len(members) < 2:
            continue
        for other in members[1:]:
            union(members[0], other)

    groups = {}
    for item in parent:
        groups.setdefault(find(item), set()).add(item)

    kept = set()
    for members in groups.values():
        if len(members) < 2:
            continue
        source_total = sum(
            _source_fault_count(by_id[item]) if item in by_id else 1
            for item in members
        )
        if source_total < min_source_faults:
            continue
        kept.update(members)
    return kept


def _in_z_window(feature, elevation, tolerance):
    points = getattr(feature, "points", None) or ()
    if not points:
        return False
    elevations = [point[2] for point in points]
    return max(elevations) >= elevation - tolerance and min(elevations) <= elevation + tolerance
