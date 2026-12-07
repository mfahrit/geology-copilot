# GEOLOGY COPILOT

## PROJE AMACI

DXF dosyalarından fay ve kontak izlerini okuyup yapısal analiz yapmak
ve bu izlerden 3B örtük yüzey üretmek.

Üretilen yüzey bir litoloji, tenör veya kaynak modeli değildir.

### Saha okuma (özet)

Kalıcı metin: **`docs/SAHA_README.md`**.
Ayna haritası → total station nokta nokta → DXF’te yalnız layer (`FAY`/`KONTAK`).
Aynı süreksizlik birden fazla segment olabilir; birleşme **uç 0.1 m**
(Datamine **MRS** = `merge-string-segments`; `samples/*_gruplu` MRS sonrası,
`D:\arşiv\dxf` ham). Yönelim birleşmiş 3B geometride (ve varsa `FAY_ETIKET`).
Galeri enkesiti dip eşiği değildir.

---

## TAMAMLANANLAR

### V0.6 — Yapısal okuma ve aday ilişkiler

- DXF okuma ve katman ayrıştırma (`backend/dxf/`)
- Fault ve Contact tespiti (`backend/models/`, `backend/loaders/`)
- PCA düzlem uydurma, strike / dip / dip direction (`backend/analysis/`)
- `FAY_ETIKET` saha ölçüsü ile PCA karşılaştırması
- `FAY_TEKIL` (iki noktalı iz) ayrımı; bu izler düzlem korelasyonuna girmez
- Fay–fay devam adayları ve fay–kontak geometrik yakınlık
  (`fault_correlation.py`, `geological_relations.py`)
- Adaylar jeolog onayı olmadan kesin ilişki sayılmaz
- Belirleyici ajan raporları (`backend/agents/`)

### V0.7 — Örtük yüzey motoru (mühendislik tamam)

`backend/modeling/` altında LoopStructural yüzeyi kuruluyor:

- `data_adapter.py` — 2 m seyreltme ve `(X, Y, Z, nx, ny, nz, feature_name, val)`
- `fault_optimizer.py` — iz uzunluğuna göre etki elipsoidi; medyan uzunlukla
  PRIMARY / SECONDARY. Kesme listesi üretir; motora bağlı değildir
- `implicit_engine.py` — FDI/PLI, model kutusu, ROI, hatalı izi atlama
- `mesh_serializer.py` — Plotly `mesh3d`; fay–kontak “kesişim”i örneklenmiş
  köşe noktalarının yakınlığıdır
- `trace_grouping.py` — yalnızca uçları çakışan izler birleşir (0.1 m;
  total station nokta kayması payı).
  Motora en fazla 60 fay ve 30 kontak girer
- `level_association.py` — kot bantlarıyla devam adayı
  (galeri: ±5 m aynı kat; katlar arası Datamine FNG yüz açısı + PRO Relative ≤15 m;
  sonra 15–40 m basamak; standart saha profili ayrı)
- `POST /api/model/build`, `GET /api/model/meshes`

V0.7 görev kuyruğu (`docs/archive/PROMPT_QUEUE_V07.md`) 1–5 tamamlandı.

### V0.7 sonrası — Kat QA ve Datamine ön-veri (tamam)

Jeolojik model sırasına girmeden saha QA / export bağlandı:

- `level_sets.py` — aynı-kat `AUTO_MERGED` temsilci + yalnız izler; SQLite kayıt
- `level_card.py` — galeri kartı; cevher sınırı notundan hw/fw okuma
- `filtered_dxf_export.py` — filtreli string + wireframe DXF zip
- `model_faults_export.py` — Studio RM Model Faults CSV zip
  (`FAULTID`, `DIP`, `DIPDIRN`, aday Starts/Stops)
- API: `GET /api/level-card`, `GET /api/level-sets`, `POST /api/level-set/save`,
  `POST /api/correlate`, `POST /api/export/filtered-dxf`,
  `POST /api/export/model-faults`
- Akış: aynı-kat korelasyon → `level_sets` → seçilen setlerde
  yalnız katlar arası PRO (`mode=cross_level_reps`)

---

## JEOLOJİK DURUM (BİLİNÇLİ SINIRLAR)

Bunlar eksiktir; kod bunları varmış gibi sunmaz:

- Kontak birimi, sınır tipi ve stratigrafik sıra çoğu izde boştur.
  Skaler değer yoksa `val = 0` yazılır. Gençleşme ve tavan/taban yoktur.
- Fay atımı nitelikte yoksa yer değiştirme uydurulmaz (0 m).
  Kayma yönü ve fay türü (normal / ters / doğrultu) yoktur.
- `optimize_faults` genç fayı kısa izden türetir ve devam adayını kesme
  ilişkisi gibi listeler. Bu liste jeolojik yaş değildir ve
  `ImplicitModelEngine.build` onu kullanmaz.
- Tek normal, iz boyunca her noktaya uygulanır. Yatay galeri izinde
  PCA eğimi fay eğimi olmayabilir; güvenilir eğim saha etiketinden gelir.
- Etiketsiz ana faylar `computed_unvalidated` kalır.
- Model Faults / filtreli DXF çıktısı ön-veridir; RM’de jeolog onayı gerekir.
  Traces `EXPORT_ROLE=PREPARED|HOLD_DIP`; relations `CANDIDATE_RELATION`.

Korelasyon kuralları duruyor:

- Strike, dip ve dip direction aday üretiminin temel parametreleridir.
- Devam adayı; doğrultu benzerliği, eğim benzerliği ve Z kotu birlikte
  bakılarak önceliklenir.
- `HIGH_PROBABILITY_CONTINUATION` inceleme önceliğidir, doğrulanmış devam değildir.
- Fay–kontak yakınlığı tek başına kesişme veya ötelenme kanıtı değildir.

Koordinat: ITRF96 / TM30, metre, Z yukarı. Düşey datumin adı belirtilmez.
Farklı referanslar birbirine dönüştürülmez.

---

### V0.7.5 — Saha güvenilirliği köprüsü (tamam)

- DIP_SRC sözlüğü (`FIELD` / `PCA` / `PLAN_STRIKE` / `NONE`) + birleşme sonrası yönelim
- Kat QA: boş `level_set` ile `cross_level_reps` uyarı; aday ≠ onay dili
- Export: hazır iz vs aday Starts/Stops (`EXPORT_ROLE`); filtreli DXF `README.txt`
- Hold-out kot kapısı (`holdout_z`, eşik 5 m; fail = sarı uyarı, mesh kalır)
- Motor `intake` / `skipped` görünürlüğü

Arşiv: `docs/archive/ROADMAP_V075.md`, `docs/archive/PROMPT_QUEUE_V075.md`.

---

### V0.8 — Jeolojik iskelet (tamam)

- Kontak birim / sınır / gençleşme yalnız UI (`contact-context`, 1A); DXF’ten birim yok
- `val` skalerı `stratigraphic_order`’dan; yoksa 0
- `relation_kind` önerisi (2B): CONTINUATION / TRUNCATION / TERMINATION
- İncelemede kind düzeltilebilir; `accept` + TRUNCATION → motor `add_abutting_fault`
- Optimizer listesi motora otomatik bağlanmaz; atım uydurma yok (0 m)

Arşiv: `docs/archive/ROADMAP_V08.md`, `docs/archive/PROMPT_QUEUE_V08.md`.

---

## ŞU ANKİ HEDEF

V0.8 tamam. Sonraki sürüm ihtiyaca göre açılır (litoloji hacmi / kinematik / yaş motoru
bilinçli olarak V0.8 dışı bırakıldı).

---

## KRİTİK KURALLAR

- Çalışan PCA koduna dokunma (`plane_analysis.py`).
- Çalışan DXF parser koduna dokunma (`parser.py`, `importer.py`).
- Büyük refactor yapma. Yeni iş `backend/modeling/` altında kalsın.
- Küçük adım, test geçmeden sonraki işe geçme.
- Terminalde yalnızca `.\.venv\Scripts\python.exe` / `pytest`.
  `backend.server` başlatma, `test_server.py` çalıştırma.
