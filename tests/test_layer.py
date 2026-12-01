import ezdxf

doc = ezdxf.readfile("samples/fay_gruplu.dxf")

print("\n=== LAYERLAR ===\n")

for layer in doc.layers:
    print(layer.dxf.name)

msp = doc.modelspace()

print("\n=== ENTITY TIPLERI ===\n")

entity_types = {}

for entity in msp:
    etype = entity.dxftype()

    if etype not in entity_types:
        entity_types[etype] = 0

    entity_types[etype] += 1

for k, v in entity_types.items():
    print(f"{k}: {v}")