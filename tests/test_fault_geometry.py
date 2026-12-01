import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.loaders.geology_loader import load_geology


faults, contacts = load_geology()

fault = faults[0]

print()
print("FAY:", fault.id)
print("------------------")

print("Nokta Sayısı:", fault.vertex_count)

print()

for i, point in enumerate(fault.points[:10], start=1):

    print(
        f"P{i}: "
        f"X={point[0]} "
        f"Y={point[1]} "
        f"Z={point[2]}"
    )