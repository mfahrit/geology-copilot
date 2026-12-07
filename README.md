# Geology Copilot

DXF fay ve kontak izlerinden yapısal analiz ve 3B örtük yüzey üretir.
Üretilen yüzey litoloji, tenör veya kaynak modeli değildir.

## Durum

| Katman | Durum |
|--------|--------|
| V0.6 yapısal okuma + aday ilişkiler | Tamam |
| V0.7 LoopStructural örtük yüzey | Tamam |
| Kat QA (`level_sets`) + Datamine export | Tamam |
| V0.7.5 saha güvenilirliği köprüsü | Tamam |
| V0.8 jeolojik model (birimli kontak, ilişki ayrımı, …) | Henüz başlanmadı |

## Saha sınırları (V0.7.5)

- Kesme listesi (`fault_optimizer`) örtük yüzey motoruna bağlı değildir.
- Fay–kontak “kesişim”, örneklenmiş mesh köşe noktalarının geometrik yakınlığıdır.
- Aday ilişkiler jeolog onayı olmadan kesin sayılmaz.
- Parça birleştirme yalnızca **0.1 m** uç çakışması ile yapılır.

Kaynak belgeler:

- **`docs/SAHA_README.md`** — yeraltı okuma, MRS vs ham DXF, uç birleşme, dip kuralları (önce bunu oku)
- `PROJECT_MEMORY.md` — anlık hedef (şimdi V0.8 kapısı)
- `docs/archive/` — tamamlanmış V0.5–V0.7.5 roadmap / prompt kuyrukları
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

### Taşınabilir paket (`build_portable.ps1`)

```powershell
.\build_portable.ps1
```

Betik `dist_portable/` altına çevrimdışı çalıştırılabilir paket üretir.
Duman kontrolü: paketteki Python ile `pytest -k "not test_server"` (veya kısa smoke)
ve arayüzün `127.0.0.1:8080` üzerinden açılması. Sunucuyu ajan oturumunda
başlatmayın; paket dumanını ayrı süreçte doğrulayın.

## Ana API

- `POST /api/model/build` (opsiyonel `holdout_z`) · `GET /api/model/meshes`
- `POST /api/correlate` · `POST /api/level-set/save` · `GET /api/level-sets`
- `POST /api/export/filtered-dxf` · `POST /api/export/model-faults`
