import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.loaders.geology_loader import load_geology


faults, contacts = load_geology()

print(f"Toplam Fay: {len(faults)}")
print(f"Toplam Kontak: {len(contacts)}")

print()
print(f"İlk Fay : {faults[0]}")
print(f"İlk Kontak : {contacts[0]}")