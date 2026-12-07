from backend.models.feature import Feature


class Contact(Feature):
    DEFAULT_GEOLOGICAL_CONTEXT = {
        "unit_a": None,
        "unit_b": None,
        "contact_type": None,
        "younger_side": None,
        "stratigraphic_order": None,
        "ore_body": None,
        "ore_wall": None,
        "boundary_role": None,
        "geologist_note": None,
        "interpretation_status": "unclassified",
    }

    def __init__(
        self,
        contact_id,
        layer,
        source_file,
        geometry,
        attributes=None,
        relations=None,
        spatial_reference=None,
        geological_context=None
    ):

        super().__init__(
            feature_id=contact_id,
            feature_type="Contact",
            layer=layer,
            source_file=source_file,
            geometry=geometry,
            attributes=attributes,
            relations=relations,
            spatial_reference=spatial_reference
        )
        context = (
            self.DEFAULT_GEOLOGICAL_CONTEXT
            if geological_context is None
            else geological_context
        )
        self.geological_context = dict(context)