# PROMPT QUEUE — V0.7.5 (Saha Güvenilirliği Köprüsü)

**Kaynak:** `docs/archive/ROADMAP_V075.md` | **Durum:** tamamlandı (2026-12-07).  
**Hedef:** V0.7.5 kalan adımlarını (B, C, D, F) tamamlamak.  
**Çalışma Şekli:** Ajan her görevi sırayla uygular, doğrulama testini çalıştırır, yeşil olmadan bir sonraki göreve geçmez.

---

## GENEL KURALLAR (TÜM ADIMLAR İÇİN GEÇERLİ)

1. **Dokunulmaz Dosyalar:** `backend/analysis/plane_analysis.py`, `backend/dxf/parser.py`, `backend/dxf/importer.py` dosyalarında değişiklik yapma.
2. **Kapsam:** Büyük refactor yapma; yeni iş mantığını `backend/modeling/` (+ gerekli ise `server.py` ve `frontend/`) altında tut.
3. **Saha Kuralları:** Uç birleşme toleransı `0.1 m` kilitlidir. Onaysız aday ilişki kesin sayılmaz. Jeolojik ontoloji (birim, atım, yaş) ekleme (V0.8 işidir).
4. **Test ve Sunucu:** Terminalde yalnızca `.\.venv\Scripts\python.exe` kullan. `backend.server` başlatma ve `test_server.py` çalıştırma.

---

## GÖREV 1 — Adım B: Kat QA Akışı (`cross_level_reps` Uyarı ve Dil Netliği)

### Bağlam
`same_level_only` → `level-set/save` → `cross_level_reps` akışında kullanıcı henüz hiç kat seti kaydetmeden katlar arası korelasyon çalıştırırsa sessiz boş sonuç yerine açık bir yönlendirme görmelidir. Ayrıca arayüzde onaylanmamış hiçbir aday ilişki "doğrulandı" veya "kesin" gibi görünmemelidir.

### Yapılacaklar
1. `backend/modeling/level_sets.py` ve `backend/server.py` içinde `POST /api/correlate` isteği `mode="cross_level_reps"` ile çağrıldığında, kayıtlı hiç `level_set` yoksa yanıta anlamlı bir uyarı mesajı/alanı (ör. `warning` veya `warnings` listesi) ekle.
2. `frontend/js/app.js` içindeki korelasyon ve QA metinlerini kontrol et; `/api/reviews` üzerinden onaylanmamış hiçbir ilişkinin *"doğrulandı"*, *"kesin"* veya *"onaylı"* dilini taşımadığından emin ol (yalnızca *"aday"* / *"inceleme önceliği"* ifadelerini kullan).
3. `tests/test_level_sets.py` dosyasına boş `level_set` ile `cross_level_reps` çağrısı yapıldığında uyarı üretildiğini doğrulayan birim testlerini ekle.

### Kabul & Doğrulama
- [ ] `.\.venv\Scripts\python.exe -m pytest tests/test_level_sets.py` yeşil.

---

## GÖREV 2 — Adım C: Export — Onaylı / Aday Ayrımı

### Bağlam
Datamine Studio RM ve filtreli DXF çıktıları sahada ön-veri olarak kullanılır. Hazır izler ile henüz incelenmemiş aday kesme/devam ilişkileri dosya içinde net ayrılmalıdır.

### Yapılacaklar
1. `backend/modeling/model_faults_export.py` içinde Studio RM CSV çıktısında "hazır iz" (`DIP_SRC` değeri `READY`/`FIELD`/`PCA` olan izler + kayıtlı `level_sets` içindeki `AUTO_MERGED` temsilciler) ile henüz incelenmemiş aday `Starts`/`Stops` ilişkilerini net bir sütun/etiket ayrımıyla sun. Kesin kesme, yaş veya atım bilgisi yazma.
2. `backend/modeling/filtered_dxf_export.py` içinde dışa aktarılan zip arşivine `JOINED_*` (0.1 m uç birleşmesi yapılmış izler) ve `TRACE_*` katmanlarının anlamını ve ön-veri sınırlarını açıklayan kısa bir `README.txt` dosyası ekle.
3. `tests/test_model_faults_export.py` ve `tests/test_filtered_dxf_export.py` dosyalarını bu kurallara göre güncelle.

### Kabul & Doğrulama
- [ ] `.\.venv\Scripts\python.exe -m pytest tests/test_model_faults_export.py tests/test_filtered_dxf_export.py` yeşil.

---

## GÖREV 3 — Adım D: Tutulan-Kot (Hold-out) Kalite Kapısı

### Bağlam
Üretilen örtük yüzeyin, eğitimde kullanılmayan bir kot penceresindeki gerçek saha izlerine ne kadar yaklaştığını ölçen nesnel bir kalite kapısı gereklidir.

### Yapılacaklar
1. `backend/modeling/data_adapter.py`, `backend/modeling/implicit_engine.py` ve `backend/server.py` (`POST /api/model/build`) üzerinde opsiyonel bir `holdout_z` (ör. `[z_min, z_max]` kot aralığı) parametresi ekle. Bu aralığa düşen izleri yüzey eğitiminden (LoopStructural girişinden) hariç tut.
2. Üretilen 3B yüzey mesh'i ile dışarıda bırakılan (tutulan) izlerin noktaları arasındaki en kısa mesafeleri hesapla. Build yanıtına `holdout_qa` özeti ekle (`min_m`, `mean_m`, `max_m`, `threshold_m: 5.0`, `status: "pass" | "fail"`). `holdout_z` verilmezse `holdout_qa: null` dönsün.
3. `frontend/js/app.js` içinde `holdout_qa.status === "fail"` durumunda 3B mesh'i gizleme; modeli çizmeye devam ederken ekranda belirgin bir sarı uyarı mesajı göster.
4. `tests/test_implicit_engine.py` ve `tests/test_data_adapter.py` dosyalarına tutulan-kot filtreleme ve `pass`/`fail` eşik testlerini ekle.

### Kabul & Doğrulama
- [ ] `.\.venv\Scripts\python.exe -m pytest tests/test_implicit_engine.py tests/test_data_adapter.py` yeşil.

---

## GÖREV 4 — Adım F: Dokümantasyon ve V0.7.5 Kapanışı

### Bağlam
Kod değişiklikleri tamamlandıktan sonra saha sınır kuralları kullanıcı arayüzüne ve proje belgelerine işlenerek V0.7.5 sürümü kapatılır.

### Yapılacaklar
1. `README.md` ve `frontend/index.html` (uygun bilgi/özet alanı) içine şu dört saha sınır cümlesini net biçimde ekle:
   - Kesme listesi örtük yüzey motoruna bağlı değildir.
   - Kesişim, örneklenmiş köşe noktalarının geometrik yakınlığıdır.
   - Aday ilişkiler jeolog onayı olmadan kesin sayılmaz.
   - Parça birleştirme yalnızca 0.1 m uç çakışması ile yapılır.
2. `README.md` içerisine `build_portable.ps1` için kısa bir kullanım/duman testi notu ekle.
3. `PROJECT_MEMORY.md` ve `Project_map.txt` dosyalarını V0.7.5 tamamlandı olarak güncelle ve V0.8 (birimli kontak / ontoloji) kapısını işaretle.

### Kabul & Doğrulama
- [ ] `.\.venv\Scripts\python.exe -m pytest -k "not test_server"` tüm testler yeşil.



