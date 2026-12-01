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

print("Baslangic:")
print(fault.points[0])

print()

print("Bitis:")
print(fault.points[-1])

print()

xs = [p[0] for p in fault.points]
ys = [p[1] for p in fault.points]
zs = [p[2] for p in fault.points]

center_x = sum(xs) / len(xs)
center_y = sum(ys) / len(ys)
center_z = sum(zs) / len(zs)

print("Merkez:")
print(
    round(center_x, 2),
    round(center_y, 2),
    round(center_z, 2)
)