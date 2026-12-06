"""Import user-selected fault and contact DXF files into the project."""

import json
from pathlib import Path

import ezdxf

from backend import config
from backend.dxf.export_json import _export_features, export_contacts, export_faults

MAX_DXF_BYTES = 80 * 1024 * 1024
_MANIFEST_NAME = "active.json"
_UNSELECTED_DXF = "_secilmedi.dxf"


def parse_multipart_files(body, content_type):
    """Return ``{"fault"|"contact": (filename, bytes)}`` from a form upload."""
    if not content_type or "multipart/form-data" not in content_type.lower():
        raise ValueError("DXF içe aktarma multipart form verisi ister.")
    boundary = _boundary(content_type)
    delimiter = b"--" + boundary.encode("utf-8")
    files = {}
    for part in body.split(delimiter):
        if not part or part in (b"--", b"--\r\n"):
            continue
        chunk = part.strip(b"\r\n")
        if chunk == b"--" or not chunk:
            continue
        header_blob, separator, data = chunk.partition(b"\r\n\r\n")
        if separator == b"":
            continue
        if data.endswith(b"\r\n"):
            data = data[:-2]
        name, filename = _content_disposition(header_blob.decode("utf-8", errors="replace"))
        if name in ("fault", "contact") and filename:
            files[name] = (filename, data)
    if not files:
        raise ValueError("En az bir DXF dosyası seçin.")
    return files


def export_uploaded_dxf(kind, filename, data, output_path, import_dir):
    """Store one DXF and export its features without changing the active paths."""
    safe_name = _safe_dxf_name(filename)
    if not data:
        raise ValueError("DXF dosyası boş.")
    if len(data) > MAX_DXF_BYTES:
        raise ValueError("DXF dosyası 80 MB sınırını aşıyor.")
    destination = Path(import_dir) / safe_name
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(data)
    try:
        if kind == "fault":
            features = _export_features(
                destination,
                Path(output_path),
                "Fault",
                "F",
                round_coordinates=True,
            )
        elif kind == "contact":
            features = _export_features(
                destination,
                Path(output_path),
                "Contact",
                "K",
            )
        else:
            raise ValueError("DXF türü fault veya contact olmalıdır.")
    except ezdxf.DXFError as error:
        raise ValueError(f"DXF okunamadı: {error}") from error
    return destination, features


def import_project_dxf(files):
    """Replace the active fault and/or contact DXF, then reload the project.

    A side the user did not select is cleared. The sample file or a previously
    opened DXF on that side is not read again.
    """
    files = _focus_fault_and_contact_layers(files)
    if not files:
        raise ValueError("En az bir DXF dosyası seçin.")
    previous_fault = config.FAULT_DXF
    previous_contact = config.CONTACT_DXF
    fault_started = False
    contact_started = False
    try:
        if "fault" in files:
            fault_started = True
            filename, data = files["fault"]
            path, _features = export_uploaded_dxf(
                "fault",
                filename,
                data,
                config.FAULTS_JSON,
                _kind_dir("faults"),
            )
            config.FAULT_DXF = path
        else:
            fault_started = True
            _clear_unselected("faults", config.FAULTS_JSON)
        if "contact" in files:
            contact_started = True
            filename, data = files["contact"]
            path, _features = export_uploaded_dxf(
                "contact",
                filename,
                data,
                config.CONTACTS_JSON,
                _kind_dir("contacts"),
            )
            config.CONTACT_DXF = path
        else:
            contact_started = True
            _clear_unselected("contacts", config.CONTACTS_JSON)
        from backend.server import refresh_project_data

        fault_count, contact_count = refresh_project_data()
        _write_manifest(
            None if "fault" not in files else config.FAULT_DXF,
            None if "contact" not in files else config.CONTACT_DXF,
        )
    except Exception as error:
        config.FAULT_DXF = previous_fault
        config.CONTACT_DXF = previous_contact
        if fault_started and previous_fault.is_file():
            export_faults()
        if contact_started and previous_contact.is_file():
            export_contacts()
        if isinstance(error, ValueError):
            raise
        raise ValueError(f"DXF içe aktarılamadı: {error}") from error
    return {
        "imported": True,
        "fault_file": None if "fault" not in files else config.FAULT_DXF.name,
        "contact_file": None if "contact" not in files else config.CONTACT_DXF.name,
        "fault_count": fault_count,
        "contact_count": contact_count,
    }


def apply_saved_dxf_sources():
    """Point the active DXF paths at the last successful import, when present."""
    manifest_path = _manifest_path()
    if not manifest_path.is_file():
        return
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        return
    _apply_saved_side(payload, "fault", "faults")
    _apply_saved_side(payload, "contact", "contacts")


def _focus_fault_and_contact_layers(files):
    """Keep FAY and KONTAK geometry when a multi-layer mine DXF is opened.

    A file that already contains only the selected role is left unchanged.
    A fault file that also carries a KONTAK layer supplies the contacts when
    the user did not choose a second file.
    """
    focused = dict(files)
    fault = focused.get("fault")
    if fault and "contact" not in focused:
        contact = _filter_role(fault[0], fault[1], _CONTACT_LAYERS)
        if contact is not None:
            focused["contact"] = contact
    if "fault" in focused:
        filename, data = focused["fault"]
        filtered = _filter_role(filename, data, _FAULT_LAYERS)
        if filtered is not None:
            focused["fault"] = filtered
    if "contact" in focused:
        filename, data = focused["contact"]
        filtered = _filter_role(filename, data, _CONTACT_LAYERS)
        if filtered is not None:
            focused["contact"] = filtered
    return focused


_FAULT_LAYERS = {"FAY", "FAY_HAT", "FAY_TEKIL", "FAY_ETIKET"}
_CONTACT_LAYERS = {"KONTAK", "KONTAK_HAT"}


def _filter_role(filename, data, wanted_layers):
    import tempfile

    import ezdxf

    with tempfile.TemporaryDirectory() as temporary:
        source = Path(temporary) / _safe_dxf_name(filename)
        source.write_bytes(data)
        try:
            document = ezdxf.readfile(source)
        except ezdxf.DXFError as error:
            raise ValueError(f"DXF okunamadı: {error}") from error
        present = {entity.dxf.layer for entity in document.modelspace()}
        keep = present & wanted_layers
        if not keep or keep == present:
            return None if not keep else (filename, data)
        for entity in list(document.modelspace()):
            if entity.dxf.layer not in keep:
                document.modelspace().delete_entity(entity)
        if not list(document.modelspace()):
            return None
        destination = Path(temporary) / "focused.dxf"
        document.saveas(destination)
        return (filename, destination.read_bytes())


def _clear_unselected(kind, json_path):
    """Drop features for a side the user left empty and stop pointing at its DXF."""
    path = Path(json_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("[]\n", encoding="utf-8")
    blank = _blank_dxf(kind)
    if kind == "faults":
        config.FAULT_DXF = blank
    elif kind == "contacts":
        config.CONTACT_DXF = blank
    else:
        raise ValueError("DXF türü fault veya contact olmalıdır.")


def _blank_dxf(kind):
    path = _kind_dir(kind) / _UNSELECTED_DXF
    if not path.is_file():
        path.parent.mkdir(parents=True, exist_ok=True)
        document = ezdxf.new()
        document.saveas(path)
    return path


def _apply_saved_side(payload, key, kind):
    if key not in payload:
        return
    saved = payload.get(key)
    if saved is None:
        blank = _blank_dxf(kind)
        if kind == "faults":
            config.FAULT_DXF = blank
        else:
            config.CONTACT_DXF = blank
        return
    if isinstance(saved, str) and Path(saved).is_file():
        if kind == "faults":
            config.FAULT_DXF = Path(saved)
        else:
            config.CONTACT_DXF = Path(saved)


def _kind_dir(kind):
    return config.DATA_DIR / "imports" / kind


def _manifest_path():
    return config.DATA_DIR / "imports" / _MANIFEST_NAME


def _write_manifest(fault_path, contact_path):
    path = _manifest_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "fault": None if fault_path is None else str(fault_path),
                "contact": None if contact_path is None else str(contact_path),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


def _safe_dxf_name(filename):
    if not isinstance(filename, str) or not filename.strip():
        raise ValueError("DXF dosya adı gerekli.")
    name = Path(filename).name
    if name != filename.strip() or name in {".", ".."}:
        raise ValueError("DXF dosya adı bir klasör yolu içeremez.")
    if not name.lower().endswith(".dxf"):
        raise ValueError("Dosya .dxf uzantılı olmalıdır.")
    return name


def _boundary(content_type):
    for piece in content_type.split(";"):
        item = piece.strip()
        if item.lower().startswith("boundary="):
            return item.split("=", 1)[1].strip().strip('"')
    raise ValueError("Multipart sınırı eksik.")


def _content_disposition(headers):
    name = None
    filename = None
    for line in headers.split("\r\n"):
        if not line.lower().startswith("content-disposition:"):
            continue
        for piece in line.split(";")[1:]:
            if "=" not in piece:
                continue
            key, value = piece.strip().split("=", 1)
            value = value.strip().strip('"')
            if key == "name":
                name = value
            elif key == "filename":
                filename = value
    return name, filename
