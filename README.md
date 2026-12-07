# Geology Copilot

DXF fay ve kontak izlerinden yapısal analiz ve 3B örtük yüzey üretir.
Üretilen yüzey litoloji, tenör veya kaynak modeli değildir.

## Durum

| Katman | Durum |
|--------|--------|
| V0.6 yapısal okuma + aday ilişkiler | Tamam |
| V0.7 LoopStructural örtük yüzey | Tamam |
| Kat QA (`level_sets`) + Datamine export | Tamam |
| Jeolojik model (birimli kontak, ilişki ayrımı, …) | Henüz başlanmadı |

Kaynak belgeler:

- **`docs/SAHA_README.md`** — yeraltı okuma, MRS vs ham DXF, uç birleşme, dip kuralları (önce bunu oku)
- `PROJECT_MEMORY.md`, `ROADMAP_V07.md`, `ROADMAP_V075.md`
- `project_tree.txt`, `Project_map.txt`

## Hızlı yapı

```text
backend/dxf/         DXF (parser/importer dokunma)
backend/analysis/    PCA ve korelasyon (plane_analysis dokunma)
backend/modeling/    örtük yüzey, kat QA, Datamine export
backend/agents/      deterministik raporlar
frontend/            Plotly 3B QA
tests/               pytest
```

## Geliştirme

- Python: `.\.venv\Scripts\python.exe`
- Test: `.\.venv\Scripts\python.exe -m pytest` (`test_server` çalıştırma)
- Sunucu bu ortamda başlatılmaz; ayrı süreçte `127.0.0.1:8080`
- Yeni jeolojik iş `backend/modeling/` altında, küçük testli adımlarla

## Ana API

- `POST /api/model/build` · `GET /api/model/meshes`
- `POST /api/correlate` · `POST /api/level-set/save` · `GET /api/level-sets`
- `POST /api/export/filtered-dxf` · `POST /api/export/model-faults`
