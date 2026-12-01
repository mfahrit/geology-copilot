import ezdxf

doc = ezdxf.readfile("samples/fay_gruplu.dxf")
msp = doc.modelspace()

count = 0

for entity in msp:
    if entity.dxftype() == "POLYLINE":

        count += 1

        print(f"\n--- POLYLINE {count} ---")

        for vertex in entity.vertices:
            print(
                f"X={vertex.dxf.location.x:.2f}  "
                f"Y={vertex.dxf.location.y:.2f}"
            )

        if count >= 3:
            break