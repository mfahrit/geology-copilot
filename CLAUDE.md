# DXF Fault / Contact Analysis Tool (Geology Copilot)

## Proje Amacı
DXF fay ve kontak izlerinden yapısal analiz ve 3B örtük yüzey üretmek.
Yüzey bir litoloji, tenör veya kaynak modeli değildir.

## Mevcut Durum
V0.6–V0.7.5 tamam: yapısal okuma, örtük yüzey, kat QA, Datamine ön-veri,
dip dürüstlüğü, hold-out kapısı ve saha sınır dili bağlı.
Saha okuma / birleşme kuralları: `docs/SAHA_README.md` (önce bunu oku).
Anlık hedef: `PROJECT_MEMORY.md` (V0.8 kapısı). Tamamlanmış planlar: `docs/archive/`.

- DXF, PCA (strike / dip / dip direction), saha etiketi karşılaştırması ve aday ilişkiler duruyor.
- `backend/modeling/` LoopStructural yüzeyini kuruyor: seyreltme, etki elipsoidi, FDI/PLI, ROI, mesh, uç birleştirme (en fazla 60 fay / 30 kontak), kot bantlı devam adayı, hold-out.
- `POST /api/model/build` ve `GET /api/model/meshes` bağlı.
- Kesme listesi (`fault_optimizer.py`) motora uygulanmıyor. Atım yoksa yer değiştirme 0 m. Kontak skalerı boşsa 0.
- Fay–kontak kesişimi, mesh köşe noktalarının yakınlığıdır.
- Filtreli DXF ve Model Faults CSV export ön-veridir; yaş/atım uydurulmaz.

Aktif hedef V0.8 jeolojik iskelettir (henüz başlanmadı):
birimli kontak, devam/kesme/sonlanma ayrımı, onaylı kesmenin motora bağlanması.

## Proje Yapısı
backend/
  ├── dxf/          (DOKUNMA)
  ├── analysis/     (DOKUNMA: plane_analysis.py ve mevcut metrikler)
  ├── models/
  ├── loaders/
  ├── agents/
  ├── database/
  └── modeling/     (yeni jeolojik iş buraya)
frontend/
tests/
data/

## Geliştirme Kuralları
1. `plane_analysis.py`, `parser.py` ve `importer.py` dosyalarına dokunma.
2. Büyük refactor yapma. Yeni iş `backend/modeling/` altında, mevcut veri modeli üzerinden gelsin.
3. Yalnızca görevin dosyalarına bak. Tüm depoyu tarama.
4. Kod değişikliğinden önce 3 maddelik kısa plan yaz. Yalnızca o dosyaları değiştir. `pytest` geçmeden sonraki işe geçme.
5. Terminalde yalnızca `.\.venv\Scripts\python.exe` ve `pytest` kullan. `backend.server` başlatma. `test_server.py` çalıştırma.

## Tercihler ve Öncelikler
Küçük, test odaklı adımlar.
Sıra: 1. Doğruluk, 2. Kararlılık, 3. Bakım kolaylığı, 4. Performans, 5. Görsellik.
