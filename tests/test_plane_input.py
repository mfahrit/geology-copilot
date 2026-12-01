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

print("Toplam Nokta:", len(fault.points))

print()

for point in fault.points:

    print(
        point[0],
        point[1],
        point[2]
    )