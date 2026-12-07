# ROADMAP V07: 3B Örtük Jeolojik Modelleme Motoru

Durum: mühendislik + kat QA / Datamine export tamam. Çıktı 3B yüzey ve
ön-veri paketidir. Litoloji hacmi, atım modeli ve yaş sırası bu sürümde yoktur.
Sonraki jeolojik iş listenin sonunda durur ve henüz başlanmamıştır.

## 1. Mimari konum

DXF (`backend/dxf/`), PCA (`plane_analysis.py`, `fault_orientation.py`) ve
V0.6 ilişki analizi (`geological_relations.py`, `fault_correlation.py`) duruyor.
V0.7 bunları `backend/modeling/` üzerinden LoopStructural'a ve Datamine
ön-veri export'una bağlar.
Python 3.12 (`.venv`). Sunucu örtük model, kat setleri ve export uçlarını verir.
Baş jeolog raporu kesişim özetini `model_derived` olarak yazar.

## 2. Modüller

```text
backend/modeling/
├── data_adapter.py         # seyreltme ve LoopStructural sütunları
├── fault_optimizer.py      # etki elipsoidi ve kesme listesi (motora bağlı değil)
├── implicit_engine.py      # GeologicalModel, FDI/PLI, ROI
├── mesh_serializer.py      # Plotly mesh3d ve köşe-noktası yakınlığı
├── trace_grouping.py       # uç çakışmasıyla birleştirme, 60/30 tavan
├── level_association.py    # kot bantlı devam adayı (FNG-PRO + basamak)
├── level_sets.py           # aynı-kat AUTO_MERGED temsilci + SQLite
├── level_card.py           # galeri kartı / cevher sınırı notu
├── filtered_dxf_export.py  # filtreli string + wireframe DXF zip
└── model_faults_export.py  # Studio RM Model Faults CSV zip
```

## 3. Tamamlanan adımlar

### Adım 1 — Veri adaptörü [TAMAMLANDI]

- Fault / Contact izleri `min_spacing = 2.0 m` ile seyreltilir.
- Yönelim `(X, Y, Z, nx, ny, nz, feature_name, val)` olur.
- `val` yoksa ve `stratigraphic_order` boşsa skaler 0 yazılır.

### Adım 2 — Etki alanı [TAMAMLANDI, KISMİ BAĞLI]

- `major_axis` iz uzunluğunun yarısıdır. Ara eksen, varsa eğim ve Z açıklığından
  inen eğim yarıçapıdır. Küçük eksen ara eksenin 0.1 katıdır.
- Bu yarıçaplar `create_and_add_fault` çağrısına girer.
- PRIMARY / SECONDARY medyan iz uzunluğudur.
- Kesme listesi yalnız kesişen kutular ve V0.6 öncelik 1–2 adayları içindir.
- `ImplicitModelEngine.build` bu listeyi `add_fault_relationship` ile uygulamaz.
- Kısa iz genç fay sayılır. Bu bir vekildir, saha yaşı değildir.

### Adım 3 — Motor [TAMAMLANDI]

- Origin / maximum, ROI sonrası kalan noktalardan, %10 pay ile hesaplanır.
- Fay: `create_and_add_fault`. Kontak: `create_and_add_foliation`.
- Enterpolatör FDI veya PLI, `nelements=1000`.
- Nitelikte `displacement` yoksa yer değiştirme uydurulmaz (0 m).
- Yönelimi veya geometrisi bozuk iz `skipped` listesine yazılır, motor düşmez.

### Adım 4 — Mesh, API, ajan [TAMAMLANDI]

- İzoyüzey `x, y, z, i, j, k` olur. NaN / Inf temizlenir.
- Fay–kontak çifti, örneklenmiş köşeler arasındaki en kısa mesafeyle eşlenir.
- Bu mesafe toleransın altındaysa rapor kesişim der. Ötelenme ölçülmez.
- Arayüzde 3B yüzey üretme bağlıdır.
- `POST /api/model/build`, `GET /api/model/meshes`.

### Adım 5 — İz birleştirme ve kot eşlemesi [TAMAMLANDI]

İlk planda yoktu; motorun ham DXF parçalarıyla çalışması için eklendi.

- Birleşme yalnız uçlar 0.1 m içindeyse olur. Yakın veya aynı düzlemdeki
  ayrı izler ayrı kalır.
- Örtük modele en uzun sonuçlardan 60 fay ve 30 kontak girer. Kalan iz yüzeye girmez.
- Devam adayı önce aynı kot (±5 m); katlar arası FNG (`set-face-angle`, dip veya 60°)
  + PRO (`project-string-at-angle`, Relative ≤15 m); sonra 15–40 m basamak.
  100 m ile 1000 m doğrudan eşlenmez.
- Ölçek profilleri: `acik_ocak_galeri`, `standart_saha`, `bolgesel_tektonik`.

### Adım 6 — Kat QA ve Datamine ön-veri [TAMAMLANDI]

V0.7 görev kuyruğunun dışında, motoru saha QA'ya bağlamak için eklendi.

- Aynı-kat korelasyon → `level_sets` SQLite temsilci kaydı
  (`AUTO_MERGED` + yalnız izler, birleşmiş polyline).
- Seçilen setlerde katlar arası PRO (`mode=cross_level_reps`).
- `GET /api/level-card`, `GET /api/level-sets`, `POST /api/level-set/save`.
- `POST /api/correlate` tembel / kot pencereli korelasyon.
- `POST /api/export/filtered-dxf` — filtreli string + wireframe DXF zip.
- `POST /api/export/model-faults` — Studio RM Model Faults CSV paketi
  (`FAULTID`, `DIP`, `DIPDIRN`, aday Starts/Stops; yaş/atım uydurulmaz).

## 4. Henüz başlanmayan jeolojik iş

Sıra `PROJECT_MEMORY.md` ile aynıdır. Ara köprü arşivde: `docs/archive/ROADMAP_V075.md`.

1. Kontak: birim çifti, sınır tipi (litoloji, faylı, uyumsuzluk, alterasyon, tenör),
   gençleşme tarafı. Skaler değer bu kayıttan gelsin. *(V0.8)*
2. Fay: atım ve kayma karakteri yoksa yer değiştirme yazılmasın. *(varsayılan 0 m — yapıldı)*
3. Devam, kesme ve sonlanma ayrı kalsın. Yaş, uzunluktan ve devam adayından üretilmesin.
   Kesme ilişkisi jeolog onayından gelsin. *(V0.8)*
4. Z açıklığı eğimi taşımayan galeri izinde PCA eğimi bastırılsın.
   Etiket yoksa iz yalnızca gidiş kısıtı olsun. *(→ V0.7.5 Adım A)*
5. Bir kot tutulup yüzeyin o izi tahmin etmesi sınansın. Tutmayan mesh gösterilmesin.
   *(→ V0.7.5 Adım D)*

## 5. Çalışma kuralları

1. PCA, DXF parser ve mevcut mesafe metrikleri yeniden yazılmaz.
2. `pytest` içinde `test_server` çalıştırılmaz. Sunucu başlatılmaz.
3. Yeni jeolojik alanlar `backend/modeling/` ve mevcut veri modeli üzerinden eklenir.
   `plane_analysis.py`, `parser.py`, `importer.py` değişmez.
