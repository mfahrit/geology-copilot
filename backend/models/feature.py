class Feature:

    def __init__(
        self,
        feature_id,
        feature_type,
        layer,
        source_file,
        geometry,
        attributes=None,
        relations=None,
        spatial_reference=None
    ):

        self.id = feature_id
        self.type = feature_type
        self.layer = layer
        self.source_file = source_file
        self.geometry = geometry

        self.attributes = attributes or {}
        self.relations = relations or []
        self.spatial_reference = dict(spatial_reference or {})

    @property
    def points(self):
        return self.geometry["points"]

    @property
    def vertex_count(self):
        return len(self.points)

    def add_relation(self, relation_id):
        self.relations.append(relation_id)

    def __str__(self):
        return (
            f"{self.id} | "
            f"{self.layer} | "
            f"{self.vertex_count} nokta"
        )