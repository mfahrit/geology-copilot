# DXF Fault / Contact Analysis Tool (Geology Copilot)

## Proje Amacı
DXF dosyalarından fay ve kontak geometrilerini okuyarak jeolojik analiz ve 3B örtük modelleme yapmak.

## Mevcut Durum
Çalışıyor (V0.6 Tamamlandı):
- DXF okuma ve katman ayrıştırma (`backend/dxf/`)
- Fault ve Contact tespiti (`backend/models/`, `backend/loaders/`)
- PCA Plane Fitting, Strike / Dip / Dip Direction hesaplama (`backend/analysis/`)
- Fay korelasyonu ve yapısal ilişkiler (`fault_correlation.py`, `geological_relations.py`)

Aktif Hedef (V0.7):
- `backend/modeling/` altında LoopStructural tabanlı 3B yüzey modelleme motoru.

## Proje Yapısı
backend/
  ├── dxf/          (DOKUNMA)
  ├── analysis/     (DOKUNMA)
  ├── models/
  ├── loaders/
  ├── agents/
  └── modeling/     (V0.7 Yeni Motor Katmanı)
frontend/
tests/
data/

## Geliştirme Kuralları
1. Çalışan PCA (`plane_analysis.py`) ve DXF parser (`parser.py`, `importer.py`) kodlarına DOKUNMA.
2. Büyük refactor yapma; yeni özellikleri `backend/modeling/` altında modüler olarak ekle.
3. Sadece ilgili görevde belirtilen dosyaları incele, tüm repository'i tarama.
4. `PROMPT_QUEUE_V07.md` içindeki görevleri yürütürken her görev öncesi 3 maddelik kısa plan yaz, ardından doğrudan kod değişikliklerini uygula ve `pytest` ile doğrula.
5. Terminal komutlarında yalnızca aktif Python 3.12 ortamını (`.\.venv\Scripts\python.exe` / `pytest`) kullan; sunucuyu (`backend.server`) başlatma ve `test_server.py` çalıştırma.

## Tercihler ve Öncelikler
- Küçük, test odaklı adımlar (Testler geçmeden sonraki göreve geçme).
- Öncelik sırası: 1. Doğruluk, 2. Kararlılık, 3. Bakım kolaylığı, 4. Performans, 5. Görsellik.
