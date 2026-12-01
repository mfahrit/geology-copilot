import json

from backend.config import (
    FAULTS_JSON,
    CONTACTS_JSON
)

from backend.models.fault import Fault
from backend.models.contact import Contact

from backend.analysis.enrichment import enrich_feature


def load_faults():

    with open(
        FAULTS_JSON,
        "r",
        encoding="utf-8"
    ) as f:

        data = json.load(f)

    faults = []

    for item in data:

        fault = Fault(
            fault_id=item["id"],
            layer=item["layer"],
            source_file=item["source_file"],
            geometry=item["geometry"],
            attributes=item["attributes"],
            relations=item["relations"],
            spatial_reference=item.get("spatial_reference"),
        )

        fault = enrich_feature(fault)

        faults.append(fault)

    return faults


def load_contacts():

    with open(
        CONTACTS_JSON,
        "r",
        encoding="utf-8"
    ) as f:

        data = json.load(f)

    contacts = []

    for item in data:

        contact = Contact(
            contact_id=item["id"],
            layer=item["layer"],
            source_file=item["source_file"],
            geometry=item["geometry"],
            attributes=item["attributes"],
            relations=item["relations"],
            spatial_reference=item.get("spatial_reference"),
            geological_context=item.get("geological_context"),
        )

        contact = enrich_feature(contact)

        contacts.append(contact)

    return contacts


def load_geology():

    faults = load_faults()
    contacts = load_contacts()

    return faults, contacts