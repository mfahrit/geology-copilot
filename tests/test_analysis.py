import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.loaders.geology_loader import load_geology
from backend.analysis.structure_analysis import StructureAnalysis


faults, contacts = load_geology()

fault = faults[0]

result = StructureAnalysis.analyze(fault)

print()
print("Analiz Sonucu")
print("------------------")

for key, value in result.items():
    print(f"{key}: {value}")