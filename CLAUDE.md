# DXF Fault / Contact Analysis Tool (Geology Copilot)

## Proje Amacı
DXF fay ve kontak izlerinden yapısal analiz ve 3B örtük yüzey üretmek.
Yüzey bir litoloji, tenör veya kaynak modeli değildir.

## Mevcut Durum
V0.6 yapısal okuma ve V0.7 örtük yüzey motoru çalışıyor.
Ayrıntı `PROJECT_MEMORY.md` ve `ROADMAP_V07.md` içindedir.

- DXF, PCA (strike / dip / dip direction), saha etiketi karşılaştırması ve aday ilişkiler duruyor.
- `backend/modeling/` LoopStructural yüzeyini kuruyor: seyreltme, etki elipsoidi, FDI/PLI, ROI, mesh, uç birleştirme (en fazla 60 fay / 30 kontak), kot bantlı devam adayı.
- `POST /api/model/build` ve `GET /api/model/meshes` bağlı.
- Kesme listesi (`fault_optimizer.py`) motora uygulanmıyor. Atım yoksa yer değiştirme 1 m. Kontak skalerı boşsa 0.
- Fay–kontak kesişimi, mesh köşe noktalarının yakınlığıdır.

Aktif hedef, `PROJECT_MEMORY.md` sırasıdır. Jeolojik model işi henüz başlanmamıştır:
birimli kontak, uydurma atımın kalkması, devam ile kesmenin ayrılması,
yatay galeri izinde PCA eğiminin bastırılması, tutulan kota karşı yüzey sınaması.

## Proje Yapısı
backend/
  ├── dxf/          (DOKUNMA)
  ├── analysis/     (DOKUNMA: plane_analysis.py ve mevcut metrikler)
  ├── models/
  ├── loaders/
  ├── agents/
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
