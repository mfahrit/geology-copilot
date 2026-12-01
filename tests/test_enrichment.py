import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.loaders.geology_loader import load_geology
from backend.analysis.enrichment import enrich_feature


faults, contacts = load_geology()

fault = faults[0]

enrich_feature(fault)

print()
print("Fay Attributes")
print("------------------")

for key, value in fault.attributes.items():

    print(f"{key}: {value}")