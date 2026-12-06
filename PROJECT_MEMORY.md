# GEOLOGY COPILOT

## PROJE AMACI

DXF dosyalarından fay ve kontak izlerini okuyup yapısal analiz yapmak
ve bu izlerden 3B örtük yüzey üretmek.

Üretilen yüzey bir litoloji, tenör veya kaynak modeli değildir.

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
- `trace_grouping.py` — yalnızca uçları çakışan izler birleşir (0.05 m).
  Motora en fazla 60 fay ve 30 kontak girer
- `level_association.py` — kot bantlarıyla devam adayı
  (galeri: 6 m, sonra 6–20 m, sonra 20–40 m; açık ocak ve bölgesel profiller var)
- `POST /api/model/build`, `GET /api/model/meshes`

V0.7 görev kuyruğu (`PROMPT_QUEUE_V07.md`) 1–5 tamamlandı.
Sonraki jeolojik iş bu kuyruğun dışındadır ve henüz başlanmamıştır.

---

## JEOLOJİK DURUM (BİLİNÇLİ SINIRLAR)

Bunlar eksiktir; kod bunları varmış gibi sunmaz:

- Kontak birimi, sınır tipi ve stratigrafik sıra çoğu izde boştur.
  Skaler değer yoksa `val = 0` yazılır. Gençleşme ve tavan/taban yoktur.
- Fay atımı nitelikte yoksa varsayılan yer değiştirme 1 m'dir.
  Kayma yönü ve fay türü (normal / ters / doğrultu) yoktur.
- `optimize_faults` genç fayı kısa izden türetir ve devam adayını kesme
  ilişkisi gibi listeler. Bu liste jeolojik yaş değildir ve
  `ImplicitModelEngine.build` onu kullanmaz.
- Tek normal, iz boyunca her noktaya uygulanır. Yatay galeri izinde
  PCA eğimi fay eğimi olmayabilir; güvenilir eğim saha etiketinden gelir.
- Etiketsiz ana faylar `computed_unvalidated` kalır.
- Bir kotu dışarıda bırakıp yüzeyi oraya tahmin eden sınama yoktur.

Korelasyon kuralları duruyor:

- Strike, dip ve dip direction aday üretiminin temel parametreleridir.
- Devam adayı; doğrultu benzerliği, eğim benzerliği ve Z kotu birlikte
  bakılarak önceliklenir.
- `HIGH_PROBABILITY_CONTINUATION` inceleme önceliğidir, doğrulanmış devam değildir.
- Fay–kontak yakınlığı tek başına kesişme veya ötelenme kanıtı değildir.

Koordinat: ITRF96 / TM30, metre, Z yukarı. Düşey datumin adı belirtilmez.
Farklı referanslar birbirine dönüştürülmez.

---

## ŞU ANKİ HEDEF

Örtük yüzeyi jeolojik modele yaklaştırmak. Sıra:

1. Kontağa birim çifti, sınır tipi ve gençleşme tarafı; skaler değer buradan gelsin.
2. Atım ve kayma karakteri yoksa yer değiştirme uydurulmasın.
3. Devam, kesme ve sonlanma ayrı ilişki olsun. Yaş, iz uzunluğundan yazılmasın.
4. Z açıklığı eğimi taşımayan galeri izinde PCA eğimi bastırılsın.
5. Tutulan bir kota karşı yüzey tahmini.

---

## KRİTİK KURALLAR

- Çalışan PCA koduna dokunma (`plane_analysis.py`).
- Çalışan DXF parser koduna dokunma (`parser.py`, `importer.py`).
- Büyük refactor yapma. Yeni iş `backend/modeling/` altında kalsın.
- Küçük adım, test geçmeden sonraki işe geçme.
- Terminalde yalnızca `.\.venv\Scripts\python.exe` / `pytest`.
  `backend.server` başlatma, `test_server.py` çalıştırma.
