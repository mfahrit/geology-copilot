import math

import ezdxf


def load_dxf(path):
    return ezdxf.readfile(path)


def get_layers(doc):
    return [layer.dxf.name for layer in doc.layers]


def extract_polylines(doc):

    msp = doc.modelspace()
    results = []

    for entity in msp:

        if entity.dxftype() != "POLYLINE":
            continue

        points = []

        for vertex in entity.vertices:

            points.append([
                round(vertex.dxf.location.x, 2),
                round(vertex.dxf.location.y, 2),
                round(vertex.dxf.location.z, 2)
            ])

        results.append({
            "layer": entity.dxf.layer,
            "geometry_type": entity.dxftype(),
            "points": points
        })

    return results


def extract_texts(doc, layer=None):
    results = []
    for sequence_index, entity in enumerate(doc.modelspace()):
        if entity.dxftype() != "TEXT":
            continue
        if layer is not None and entity.dxf.layer != layer:
            continue

        insertion = entity.dxf.insert
        coordinates = [insertion.x, insertion.y, insertion.z]
        if any(not math.isfinite(value) for value in coordinates):
            raise ValueError(
                f"TEXT on layer {entity.dxf.layer!r} has invalid XYZ coordinates."
            )
        results.append(
            {
                "layer": entity.dxf.layer,
                "text": entity.dxf.text,
                "insertion_point": coordinates,
                "sequence_index": sequence_index,
            }
        )

    return results


def import_faults():
    from backend.dxf.export_json import export_faults

    faults = export_faults()
    print(f"{len(faults)} adet fay kaydedildi.")
    return faults


def import_contacts():
    from backend.dxf.export_json import export_contacts

    contacts = export_contacts()
    print(f"{len(contacts)} adet kontak kaydedildi.")
    return contacts


if __name__ == "__main__":

    import_faults()
    import_contacts()