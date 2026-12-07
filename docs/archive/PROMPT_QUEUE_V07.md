# PROMPT QUEUE V0.7 — 3B Örtük Modelleme Motoru (LoopStructural Entegrasyonu)

## Görev 1: Veri Adaptörü ve Nokta Seyreltme [TAMAMLANDI]
- **İlgili Dosyalar:** `backend/models/fault.py`, `backend/models/contact.py`, `backend/analysis/spatial_metrics.py`, `backend/modeling/data_adapter.py` (yeni), `tests/test_data_adapter.py` (yeni)
- **Yapılacaklar:**
  1. `backend/modeling/` paketini oluştur (`__init__.py` dahil).
  2. `data_adapter.py` içinde mevcut `Fault` ve `Contact` nesnelerini okuyup, `scipy.spatial.distance` veya `spatial_metrics.py` kullanarak ardışık noktalar arasına minimum mesafe filtresi (`min_spacing=2.0` m) uygulayan seyreltme fonksiyonu yaz.
  3. Mevcut hesaplanmış yönelim (`strike`, `dip`, `dip_direction` veya normal vektör `nx, ny, nz`) değerlerini LoopStructural'ın beklediği `(X, Y, Z, nx, ny, nz, feature_name, val)` formatına dönüştür.
- **Doğrulama:** `pytest tests/test_data_adapter.py`

## Görev 2: 100+ Fay İçin Etki Alanı ve İlişki Optimizasyonu [TAMAMLANDI]
- **İlgili Dosyalar:** `backend/analysis/fault_correlation.py`, `backend/analysis/geological_relations.py`, `backend/modeling/fault_optimizer.py` (yeni), `tests/test_fault_optimizer.py` (yeni)
- **Yapılacaklar:**
  1. `fault_optimizer.py` içinde her fayın gerçek uzanım uzunluğuna göre lokal etki elipsoidi yarıçaplarını (`major_axis`, `intermediate_axis`, `minor_axis`) dinamik hesaplayan fonksiyon yaz (lokal fayların tüm modeli bozmasını engelle).
  2. Fayları büyüklüklerine göre `PRIMARY` (Ana) ve `SECONDARY` (İkincil) olarak sınıflandır; yalnızca 3B bounding box'ları kesişen ve V0.6 korelasyon onaylı fay çiftleri arasında kesme ilişkisi (overprinting) listesi üret.
- **Doğrulama:** `pytest tests/test_fault_optimizer.py`

## Görev 3: Çekirdek Örtük Modelleme Motoru (LoopStructural) [TAMAMLANDI]
- **İlgili Dosyalar:** `backend/modeling/implicit_engine.py` (yeni), `requirements.txt`, `tests/test_implicit_engine.py` (yeni)
- **Yapılacaklar:**
  1. `LoopStructural` bağımlılığını `requirements.txt` dosyasına ekle (Python 3.12 uyumlu).
  2. `implicit_engine.py` içinde veri sınırlarından otomatik `origin` ve `maximum` hesaplayarak `GeologicalModel` başlatan headless motor sınıfı yaz.
  3. Fayları (`create_and_add_fault`) ve kontakları (`create_and_add_foliation`) yapılandırılabilir enterpolasyonla (`FDI`/`PLI`) modele ekle; belirli bir galeri/kot aralığı için `roi_bbox` (alt bölge) filtresi ve hatalı geometrileri atlama (fallback) mekanizması ekle.
- **Doğrulama:** `pytest tests/test_implicit_engine.py`

## Görev 4: 3B Mesh Serileştirme ve Plotly JSON Çıktısı [TAMAMLANDI]
- **İlgili Dosyalar:** `backend/modeling/mesh_serializer.py` (yeni), `tests/test_mesh_serializer.py` (yeni)
- **Yapılacaklar:**
  1. Çözülen LoopStructural modelinden fay ve kontak izoyüzeylerini (`vertices`, `faces`) çıkaran fonksiyon yaz.
  2. Çıktıları `frontend/js/vendor/plotly.min.js` (`Mesh3d` formatı: `x, y, z, i, j, k`) ile doğrudan çizilebilecek hafif JSON sözlüğüne dönüştür; `NaN`/`Inf` temizliği yap.
- **Doğrulama:** `pytest tests/test_mesh_serializer.py`

## Görev 5: API Endpoint ve Ajan Raporlama Entegrasyonu [TAMAMLANDI]
- **İlgili Dosyalar:** `backend/server.py`, `backend/agents/chief_geologist.py`, `frontend/js/app.js`, `tests/test_implicit_engine.py`
- **Yapılacaklar:**
  1. `backend/server.py` içine `POST /api/model/build` (seçili ROI veya tüm saha için 3B model çalıştırma) ve `GET /api/model/meshes` (üretilen 3B yüzey mesh'lerini döndürme) uçlarını ekle.
  2. `chief_geologist.py` raporuna 3B modelden gelen fay-kontak kesişim özetini ekle.
  3. `frontend/js/app.js` içinde "3B Yüzeyleri Üret / Göster" butonu ve Plotly `mesh3d` katmanını bağla.
- **Doğrulama:** `pytest -k "not test_server"`

---

## Kuyruk sonrası (V0.7 mühendislik uzantısı) [TAMAMLANDI]

Görev 1–5 dışında, saha QA ve Datamine ön-veri için eklendi (ayrıntı `docs/archive/ROADMAP_V07.md` Adım 6):

- `level_association.py` / `level_sets.py` / `level_card.py`
- `filtered_dxf_export.py` · `POST /api/export/filtered-dxf`
- `model_faults_export.py` · `POST /api/export/model-faults`
- Tembel korelasyon: `POST /api/correlate`, `GET/POST` level-set uçları

Jeolojik model sırası (`PROJECT_MEMORY.md`) bu kuyruğun dışındadır ve henüz açılmamıştır.
