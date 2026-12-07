"""Export fault traces as Datamine Studio RM Model Faults pre-data.

Produces a zip with:
* ``model_faults_traces.csv`` — string points with FAULTID / DIP / DIPDIRN
* ``model_faults_relations.csv`` — candidate Starts/Stops (never definitive)
* ``README_MODEL_FAULTS.txt`` — import steps for Studio RM

Model Faults builds wireframes by extruding attributed traces. This module
only prepares that input; it does not invent geological age or throw.
"""

from __future__ import annotations

import csv
import io
import math
import zipfile

from backend.analysis.enrichment import enrich_feature
from backend.modeling.dip_source import resolve_dip_source
from backend.modeling.fault_optimizer import optimize_faults
from backend.modeling.level_association import (
    _attitude,
    associate_faults,
    limits_from_payload,
)
from backend.models.fault import Fault

TRACES_CSV_NAME = "model_faults_traces.csv"
RELATIONS_CSV_NAME = "model_faults_relations.csv"
README_NAME = "README_MODEL_FAULTS.txt"

TRACE_COLUMNS = (
    "XP",
    "YP",
    "ZP",
    "PTN",
    "PVALUE",
    "FAULTID",
    "TRACEID",
    "DIP",
    "DIPDIRN",
    "DIP_SRC",
    "GRP_SRC",
    "LAYER",
    "STATUS",
    "EXPORT_ROLE",
)

RELATION_COLUMNS = (
    "YOUNGER",
    "OLDER",
    "STARTS_ON",
    "STOPS_ON",
    "STATUS",
    "EXPORT_ROLE",
    "RELATION_KIND",
    "PRIORITY",
    "NOTE",
)

ROLE_PREPARED = "PREPARED"
ROLE_HOLD_DIP = "HOLD_DIP"
ROLE_CANDIDATE_RELATION = "CANDIDATE_RELATION"

_README = """Datamine Studio RM — Model Faults ön verisi
==========================================

Bu paket Geology Copilot tarafından üretildi. Amaç: ham DXF fay izlerini
Studio RM Model Faults (Geology > Surfaces > Faults / model-faults / mfa)
için attributed string ön verisine çevirmek.

Ayrım (önemli)
--------------
* model_faults_traces.csv = HAZIR İZ ön verisi
  EXPORT_ROLE=PREPARED → DIP_SRC FIELD veya PCA (STATUS=READY).
  EXPORT_ROLE=HOLD_DIP → eğim yok / PLAN_STRIKE; dik dip uydurulmaz.
  GRP_SRC=AUTO_MERGED → aynı kat uç birleşmesi (0.1 m) temsilcisi.
  GRP_SRC=CANDIDATE → kotlar arası devam ADAYI; jeolog onayı olmadan kesin değil.
* model_faults_relations.csv = incelenmemiş ADAY Starts/Stops
  EXPORT_ROLE=CANDIDATE_RELATION (onaysız) veya APPROVED_* (inceleme accept).
  RELATION_KIND: CONTINUATION | TRUNCATION | TERMINATION (sistem önerisi /
  jeolog düzeltmesi). Yaş, atım veya kesin kesme yazılmaz.

1) model_faults_traces.csv
   - Text Importer veya Data Converter ile STRING olarak içe aktarın.
   - Sistem alanları: XP, YP, ZP, PTN, PVALUE
   - Aynı PVALUE = bir iz (trace). Aynı FAULTID = bir fay sheet adayı.
   - DIP / DIPDIRN boşsa Model Faults tek izde varsayılan 90° kullanabilir;
     DIP_SRC=NONE / HOLD_DIP izlerde eğimi panelde gözden geçirin.
   - DIP_SRC: FIELD = saha etiketi, PCA = birleşmiş/hesaplanan düzlem,
     PLAN_STRIKE = yalnız gidiş, NONE = yok.
   - GRP_SRC: SINGLE | AUTO_MERGED | CANDIDATE
   - STATUS: READY (dip var) | NEEDS_DIP

2) Model Faults içinde
   - Fault traces object olarak bu string'i seçin.
   - FAULTID ile izleri faylara gruplayın (gerekirse Field Mapping).
   - DIP / DIPDIRN kolonlarını map edin.
   - Starts on / Stops on ilişkilerini panelde tanımlayın; relations CSV
     yalnız aday listedir.

3) model_faults_relations.csv
   - Yalnızca ADAY kesme/sonlanma listesidir; yaş veya kesin ilişki değildir.
   - Kısa iz "younger" vekilidir (optimize_faults). RM'de elle uygulayın.

Not: Bu çıktı litoloji/tenör modeli değildir. Atım uydurulmaz.
"""


def build_model_faults_export(
    features,
    *,
    scale_profile=None,
    elevation=None,
    tolerance=None,
    group_cross_level=True,
):
    """Build Model Faults CSV package from project features.

    ``features`` may be Fault objects or project-data dicts. Only Fault
    geometries with at least two points are exported. Optional ``elevation``
    + ``tolerance`` restrict to a Z window.
    """
    profile = limits_from_payload(
        {"scale_profile": scale_profile} if isinstance(scale_profile, str) else {}
    )
    if isinstance(scale_profile, dict):
        profile = scale_profile

    faults = _load_faults(features)
    total_faults = len(faults)
    if elevation is not None:
        if (
            isinstance(tolerance, bool)
            or not isinstance(tolerance, (int, float))
            or not math.isfinite(tolerance)
            or tolerance < 0
        ):
            raise ValueError("tolerance must be a non-negative finite number.")
        z0 = float(elevation)
        tol = float(tolerance)
        faults = [fault for fault in faults if _in_z_window(fault, z0, tol)]

    if not faults:
        if total_faults == 0:
            raise ValueError(
                "Model Faults export için fay izi yok. "
                "Önce fay DXF yükleyin veya fay temsilci setlerini PRO sonrası sahnede tutun."
            )
        raise ValueError(
            "Hedef kot penceresinde fay izi yok "
            f"(Z={float(elevation):.1f} ±{float(tolerance):.1f} m; "
            f"projede {total_faults} fay var). "
            "Kot alanını temizleyip (Tümü) yeniden deneyin veya kotu set Z'sine kaydırın."
        )

    prepared = []
    for fault in faults:
        if _attitude(fault) is None:
            fault = enrich_feature(fault)
        prepared.append(fault)

    fault_id_map, group_source = _assign_fault_ids(
        prepared,
        scale_profile=profile,
        group_cross_level=group_cross_level,
    )
    trace_rows, trace_stats = _trace_rows(prepared, fault_id_map, group_source)
    relation_rows = _relation_rows(prepared, fault_id_map)

    return {
        "traces_csv": _csv_bytes(TRACE_COLUMNS, trace_rows),
        "relations_csv": _csv_bytes(RELATION_COLUMNS, relation_rows),
        "readme": _README.encode("utf-8"),
        "traces_name": TRACES_CSV_NAME,
        "relations_name": RELATIONS_CSV_NAME,
        "readme_name": README_NAME,
        "counts": {
            "fault_count": len(prepared),
            "trace_count": trace_stats["trace_count"],
            "point_count": len(trace_rows),
            "fault_id_count": len(set(fault_id_map.values())),
            "ready_dip_count": trace_stats["ready_dip_count"],
            "needs_dip_count": trace_stats["needs_dip_count"],
            "relation_count": len(relation_rows),
        },
    }


def pack_model_faults_zip(export):
    """Pack traces, relations, and readme into one zip archive."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(export["traces_name"], export["traces_csv"])
        archive.writestr(export["relations_name"], export["relations_csv"])
        archive.writestr(export["readme_name"], export["readme"])
    return buffer.getvalue()


def _load_faults(features):
    faults = []
    for feature in features or []:
        if isinstance(feature, Fault):
            if len(feature.points) >= 2:
                faults.append(feature)
            continue
        if not isinstance(feature, dict):
            # Contacts / other model objects are ignored; only Fault + dicts.
            continue
        if feature.get("type") != "Fault":
            continue
        geometry = feature.get("geometry") or {"points": []}
        points = geometry.get("points") or []
        if len(points) < 2:
            continue
        faults.append(
            Fault(
                fault_id=feature.get("id"),
                layer=feature.get("layer") or "",
                source_file=feature.get("source_file") or "project",
                geometry=geometry,
                attributes=feature.get("attributes") or {},
                relations=feature.get("relations") or [],
                spatial_reference=feature.get("spatial_reference"),
            )
        )
    return faults


def _assign_fault_ids(faults, *, scale_profile, group_cross_level):
    """Union-find FAULTID: AUTO_MERGED always; cross-level only if requested."""
    parent = {fault.id: fault.id for fault in faults}
    source = {fault.id: "SINGLE" for fault in faults}

    def find(item_id):
        while parent[item_id] != item_id:
            parent[item_id] = parent[parent[item_id]]
            item_id = parent[item_id]
        return item_id

    def union(left_id, right_id, reason):
        left, right = find(left_id), find(right_id)
        if left == right:
            return
        # Prefer lexicographically smaller root so FAULTID is stable.
        root, child = (left, right) if left <= right else (right, left)
        parent[child] = root
        for item_id in (left_id, right_id, root, child):
            if source.get(item_id) == "SINGLE" or reason == "AUTO_MERGED":
                source[item_id] = reason
            elif source.get(item_id) != "AUTO_MERGED":
                source[item_id] = reason

    candidates = associate_faults(faults, scale_profile=scale_profile)
    for candidate in candidates:
        left = candidate.get("fault_a")
        right = candidate.get("fault_b")
        if left not in parent or right not in parent:
            continue
        status = candidate.get("relation_status")
        if status == "AUTO_MERGED":
            union(left, right, "AUTO_MERGED")
        elif group_cross_level and status == "REVIEW":
            # Cross-level / step-level continuation candidates share FAULTID
            # but stay marked CANDIDATE for the geologist.
            union(left, right, "CANDIDATE")

    roots = {fault.id: find(fault.id) for fault in faults}
    # Compact FAULTID labels FG001… while keeping TRACEID = original id.
    ordered_roots = sorted(set(roots.values()))
    label = {root: f"FG{index:03d}" for index, root in enumerate(ordered_roots, start=1)}
    fault_id_map = {fault.id: label[roots[fault.id]] for fault in faults}
    group_source = {}
    for fault in faults:
        root = roots[fault.id]
        members = [item_id for item_id, item_root in roots.items() if item_root == root]
        if len(members) == 1:
            group_source[fault.id] = "SINGLE"
        else:
            # Prefer AUTO_MERGED if any edge in the component used it.
            reasons = {source[item_id] for item_id in members}
            group_source[fault.id] = (
                "AUTO_MERGED" if "AUTO_MERGED" in reasons else "CANDIDATE"
            )
    return fault_id_map, group_source


def _trace_rows(faults, fault_id_map, group_source):
    rows = []
    ready = 0
    needs = 0
    for pvalue, fault in enumerate(faults, start=1):
        dip, dip_dirn, dip_src, status = _dip_fields(fault)
        if status == "READY":
            ready += 1
        else:
            needs += 1
        export_role = (
            ROLE_PREPARED
            if status == "READY" and dip_src in ("FIELD", "PCA")
            else ROLE_HOLD_DIP
        )
        for ptn, point in enumerate(fault.points, start=1):
            rows.append(
                {
                    "XP": _fmt_num(point[0]),
                    "YP": _fmt_num(point[1]),
                    "ZP": _fmt_num(point[2]),
                    "PTN": str(ptn),
                    "PVALUE": str(pvalue),
                    "FAULTID": fault_id_map[fault.id],
                    "TRACEID": str(fault.id),
                    "DIP": dip,
                    "DIPDIRN": dip_dirn,
                    "DIP_SRC": dip_src,
                    "GRP_SRC": group_source[fault.id],
                    "LAYER": str(fault.layer or ""),
                    "STATUS": status,
                    "EXPORT_ROLE": export_role,
                }
            )
    return rows, {
        "trace_count": len(faults),
        "ready_dip_count": ready,
        "needs_dip_count": needs,
    }


def _dip_fields(fault):
    resolved = resolve_dip_source(fault)
    dip_src = resolved["dip_src"]
    status = resolved["status"]
    if status != "READY":
        return "", "", dip_src, status
    return (
        _fmt_num(resolved["dip"]),
        _fmt_num(resolved["dip_direction"]),
        dip_src,
        status,
    )


def _relation_rows(faults, fault_id_map):
    """Candidate Starts/Stops from length-proxy overprinting; not geological age."""
    if len(faults) < 2:
        return []
    try:
        result = optimize_faults(faults)
    except ValueError:
        return []
    rows = []
    for item in result.get("overprinting") or []:
        younger = item.get("younger_fault")
        older = item.get("older_fault")
        if younger not in fault_id_map or older not in fault_id_map:
            continue
        rows.append(
            {
                "YOUNGER": fault_id_map[younger],
                "OLDER": fault_id_map[older],
                "STARTS_ON": "",
                "STOPS_ON": fault_id_map[older],
                "STATUS": "CANDIDATE",
                "EXPORT_ROLE": ROLE_CANDIDATE_RELATION,
                "RELATION_KIND": str(item.get("relation_kind") or "TRUNCATION"),
                "PRIORITY": str(item.get("priority_tier") or ""),
                "NOTE": (
                    "CANDIDATE_RELATION: length-proxy Starts/Stops adayı; "
                    "RELATION_KIND sistem önerisidir; jeolog onayı olmadan "
                    "kesin kesme/yaş/atım değildir"
                ),
            }
        )
    return rows


def _csv_bytes(columns, rows):
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=columns, lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({column: row.get(column, "") for column in columns})
    return buffer.getvalue().encode("utf-8")


def _fmt_num(value):
    number = float(value)
    if not math.isfinite(number):
        return ""
    if number.is_integer():
        return str(int(number))
    return f"{number:.6f}".rstrip("0").rstrip(".")


def _in_z_window(fault, elevation, tolerance):
    zs = [float(point[2]) for point in fault.points]
    return max(zs) >= elevation - tolerance and min(zs) <= elevation + tolerance
