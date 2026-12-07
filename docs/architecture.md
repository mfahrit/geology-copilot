# Architecture

## Backend

`backend/`

### dxf

DXF okuma ve katman ayrıştırma (`parser.py`, `importer.py` — dokunma).

### analysis

Yapısal hesaplar: PCA düzlem, oryantasyon, korelasyon, mekânsal metrikler.
`plane_analysis.py` ve mevcut mesafe metrikleri yeniden yazılmaz.

### models / loaders

Fault / Contact / Feature veri modeli ve JSON/SQLite yükleme.

### database

SQLite kalıcı kayıt: proje özellikleri, jeolog review, `level_sets`.

### agents

Deterministik fault / contact / chief_geologist raporları.

### modeling

V0.7 örtük yüzey ve saha QA / export:

- LoopStructural adaptör, motor, mesh
- İz birleştirme ve kot bantlı devam
- Kat temsilcileri (`level_sets`, `level_card`)
- Datamine filtreli DXF ve Model Faults CSV

### server.py

HTTP API (özet):

| Yöntem | Yol | İş |
|--------|-----|----|
| GET | `/api/data` | Proje verisi |
| GET | `/api/report` | Ajan raporu |
| GET | `/api/level-card` | Galeri kartı |
| GET | `/api/level-sets` | Kayıtlı kat setleri |
| GET | `/api/model/meshes` | Örtük mesh |
| POST | `/api/import/dxf` | DXF içe aktarma |
| POST | `/api/correlate` | Korelasyon (kot / cross-level) |
| POST | `/api/reviews` | Jeolog onay/ret |
| POST | `/api/contact-context` | Kontak bağlamı |
| POST | `/api/model/build` | Örtük model üret |
| POST | `/api/level-set/save` | Kat seti kaydet |
| POST | `/api/export/filtered-dxf` | Filtreli DXF zip |
| POST | `/api/export/model-faults` | Model Faults CSV zip |

---

## Frontend

`frontend/` — çevrimdışı Plotly 3B QA (`css/`, `js/app.js`, `raster/`).

---

## Tests

`tests/` — birim testleri. Çalıştırma: `.\.venv\Scripts\python.exe -m pytest`  
(`test_server` hariç tutulur; sunucu başlatılmaz.)

---

## Data

```text
data/
  faults.json, contacts.json, geology.sqlite3
  imports/faults|contacts/
samples/
```
