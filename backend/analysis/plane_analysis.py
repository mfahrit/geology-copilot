import math
import numpy as np


class PlaneAnalysis:

    @staticmethod
    def fit_plane(points):
        """
        points:
            [
                [x, y, z],
                ...
            ]

        returns:
            {
                "centroid": (...),
                "normal": (...),
                "strike": ...,
                "dip": ...,
                "dip_direction": ...
            }
        """

        if len(points) < 3:
            return None

        pts = np.array(points, dtype=float)

        centroid = pts.mean(axis=0)

        centered = pts - centroid

        _, _, vh = np.linalg.svd(centered)

        # En küçük varyans yönü = düzlem normali
        normal = vh[-1]

        # Normali deterministik olarak yukarı (dikeyde +X / +Y yönüne) baktır
        if normal[2] < -1e-12 or (
            abs(normal[2]) <= 1e-12
            and (
                normal[0] < -1e-12
                or (abs(normal[0]) <= 1e-12 and normal[1] < 0)
            )
        ):
            normal = -normal

        nx, ny, nz = normal
        if abs(nz) <= 1e-12:
            nz = 0.0

        # Dip
        horizontal = math.sqrt(nx**2 + ny**2)

        dip = min(90.0, math.degrees(math.atan2(horizontal, abs(nz))))

        # Dip direction [0, 360)
        dip_direction = math.degrees(math.atan2(nx, ny)) % 360.0
        if dip_direction >= 360.0:
            dip_direction = 0.0

        # Strike = dip direction - 90 (Sağ El Kuralı) [0, 360)
        strike = (dip_direction - 90.0) % 360.0
        if strike >= 360.0:
            strike = 0.0

        return {
            "centroid": (
                centroid[0],
                centroid[1],
                centroid[2]
            ),

            "normal": (
                nx,
                ny,
                nz
            ),

            "strike": strike,
            "dip": dip,
            "dip_direction": dip_direction
        }