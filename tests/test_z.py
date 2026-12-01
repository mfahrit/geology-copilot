import ezdxf

doc = ezdxf.readfile("samples/fay_gruplu.dxf")
msp = doc.modelspace()

for entity in msp:

    if entity.dxftype() == "POLYLINE":

        for vertex in entity.vertices[:10]:

            print(
                "X =", vertex.dxf.location.x,
                "Y =", vertex.dxf.location.y,
                "Z =", vertex.dxf.location.z
            )

        break