"""One gallery level's traces, ore readings, and geologist decisions.

The card is the file that later levels can be stacked on. Feature ids such as
``F001`` restart in every DXF, so each trace also carries a stable id built
from the source file, layer, and rounded end points.
"""

import re
from pathlib import Path


CARD_VERSION = "1"
ORE_BOUNDARY = "ore_boundary"

_WALLS = {
    "hw": "hw",
    "hangingwall": "hw",
    "tavan": "hw",
    "fw": "fw",
    "footwall": "fw",
    "taban": "fw",
}
_ORE_NOTE = re.compile(
    r"^(?P<body>.+?)\s+s[ıi]n[ıi]r[ıi]?\s+"
    r"(?P<wall>hw|fw|hangingwall|footwall|tavan|taban)\s*$",
    re.IGNORECASE,
)
_ROLE_WORD = {"cevher", "ore"}


def parse_ore_note(note):
    """Read a boundary sentence into a body, role, and wall.

    ``ana cevher kütle sınırı hw`` is the hanging wall of that ore mass.
    ``kuzey parça cevher sınırı fw`` names the body ``kuzey parça`` and the
    footwall. A sentence that does not name a boundary and a wall is not a
    reading.
    """
    if not isinstance(note, str):
        return None
    text = " ".join(note.strip().split())
    match = _ORE_NOTE.match(text)
    if match is None:
        return None
    parts = match.group("body").split()
    if len(parts) >= 2 and parts[-1].casefold() in _ROLE_WORD:
        parts = parts[:-1]
    body = " ".join(parts).strip()
    if not body:
        return None
    return {
        "body": body,
        "role": ORE_BOUNDARY,
        "wall": _WALLS[match.group("wall").casefold()],
        "note": text,
    }


def apply_ore_reading(context):
    """Fill body and wall from the note when the geologist left them empty."""
    if not isinstance(context, dict):
        raise ValueError("Contact context must be an object.")
    reading = parse_ore_note(context.get("geologist_note") or "")
    if reading is not None:
        if not context.get("ore_body"):
            context["ore_body"] = reading["body"]
        if not context.get("ore_wall"):
            context["ore_wall"] = reading["wall"]
    wall = context.get("ore_wall")
    if wall is not None and wall not in ("hw", "fw"):
        raise ValueError("ore_wall must be hw, fw, or null.")
    if context.get("ore_body") and context.get("ore_wall"):
        context["boundary_role"] = ORE_BOUNDARY
    else:
        context["boundary_role"] = None
    return context


def ore_reading_from_context(context):
    """Return the structured boundary reading stored on a contact."""
    if not isinstance(context, dict):
        return None
    if context.get("boundary_role") != ORE_BOUNDARY:
        return None
    body = context.get("ore_body")
    wall = context.get("ore_wall")
    if not body or wall not in ("hw", "fw"):
        return None
    return {
        "body": body,
        "role": ORE_BOUNDARY,
        "wall": wall,
        "note": context.get("geologist_note"),
    }


def stable_trace_id(feature):
    """Identity that survives a new F001/K001 numbering in the next DXF."""
    points = feature["geometry"]["points"]
    if len(points) < 2:
        raise ValueError(f"Feature {feature.get('id')} needs two end points.")
    stem = Path(str(feature["source_file"])).stem
    return (
        f"{stem}|{feature['layer']}|"
        f"{_xy(points[0])}|{_xy(points[-1])}"
    )


def build_level_card(project_data):
    """Return the level card for the project currently loaded."""
    if not isinstance(project_data, dict):
        raise ValueError("Project data must be an object.")
    features = list(project_data.get("features") or [])
    by_id = {feature["id"]: feature for feature in features}
    traces = [_trace(feature) for feature in features]
    elevations = [
        point[2]
        for feature in features
        for point in feature["geometry"]["points"]
    ]
    source_files = sorted({feature["source_file"] for feature in features})
    stems = sorted({Path(name).stem for name in source_files})
    return {
        "card_version": CARD_VERSION,
        "level": {
            "name": "+".join(stems),
            "source_files": source_files,
            "z_min": min(elevations) if elevations else None,
            "z_max": max(elevations) if elevations else None,
        },
        "traces": traces,
        "decisions": _decisions(project_data, by_id),
    }


def _trace(feature):
    context = feature.get("geological_context") or {}
    return {
        "stable_id": stable_trace_id(feature),
        "feature_id": feature["id"],
        "type": feature["type"],
        "layer": feature["layer"],
        "source_file": feature["source_file"],
        "points": feature["geometry"]["points"],
        "attitude": _attitude(feature),
        "geologist_note": context.get("geologist_note"),
        "ore_reading": ore_reading_from_context(context),
    }


def _attitude(feature):
    attributes = feature.get("attributes") or {}
    if "datamine_strike" in attributes and "datamine_dip" in attributes:
        return {
            "strike": attributes["datamine_strike"],
            "dip": attributes["datamine_dip"],
            "dip_direction": attributes.get("datamine_dip_direction"),
            "source": "datamine_field_measurements",
        }
    if "strike" in attributes and "dip" in attributes:
        return {
            "strike": attributes["strike"],
            "dip": attributes["dip"],
            "dip_direction": attributes.get("dip_direction"),
            "source": attributes.get("orientation_status") or "unknown",
        }
    return None


def _decisions(project_data, by_id):
    decisions = []
    groups = (
        ("fault_fault", project_data.get("fault_candidates") or [], ("fault_a", "fault_b")),
        (
            "fault_contact",
            project_data.get("fault_contact_candidates") or [],
            ("fault_id", "contact_id"),
        ),
    )
    for candidate_type, candidates, keys in groups:
        for candidate in candidates:
            review = candidate.get("latest_review")
            if not review:
                continue
            members = [candidate[key] for key in keys]
            decisions.append(
                {
                    "candidate_type": candidate_type,
                    "feature_ids": members,
                    "stable_ids": [
                        stable_trace_id(by_id[feature_id])
                        for feature_id in members
                        if feature_id in by_id
                    ],
                    "decision": review["decision"],
                    "reviewer": review.get("reviewer"),
                    "note": review.get("note") or "",
                    "ore_reading": parse_ore_note(review.get("note") or ""),
                }
            )
    return decisions


def _xy(point):
    return f"{float(point[0]):.2f},{float(point[1]):.2f}"
