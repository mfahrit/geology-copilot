# ROADMAP V07: 3B Örtük Jeolojik Modelleme Motoru (LoopStructural Entegrasyonu)

## 1. Mimari Konumlandırma ve Mevcut Yapıyla Uyum
Mevcut `GEOLOGY-COPILOT` mimarisinde DXF ayrıştırma (`backend/dxf/`), PCA tabanlı düzlem/yönelim hesaplama (`backend/analysis/plane_analysis.py`, `fault_orientation.py`) ve yapısal ilişki analizi (`geological_relations.py`, `fault_correlation.py`) halihazırda tamamlanmıştır.

**V07 Hedefi:** 
`data/faults.json`, `data/contacts.json` (veya `data/geology.sqlite3`) üzerinden gelen ~100+ fay ve kontak verisini **LoopStructural** motoruna besleyerek 3B yüzey mesh'leri üretmek, bu çıktıları `backend/server.py` üzerinden `frontend/js/app.js` (Plotly 3D) arayüzüne ve ajanlara (`chief_geologist.py`, `fault_agent.py`, `contact_agent.py`) sunmaktır.

**Not:** Proje Python 3.12 (`python-3.12.8-embed-amd64.zip` / `.venv`) kullanmaktadır. Bağımlılıkları `requirements.txt` ve `build_portable.ps1` uyumluluğunu bozmadan yönetin.

---

## 2. Eklenecek Yeni Modüller (`backend/modeling/`)
Mevcut klasör yapısını bozmadan yalnızca aşağıdaki modülleri ekleyin:

```text
backend/
├── modeling/
│   ├── __init__.py
│   ├── data_adapter.py       # faults.json / contacts.json / SQLite -> LoopStructural girdi dönüşümü
│   ├── fault_optimizer.py    # 100+ fay için ellipsoid etki alanı ve hiyerarşi filtresi
│   ├── implicit_engine.py    # LoopStructural GeologicalModel kurulumu ve çözücü (FDI/PLI)
│   └── mesh_serializer.py    # Üretilen 3B isosurface mesh'lerini Plotly / JSON / VTK formatına çevirme
tests/
├── test_implicit_engine.py   # Motor birim testleri
└── test_fault_optimizer.py   # 100+ fay performans ve etki alanı testleri
```

---

## 3. Geliştirme Adımları (Milestones)

### Adım 1: Veri Adaptörü ve Seyreltme (`backend/modeling/data_adapter.py`)
- [ ] `backend/loaders/geology_loader.py` ve `backend/models/` (`Fault`, `Contact`, `Feature`) yapılarını kullanarak SQLite veya JSON'daki zenginleştirilmiş (`enrichment.py`) verileri oku.
- [ ] **Nokta Seyreltme (Downsampling):** `spatial_metrics.py` veya `scipy.spatial.distance` kullanarak her bir fay ve kontak izi üzerindeki noktaları minimum mesafe eşiğine göre (örn. `min_spacing = 2.0m`) seyrelt.
- [ ] `plane_analysis.py` ve `fault_orientation.py` tarafından hesaplanmış olan normal vektörleri (`nx, ny, nz` veya `dip / dip_direction`) LoopStructural'ın beklediği `(X, Y, Z, nx, ny, nz, feature_name, val)` DataFrame formatına dönüştür.

### Adım 2: 100+ Fay İçin Etki Alanı ve İlişki Optimizasyonu (`backend/modeling/fault_optimizer.py`)
- [ ] **Lokal Etki Alanı (Fault Ellipsoid):** 100 fayın tamamının tüm sahayı deforme etmesini önlemek için, her fayın `spatial_metrics.py` içindeki gerçek uzunluk/uzanım metriklerine göre `major_axis`, `intermediate_axis` ve `minor_axis` değerlerini dinamik hesapla.
- [ ] **Hiyerarşi ve Kesme İlişkileri:** `geological_relations.py` ve `fault_correlation.py` çıktılarından faydalanarak;
  - Fayları büyüklük/önem derecesine göre **Ana Faylar (Primary)** ve **İkincil Faylar (Secondary)** olarak sınıflandır.
  - Sadece bounding box'ları fiziksel olarak kesişen fay çiftleri için `model.add_fault_relationship()` çağrısı üret (tam matris çarpımından kaçın).

### Adım 3: Çekirdek Modelleme Motoru (`backend/modeling/implicit_engine.py`)
- [ ] Tüm fay ve kontakların koordinat sınırlarından (`min/max X, Y, Z`) otomatik `origin` ve `maximum` değerlerini hesaplayıp `LoopStructural.GeologicalModel` başlat.
- [ ] Fayları (`create_and_add_fault`) ve kontakları (`create_and_add_foliation`) yapılandırılabilir enterpolasyon parametreleriyle (`interpolatortype="FDI"` veya `"PLI"`, `nelements=...`) modele ekle.
- [ ] **ROI (Alt Bölge) Desteği:** Kullanıcının tüm maden/saha yerine sadece belirli bir galeri veya kot aralığını (`bounding_box` filtresi) hızlıca modelleyebilmesi için bölgesel filtreleme parametresi ekle.
- [ ] Hata toleransı: Yetersiz noktaya sahip veya düzlem uydurulamayan unsurları loglayıp atla, motorun çökmesini engelle.

### Adım 4: Mesh Serileştirme, API ve Ajan Entegrasyonu (`mesh_serializer.py` & `server.py`)
- [ ] `mesh_serializer.py`: LoopStructural tarafından üretilen 3B yüzey mesh'lerini (`vertices` ve `faces`/`triangles`) `frontend/js/vendor/plotly.min.js` (`Mesh3d` trace formatı) ile doğrudan çizilebilir hafif JSON yapısına dönüştür.
- [ ] `backend/server.py`:
  - `POST /api/model/build`: Seçili fay/kontak veya ROI için 3B modeli çalıştıran endpoint.
  - `GET /api/model/meshes`: Hesaplanan 3B fay ve kontak yüzeylerini frontend'e dönen endpoint.
- [ ] **Ajan Entegrasyonu (`backend/agents/`):** `chief_geologist.py`, `fault_agent.py` ve `contact_agent.py` ajanlarının, 3B model sonuçlarından (örneğin bir fayın hangi kotlarda hangi kontağı kestiği bilgisinden) sorgulama yapabilmesi için özet metrik fonksiyonları sağla.

---

## 4. Cursor İçin Çalışma Kuralları
1. **Mevcut Kodu Tekrarlama:** DXF okuma, PCA normal hesabı ve mesafe metrikleri için `backend/analysis/` altındaki mevcut fonksiyonları (`plane_analysis.py`, `spatial_metrics.py`, `geological_relations.py`) yeniden yazma, doğrudan import et.
2. **Mevcut Testleri Koru:** `pytest` suite'indeki (`tests/`) 25 mevcut test dosyasının tamamı yeşil kalmalıdır.
3. **Bağımlılık Yönetimi:** Yeni paketleri (`LoopStructural`, `scipy`, `pandas` vb.) `requirements.txt` dosyasına ekle ve `.venv` ortamında Python 3.12 uyumluluğunu doğrula (`build_portable.ps1` paketleme sürecini göz önünde bulundur).
4. **İlk Adım:** Önce `CLAUDE.md`, `PROJECT_CONTEXT.md` ve `backend/analysis/geological_relations.py` ile `backend/models/fault.py` dosyalarını okuyarak mevcut veri şemasını doğrula, ardından `backend/modeling/data_adapter.py` dosyasını oluştur.
