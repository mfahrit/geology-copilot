from backend.models.feature import Feature


class Fault(Feature):

    def __init__(
        self,
        fault_id,
        layer,
        source_file,
        geometry,
        attributes=None,
        relations=None,
        spatial_reference=None
    ):

        super().__init__(
            feature_id=fault_id,
            feature_type="Fault",
            layer=layer,
            source_file=source_file,
            geometry=geometry,
            attributes=attributes,
            relations=relations,
            spatial_reference=spatial_reference
        )