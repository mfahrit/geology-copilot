import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.loaders.geology_loader import load_geology


faults, contacts = load_geology()

print()
print("VERI SETI OZETI")
print("------------------")

print("Toplam Fay:", len(faults))

vertex_counts = [f.vertex_count for f in faults]

print("Minimum Nokta:", min(vertex_counts))
print("Maksimum Nokta:", max(vertex_counts))

print()

for fault in faults[:10]:

    print(
        fault.id,
        "->",
        fault.vertex_count,
        "nokta"
    )