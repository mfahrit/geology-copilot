import json
import hashlib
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
        SELECT candidate_type, candidate_id, decision, reviewer, note, created_at
        FROM reviews
        ORDER BY review_id DESC
        """
    )
    for candidate_type, candidate_id, decision, reviewer, note, created_at in rows:
        reviews.setdefault(
            (candidate_type, candidate_id),
            {
                "decision": decision,
                "reviewer": reviewer,
                "note": note,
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
    database_path=None,
):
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
        connection.execute(
            """
            INSERT INTO reviews
                (candidate_type, candidate_id, decision, reviewer, note)
            VALUES (?, ?, ?, ?, ?)
            """,
            (candidate_type, candidate_id, decision, reviewer.strip(), note),
        )


def save_contact_context(contact_id, context, database_path=None):
    allowed_fields = {
        "unit_a",
        "unit_b",
        "contact_type",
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

    for field in allowed_fields - {"interpretation_status"}:
        value = context.get(field)
        if value is not None and (not isinstance(value, str) or not value.strip()):
            raise ValueError(f"{field} must be a non-empty string or null.")

    status = context.get("interpretation_status", "reviewed")
    if status not in ("unclassified", "reviewed"):
        raise ValueError("Unsupported contact interpretation status.")
    if status == "reviewed" and not any(
        context.get(field)
        for field in (
            "unit_a",
            "unit_b",
            "contact_type",
            "stratigraphic_order",
            "ore_body",
            "ore_wall",
            "geologist_note",
        )
    ):
        raise ValueError("A reviewed contact requires an interpreted field.")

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
