import math


class StructureAnalysis:

    @staticmethod
    def get_z_values(feature):
        return [point[2] for point in feature.points]

    @staticmethod
    def get_min_z(feature):
        return min(StructureAnalysis.get_z_values(feature))

    @staticmethod
    def get_max_z(feature):
        return max(StructureAnalysis.get_z_values(feature))

    @staticmethod
    def get_average_z(feature):

        z_values = StructureAnalysis.get_z_values(feature)

        return sum(z_values) / len(z_values)

    @staticmethod
    def get_start_point(feature):
        return feature.points[0]

    @staticmethod
    def get_end_point(feature):
        return feature.points[-1]

    @staticmethod
    def get_2d_length(feature):

        total = 0

        points = feature.points

        for i in range(len(points) - 1):

            x1, y1, _ = points[i]
            x2, y2, _ = points[i + 1]

            total += math.sqrt(
                (x2 - x1) ** 2 +
                (y2 - y1) ** 2
            )

        return total

    @staticmethod
    def get_3d_length(feature):

        total = 0

        points = feature.points

        for i in range(len(points) - 1):

            x1, y1, z1 = points[i]
            x2, y2, z2 = points[i + 1]

            total += math.sqrt(
                (x2 - x1) ** 2 +
                (y2 - y1) ** 2 +
                (z2 - z1) ** 2
            )

        return total

    @staticmethod
    def get_azimuth(feature):

        start = feature.points[0]
        end = feature.points[-1]

        dx = end[0] - start[0]
        dy = end[1] - start[1]

        azimuth = math.degrees(
            math.atan2(dx, dy)
        )

        if azimuth < 0:
            azimuth += 360

        return azimuth

    @staticmethod
    def get_bounding_box(feature):

        xs = [p[0] for p in feature.points]
        ys = [p[1] for p in feature.points]
        zs = [p[2] for p in feature.points]

        return {
            "min_x": min(xs),
            "max_x": max(xs),

            "min_y": min(ys),
            "max_y": max(ys),

            "min_z": min(zs),
            "max_z": max(zs)
        }

    @staticmethod
    def analyze(feature):

        return {

            "vertex_count": feature.vertex_count,

            "min_z": round(
                StructureAnalysis.get_min_z(feature),
                2
            ),

            "max_z": round(
                StructureAnalysis.get_max_z(feature),
                2
            ),

            "avg_z": round(
                StructureAnalysis.get_average_z(feature),
                2
            ),

            "length_2d": round(
                StructureAnalysis.get_2d_length(feature),
                2
            ),

            "length_3d": round(
                StructureAnalysis.get_3d_length(feature),
                2
            ),

            "azimuth": round(
                StructureAnalysis.get_azimuth(feature),
                2
            ),

            "center_x": round(
                StructureAnalysis.get_center_x(feature),
                2
            ),

            "center_y": round(
                StructureAnalysis.get_center_y(feature),
                2
            ),

            "center_z": round(
                StructureAnalysis.get_center_z(feature),
                2
            ),

            "quality_level":
                StructureAnalysis.get_quality_level(feature),

            "correlation_ready":
                StructureAnalysis.is_correlation_ready(feature)

        }

    @staticmethod
    def get_center_x(feature):

        xs = [point[0] for point in feature.points]

        return sum(xs) / len(xs)

    @staticmethod
    def get_center_y(feature):

        ys = [point[1] for point in feature.points]

        return sum(ys) / len(ys)

    @staticmethod
    def get_center_z(feature):

        zs = [point[2] for point in feature.points]

        return sum(zs) / len(zs)

    @staticmethod
    def get_quality_level(feature):

        vertex_count = feature.vertex_count

        if vertex_count < 3:
            return 1

        elif vertex_count < 5:
            return 2

        else:
            return 3

    @staticmethod
    def is_correlation_ready(feature):

        return feature.vertex_count >= 3    