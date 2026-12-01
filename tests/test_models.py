import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.append(str(ROOT))

import json

from backend.models.fault import Fault
from backend.models.contact import Contact


with open("data/faults.json", "r", encoding="utf-8") as f:
    fault_data = json.load(f)

with open("data/contacts.json", "r", encoding="utf-8") as f:
    contact_data = json.load(f)


faults = []

for item in fault_data:

    faults.append(
        Fault(
            fault_id=item["id"],
            layer=item["layer"],
            source_file=item["source_file"],
            geometry=item["geometry"],
            attributes=item["attributes"],
            relations=item["relations"]
        )
    )


contacts = []

for item in contact_data:

    contacts.append(
        Contact(
            contact_id=item["id"],
            layer=item["layer"],
            source_file=item["source_file"],
            geometry=item["geometry"],
            attributes=item["attributes"],
            relations=item["relations"]
        )
    )


print(f"Toplam Fay: {len(faults)}")
print(f"Toplam Kontak: {len(contacts)}")

print()
print(faults[0])
print(contacts[0])