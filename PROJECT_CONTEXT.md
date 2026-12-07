# Project Context

## Proje

DXF Fault / Contact Analysis Tool (Geology Copilot)

## Hedef

Jeologların DXF dosyalarını yükleyip:

- Fault / Contact yapısal analizi (PCA strike / dip / dip direction)
- Aday devam ve yakınlık ilişkileri (jeolog onayı olmadan kesin sayılmaz)
- 3B örtük yüzey (LoopStructural; litoloji/tenör/kaynak modeli değil)
- Kat QA temsilcileri ve Datamine ön-veri export

## Backend

Python 3.12 (`.venv`)

```text
backend/
  analysis/     # PCA, korelasyon, metrikler (plane_analysis.py DOKUNMA)
  loaders/
  dxf/          # parser/importer DOKUNMA
  models/
  database/
  agents/
  modeling/     # örtük yüzey, kat QA, Datamine export
  server.py
```

## Frontend

```text
frontend/
  css/
  js/app.js     # Plotly 3B QA, korelasyon, export butonları
  raster/
```

## Test

`tests/` — `pytest` (kurallar: `test_server.py` çalıştırma, sunucu başlatma)

## Veri

```text
data/
  faults.json / contacts.json / geology.sqlite3
  imports/faults|contacts/   # aktif DXF seçimleri
samples/                     # örnek DXF / görseller
```

## Doğrulanmış özellikler

- PCA plane fitting → strike / dip / dip direction
- Örnek doğrulama: Strike 97.4°, Dip 82.6°, DipDirection 187.4°
- V0.7 örtük mesh API ve kat QA / Model Faults export bağlı

Kaynak doğruluk: `PROJECT_MEMORY.md`, `docs/archive/ROADMAP_V075.md`, `docs/archive/ROADMAP_V07.md`, `project_tree.txt`.
