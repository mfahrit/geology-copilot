import hashlib
import json
import math
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from backend import config
from backend.analysis.fault_correlation import priority_rank
from backend.analysis.geological_relations import geometric_relation_rank
from backend.modeling.level_card import apply_ore_reading
from backend.models.contact import Contact


_SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS features (
        id TEXT PRIMARY KEY,
        feature_type TEXT NOT NULL,
        layer TEXT NOT NULL,
        source_file TEXT NOT NULL,
        vertex_count INTEGER NOT NULL,
        geometry_json TEXT NOT NULL,
        attributes_json TEXT NOT NULL,
        relations_json TEXT NOT NULL,
        spatial_reference_json TEXT NOT NULL,
        geological_context_json TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS fault_candidates (
        candidate_id TEXT PRIMARY KEY,
        fault_a_id TEXT NOT NULL REFERENCES features(id),
        fault_b_id TEXT NOT NULL REFERENCES features(id),
        evidence_json TEXT NOT NULL,
        review_status TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS fault_contact_candidates (
        candidate_id TEXT PRIMARY KEY,
        fault_id TEXT NOT NULL REFERENCES features(id),
        contact_id TEXT NOT NULL REFERENCES features(id),
        evidence_json TEXT NOT NULL,
        review_status TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS reviews (
        review_id INTEGER PRIMARY KEY AUTOINCREMENT,
        candidate_type TEXT NOT NULL
            CHECK (candidate_type IN ('fault_fault', 'fault_contact')),
        candidate_id TEXT NOT NULL,
        decision TEXT NOT NULL
            CHECK (decision IN ('accept', 'reject', 'needs_more_data')),
        reviewer TEXT NOT NULL,
        note TEXT NOT NULL,
        relation_kind TEXT,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS project_runs (
        run_id INTEGER PRIMARY KEY AUTOINCREMENT,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        fault_count INTEGER NOT NULL,
        contact_count INTEGER NOT NULL,
        fault_candidate_count INTEGER NOT NULL,
        fault_contact_candidate_count INTEGER NOT NULL,
        coordinate_reference_json TEXT NOT NULL,
        source_manifest_json TEXT NOT NULL,
        data_model_version TEXT NOT NULL,
        analysis_version TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS level_sets (
        set_id TEXT PRIMARY KEY,
        kind TEXT NOT NULL CHECK (kind IN ('fault', 'contact')),
        z_center REAL NOT NULL,
        tolerance_m REAL NOT NULL,
        scale_profile TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        note TEXT NOT NULL DEFAULT ''
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS level_set_members (
        set_id TEXT NOT NULL REFERENCES level_sets(set_id) ON DELETE CASCADE,
        member_id TEXT NOT NULL,
        source_feature_ids_json TEXT NOT NULL,
        geometry_json TEXT NOT NULL,
        attributes_json TEXT NOT NULL,
        layer TEXT NOT NULL,
        PRIMARY KEY (set_id, member_id)
    )
    """,
)


@contextmanager
def _connection(path):
    connection = sqlite3.connect(path)
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        with connection:
            yield connection
    finally:
        connection.close()


def _database_path(database_path=None):
    return Path(database_path or config.DATABASE_PATH)


def initialize_database(database_path=None):
    path = _database_path(database_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with _connection(path) as connection:
        for statement in _SCHEMA:
            connection.execute(statement)
        columns = {
            row[1] for row in connection.execute("PRAGMA table_info(reviews)")
        }
        if "relation_kind" not in columns:
            connection.execute("ALTER TABLE reviews ADD COLUMN relation_kind TEXT")


def _feature_values(feature, geological_context=None):
    context = (
        json.dumps(
            feature.geological_context
            if geological_context is None
            else geological_context,
            ensure_ascii=False,
        )
        if isinstance(feature, Contact)
        else None
    )
    return (
        feature.id,
        feature.type,
        feature.layer,
        feature.source_file,
        feature.vertex_count,
        json.dumps(feature.geometry, ensure_ascii=False),
        json.dumps(feature.attributes, ensure_ascii=False),
        json.dumps(feature.relations, ensure_ascii=False),
        json.dumps(feature.spatial_reference, ensure_ascii=False),
        context,
    )


def _source_manifest():
    manifest = {}
    for label, path in (
        ("faults", config.FAULT_DXF),
        ("contacts", config.CONTACT_DXF),
    ):
        digest = hashlib.sha256()
        with path.open("rb") as source_file:
            for block in iter(lambda: source_file.read(1024 * 1024), b""):
                digest.update(block)
        manifest[label] = {
            "file": path.name,
            "sha256": digest.hexdigest(),
        }
    return manifest


def replace_project_data(
    faults,
    contacts,
    fault_candidates,
    fault_contact_candidates,
    database_path=None,
):
    path = _database_path(database_path)
    initialize_database(path)

    with _connection(path) as connection:
        existing_contexts = {
            contact_id: json.loads(context_json)
            for contact_id, context_json in connection.execute(
                """
                SELECT id, geological_context_json
                FROM features
                WHERE feature_type = 'Contact'
                  AND geological_context_json IS NOT NULL
                """
            )
        }
        connection.execute("DELETE FROM fault_candidates")
        connection.execute("DELETE FROM fault_contact_candidates")
        connection.execute("DELETE FROM features")

        connection.executemany(
            """
            INSERT INTO features VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                _feature_values(
                    feature,
                    existing_contexts.get(feature.id)
                    if isinstance(feature, Contact)
                    and existing_contexts.get(feature.id, {}).get(
                        "interpretation_status"
                    )
                    == "reviewed"
                    else None,
                )
                for feature in faults + contacts
            ],
        )

        connection.executemany(
            """
            INSERT INTO fault_candidates
                (candidate_id, fault_a_id, fault_b_id, evidence_json, review_status)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                (
                    f"{candidate['fault_a']}::{candidate['fault_b']}",
                    candidate["fault_a"],
                    candidate["fault_b"],
                    json.dumps(candidate, ensure_ascii=False),
                    candidate["review_status"],
                )
                for candidate in fault_candidates
            ],
        )

        connection.executemany(
            """
            INSERT INTO fault_contact_candidates
                (candidate_id, fault_id, contact_id, evidence_json, review_status)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                (
                    f"{candidate['fault_id']}::{candidate['contact_id']}",
                    candidate["fault_id"],
                    candidate["contact_id"],
                    json.dumps(candidate, ensure_ascii=False),
                    candidate["review_status"],
                )
                for candidate in fault_contact_candidates
            ],
        )

        connection.execute(
            """
            INSERT INTO project_runs (
                fault_count,
                contact_count,
                fault_candidate_count,
                fault_contact_candidate_count,
                coordinate_reference_json,
                source_manifest_json,
                data_model_version,
                analysis_version
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                len(faults),
                len(contacts),
                len(fault_candidates),
                len(fault_contact_candidates),
                json.dumps(config.SPATIAL_REFERENCE, ensure_ascii=False),
                json.dumps(_source_manifest(), ensure_ascii=False),
                config.DATA_MODEL_VERSION,
                config.ANALYSIS_VERSION,
            ),
        )


def _decode_feature(row):
    feature = {
        "id": row[0],
        "type": row[1],
        "layer": row[2],
        "source_file": row[3],
        "vertex_count": row[4],
        "geometry": json.loads(row[5]),
        "attributes": json.loads(row[6]),
        "relations": json.loads(row[7]),
        "spatial_reference": json.loads(row[8]),
    }
    if row[9] is not None:
        feature["geological_context"] = json.loads(row[9])
    return feature


def _latest_reviews(connection):
    reviews = {}
    rows = connection.execute(
        """
        SELECT candidate_type, candidate_id, decision, reviewer, note,
               relation_kind, created_at
        FROM reviews
        ORDER BY review_id DESC
        """
    )
    for (
        candidate_type,
        candidate_id,
        decision,
        reviewer,
        note,
        relation_kind,
        created_at,
    ) in rows:
        reviews.setdefault(
            (candidate_type, candidate_id),
            {
                "decision": decision,
                "reviewer": reviewer,
                "note": note,
                "relation_kind": relation_kind,
                "created_at": created_at,
            },
        )
    return reviews


def get_project_data(database_path=None):
    path = _database_path(database_path)
    initialize_database(path)
    with _connection(path) as connection:
        feature_rows = connection.execute(
            """
            SELECT id, feature_type, layer, source_file, vertex_count,
                   geometry_json, attributes_json, relations_json,
                   spatial_reference_json, geological_context_json
            FROM features
            ORDER BY feature_type, id
            """
        ).fetchall()
        fault_rows = connection.execute(
            """
            SELECT candidate_id, evidence_json
            FROM fault_candidates
            ORDER BY candidate_id
            """
        ).fetchall()
        contact_rows = connection.execute(
            """
            SELECT candidate_id, evidence_json
            FROM fault_contact_candidates
            ORDER BY candidate_id
            """
        ).fetchall()
        run_row = connection.execute(
            """
            SELECT run_id, created_at, fault_count, contact_count,
                   fault_candidate_count, fault_contact_candidate_count,
                   coordinate_reference_json, source_manifest_json,
                   data_model_version, analysis_version
            FROM project_runs
            ORDER BY run_id DESC
            LIMIT 1
            """
        ).fetchone()
        reviews = _latest_reviews(connection)

    features = [_decode_feature(row) for row in feature_rows]
    fault_candidates = [
        {
            **json.loads(evidence),
            "candidate_id": candidate_id,
            "latest_review": reviews.get(("fault_fault", candidate_id)),
        }
        for candidate_id, evidence in fault_rows
    ]
    fault_candidates.sort(
        key=lambda candidate: (
            priority_rank(candidate.get("priority_tier")),
            candidate["fault_a"],
            candidate["fault_b"],
        )
    )
    fault_contact_candidates = [
        {
            **json.loads(evidence),
            "candidate_id": candidate_id,
            "latest_review": reviews.get(("fault_contact", candidate_id)),
        }
        for candidate_id, evidence in contact_rows
    ]
    fault_contact_candidates.sort(
        key=lambda candidate: (
            priority_rank(candidate.get("priority_tier")),
            geometric_relation_rank(candidate.get("geometric_relation")),
            candidate["fault_id"],
            candidate["contact_id"],
        )
    )

    latest_run = None
    if run_row is not None:
        latest_run = {
            "run_id": run_row[0],
            "created_at": run_row[1],
            "fault_count": run_row[2],
            "contact_count": run_row[3],
            "fault_candidate_count": run_row[4],
            "fault_contact_candidate_count": run_row[5],
            "coordinate_reference": json.loads(run_row[6]),
            "source_manifest": json.loads(run_row[7]),
            "data_model_version": run_row[8],
            "analysis_version": run_row[9],
        }

    return {
        "features": features,
        "fault_candidates": fault_candidates,
        "fault_contact_candidates": fault_contact_candidates,
        "latest_run": latest_run,
    }


def save_review(
    candidate_type,
    candidate_id,
    decision,
    reviewer="local",
    note="",
    relation_kind=None,
    database_path=None,
):
    from backend.modeling.relation_kinds import normalize_relation_kind

    if not isinstance(candidate_type, str) or candidate_type not in (
        "fault_fault",
        "fault_contact",
    ):
        raise ValueError("Unsupported candidate type.")
    if not isinstance(decision, str) or decision not in (
        "accept",
        "reject",
        "needs_more_data",
    ):
        raise ValueError("Unsupported review decision.")
    if not isinstance(candidate_id, str) or not candidate_id:
        raise ValueError("Candidate ID is required.")
    if not isinstance(reviewer, str) or not reviewer.strip():
        raise ValueError("Reviewer name is required.")
    if not isinstance(note, str):
        raise ValueError("Review note must be text.")
    kind = normalize_relation_kind(relation_kind)

    path = _database_path(database_path)
    initialize_database(path)
    candidate_table = (
        "fault_candidates"
        if candidate_type == "fault_fault"
        else "fault_contact_candidates"
    )
    with _connection(path) as connection:
        candidate = connection.execute(
            f"SELECT 1 FROM {candidate_table} WHERE candidate_id = ?",
            (candidate_id,),
        ).fetchone()
        if candidate is None:
            raise ValueError("Candidate does not exist.")
        # Without an explicit kind, keep the candidate's system proposal if any.
        if kind is None:
            evidence = connection.execute(
                f"SELECT evidence_json FROM {candidate_table} WHERE candidate_id = ?",
                (candidate_id,),
            ).fetchone()
            if evidence and evidence[0]:
                payload = json.loads(evidence[0])
                kind = normalize_relation_kind(payload.get("relation_kind"))
        connection.execute(
            """
            INSERT INTO reviews
                (candidate_type, candidate_id, decision, reviewer, note, relation_kind)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (candidate_type, candidate_id, decision, reviewer.strip(), note, kind),
        )


def list_approved_truncations(database_path=None):
    """Return accepted TRUNCATION reviews (motor input). Reject/unreviewed excluded."""
    from backend.modeling.relation_kinds import TRUNCATION

    path = _database_path(database_path)
    initialize_database(path)
    with _connection(path) as connection:
        latest = _latest_reviews(connection)
        approved = []
        for (candidate_type, candidate_id), review in latest.items():
            if review.get("decision") != "accept":
                continue
            if review.get("relation_kind") != TRUNCATION:
                continue
            approved.append(
                {
                    "candidate_type": candidate_type,
                    "candidate_id": candidate_id,
                    "relation_kind": TRUNCATION,
                    "decision": "accept",
                    "reviewer": review.get("reviewer"),
                    "note": review.get("note"),
                    "created_at": review.get("created_at"),
                }
            )
        approved.sort(key=lambda item: item["candidate_id"])
        return approved


def save_contact_context(contact_id, context, database_path=None):
    allowed_fields = {
        "unit_a",
        "unit_b",
        "contact_type",
        "younger_side",
        "stratigraphic_order",
        "ore_body",
        "ore_wall",
        "geologist_note",
        "interpretation_status",
    }
    if not isinstance(context, dict) or set(context) - allowed_fields:
        raise ValueError("Contact context contains unsupported fields.")
    if not isinstance(contact_id, str) or not contact_id:
        raise ValueError("Contact ID is required.")

    normalized = dict(context)
    order = normalized.get("stratigraphic_order")
    if order is not None and not isinstance(order, bool) and isinstance(order, (int, float)):
        if not math.isfinite(float(order)):
            raise ValueError("stratigraphic_order must be a finite number or text.")
        normalized["stratigraphic_order"] = str(order).rstrip("0").rstrip(".") if isinstance(order, float) else str(int(order)) if float(order).is_integer() else str(order)

    younger = normalized.get("younger_side")
    if younger is not None:
        if not isinstance(younger, str) or younger.strip().lower() not in ("a", "b", "unit_a", "unit_b"):
            raise ValueError("younger_side must be 'a', 'b', or null.")
        side = younger.strip().lower()
        normalized["younger_side"] = "a" if side in ("a", "unit_a") else "b"

    for field in allowed_fields - {"interpretation_status"}:
        value = normalized.get(field)
        if value is not None and (not isinstance(value, str) or not value.strip()):
            raise ValueError(f"{field} must be a non-empty string or null.")

    status = normalized.get("interpretation_status", "reviewed")
    if status not in ("unclassified", "reviewed"):
        raise ValueError("Unsupported contact interpretation status.")
    if status == "reviewed" and not any(
        normalized.get(field)
        for field in (
            "unit_a",
            "unit_b",
            "contact_type",
            "younger_side",
            "stratigraphic_order",
            "ore_body",
            "ore_wall",
            "geologist_note",
        )
    ):
        raise ValueError("A reviewed contact requires an interpreted field.")
    context = normalized

    path = _database_path(database_path)
    initialize_database(path)
    with _connection(path) as connection:
        row = connection.execute(
            """
            SELECT geological_context_json
            FROM features
            WHERE id = ? AND feature_type = 'Contact'
            """,
            (contact_id,),
        ).fetchone()
        if row is None:
            raise ValueError("Contact does not exist.")

        updated_context = json.loads(row[0]) if row[0] else {}
        updated_context.update(context)
        apply_ore_reading(updated_context)
        updated_context["interpretation_status"] = status
        connection.execute(
            "UPDATE features SET geological_context_json = ? WHERE id = ?",
            (json.dumps(updated_context, ensure_ascii=False), contact_id),
        )

    return updated_context


def save_level_set(
    set_id,
    kind,
    z_center,
    tolerance_m,
    scale_profile,
    members,
    note="",
    database_path=None,
):
    """Replace one level representative set and its members."""
    if not isinstance(set_id, str) or not set_id.strip():
        raise ValueError("set_id is required.")
    if kind not in ("fault", "contact"):
        raise ValueError("kind must be 'fault' or 'contact'.")
    if (
        isinstance(z_center, bool)
        or not isinstance(z_center, (int, float))
        or not isinstance(tolerance_m, (int, float))
        or isinstance(tolerance_m, bool)
    ):
        raise ValueError("z_center and tolerance_m must be numbers.")
    if float(tolerance_m) < 0:
        raise ValueError("tolerance_m must be zero or positive.")
    if not isinstance(scale_profile, str) or not scale_profile.strip():
        raise ValueError("scale_profile is required.")
    if not isinstance(note, str):
        raise ValueError("note must be text.")
    if not isinstance(members, list):
        raise ValueError("members must be a list.")

    path = _database_path(database_path)
    initialize_database(path)
    with _connection(path) as connection:
        connection.execute("DELETE FROM level_set_members WHERE set_id = ?", (set_id,))
        connection.execute("DELETE FROM level_sets WHERE set_id = ?", (set_id,))
        connection.execute(
            """
            INSERT INTO level_sets
                (set_id, kind, z_center, tolerance_m, scale_profile, note)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                set_id.strip(),
                kind,
                float(z_center),
                float(tolerance_m),
                scale_profile.strip(),
                note,
            ),
        )
        rows = []
        for member in members:
            if not isinstance(member, dict):
                raise ValueError("Each member must be an object.")
            member_id = member.get("member_id")
            if not isinstance(member_id, str) or not member_id:
                raise ValueError("member_id is required.")
            source_ids = member.get("source_feature_ids")
            if not isinstance(source_ids, list) or not source_ids:
                raise ValueError("source_feature_ids must be a non-empty list.")
            geometry = member.get("geometry")
            attributes = member.get("attributes") or {}
            layer = member.get("layer") or "0"
            if not isinstance(geometry, dict):
                raise ValueError("member geometry must be an object.")
            if not isinstance(attributes, dict):
                raise ValueError("member attributes must be an object.")
            if not isinstance(layer, str):
                raise ValueError("member layer must be text.")
            rows.append(
                (
                    set_id.strip(),
                    member_id,
                    json.dumps(source_ids, ensure_ascii=False),
                    json.dumps(geometry, ensure_ascii=False),
                    json.dumps(attributes, ensure_ascii=False),
                    layer,
                )
            )
        connection.executemany(
            """
            INSERT INTO level_set_members
                (set_id, member_id, source_feature_ids_json, geometry_json,
                 attributes_json, layer)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
    return {
        "set_id": set_id.strip(),
        "kind": kind,
        "z_center": float(z_center),
        "tolerance_m": float(tolerance_m),
        "scale_profile": scale_profile.strip(),
        "member_count": len(members),
        "note": note,
    }


def list_level_sets(database_path=None):
    path = _database_path(database_path)
    initialize_database(path)
    with _connection(path) as connection:
        rows = connection.execute(
            """
            SELECT s.set_id, s.kind, s.z_center, s.tolerance_m, s.scale_profile,
                   s.created_at, s.note,
                   COUNT(m.member_id) AS member_count
            FROM level_sets s
            LEFT JOIN level_set_members m ON m.set_id = s.set_id
            GROUP BY s.set_id
            ORDER BY s.z_center, s.kind, s.set_id
            """
        ).fetchall()
    return [
        {
            "set_id": row[0],
            "kind": row[1],
            "z_center": row[2],
            "tolerance_m": row[3],
            "scale_profile": row[4],
            "created_at": row[5],
            "note": row[6],
            "member_count": row[7],
        }
        for row in rows
    ]


def load_level_set_members(set_ids, database_path=None):
    """Return members for the given set IDs, ordered by set then member."""
    if not isinstance(set_ids, list) or not set_ids:
        raise ValueError("level_set_ids must be a non-empty list.")
    if any(not isinstance(item, str) or not item.strip() for item in set_ids):
        raise ValueError("Each level_set_id must be non-empty text.")
    cleaned = [item.strip() for item in set_ids]
    path = _database_path(database_path)
    initialize_database(path)
    placeholders = ",".join("?" for _ in cleaned)
    with _connection(path) as connection:
        set_rows = connection.execute(
            f"""
            SELECT set_id, kind, z_center, tolerance_m, scale_profile, created_at, note
            FROM level_sets
            WHERE set_id IN ({placeholders})
            ORDER BY z_center, kind, set_id
            """,
            cleaned,
        ).fetchall()
        found = {row[0] for row in set_rows}
        missing = [item for item in cleaned if item not in found]
        if missing:
            raise ValueError(f"Unknown level set: {missing[0]}")
        member_rows = connection.execute(
            f"""
            SELECT set_id, member_id, source_feature_ids_json, geometry_json,
                   attributes_json, layer
            FROM level_set_members
            WHERE set_id IN ({placeholders})
            ORDER BY set_id, member_id
            """,
            cleaned,
        ).fetchall()
    sets = [
        {
            "set_id": row[0],
            "kind": row[1],
            "z_center": row[2],
            "tolerance_m": row[3],
            "scale_profile": row[4],
            "created_at": row[5],
            "note": row[6],
        }
        for row in set_rows
    ]
    members = [
        {
            "set_id": row[0],
            "member_id": row[1],
            "source_feature_ids": json.loads(row[2]),
            "geometry": json.loads(row[3]),
            "attributes": json.loads(row[4]),
            "layer": row[5],
        }
        for row in member_rows
    ]
    return {"sets": sets, "members": members}


def delete_level_set(set_id, database_path=None):
    if not isinstance(set_id, str) or not set_id.strip():
        raise ValueError("set_id is required.")
    path = _database_path(database_path)
    initialize_database(path)
    with _connection(path) as connection:
        connection.execute(
            "DELETE FROM level_set_members WHERE set_id = ?",
            (set_id.strip(),),
        )
        deleted = connection.execute(
            "DELETE FROM level_sets WHERE set_id = ?",
            (set_id.strip(),),
        ).rowcount
    if deleted < 1:
        raise ValueError("Level set does not exist.")
    return {"deleted": True, "set_id": set_id.strip()}
