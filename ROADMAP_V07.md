# ROADMAP V07: 3B Örtük Jeolojik Modelleme Motoru

Durum: mühendislik adımları tamam. Çıktı 3B yüzeydir.
Litoloji hacmi, atım modeli ve yaş sırası bu sürümde yoktur.
Sonraki jeolojik iş listenin sonunda durur ve henüz başlanmamıştır.

## 1. Mimari konum

DXF (`backend/dxf/`), PCA (`plane_analysis.py`, `fault_orientation.py`) ve
V0.6 ilişki analizi (`geological_relations.py`, `fault_correlation.py`) duruyor.
V0.7 bunları `backend/modeling/` üzerinden LoopStructural'a bağlar.
Python 3.12 (`.venv`). Sunucu `POST /api/model/build` ve `GET /api/model/meshes`
ile mesh'i arayüze verir. Baş jeolog raporu kesişim özetini `model_derived`
olarak yazar.

## 2. Modüller

```text
backend/modeling/
├── data_adapter.py        # seyreltme ve LoopStructural sütunları
├── fault_optimizer.py     # etki elipsoidi ve kesme listesi (motora bağlı değil)
├── implicit_engine.py     # GeologicalModel, FDI/PLI, ROI
├── mesh_serializer.py     # Plotly mesh3d ve köşe-noktası yakınlığı
├── trace_grouping.py      # uç çakışmasıyla birleştirme, 60/30 tavan
└── level_association.py   # kot bantlı devam adayı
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
- Nitelikte `displacement` yoksa yer değiştirme 1.0 m'dir.
- Yönelimi veya geometrisi bozuk iz `skipped` listesine yazılır, motor düşmez.

### Adım 4 — Mesh, API, ajan [TAMAMLANDI]

- İzoyüzey `x, y, z, i, j, k` olur. NaN / Inf temizlenir.
- Fay–kontak çifti, örneklenmiş köşeler arasındaki en kısa mesafeyle eşlenir.
- Bu mesafe toleransın altındaysa rapor kesişim der. Ötelenme ölçülmez.
- Arayüzde 3B yüzey üretme bağlıdır.

### Adım 5 — İz birleştirme ve kot eşlemesi [TAMAMLANDI]

İlk planda yoktu; motorun ham DXF parçalarıyla çalışması için eklendi.

- Birleşme yalnız uçlar 0.05 m içindeyse olur. Yakın veya aynı düzlemdeki
  ayrı izler ayrı kalır.
- Örtük modele en uzun sonuçlardan 60 fay ve 30 kontak girer. Kalan iz yüzeye girmez.
- Devam adayı önce aynı kot (6 m), sonra 6–20 m, sonra 20–40 m.
  100 m ile 1000 m doğrudan eşlenmez.
- Ölçek profilleri: `acik_ocak_galeri`, `standart_saha`, `bolgesel_tektonik`.

## 4. Henüz başlanmayan jeolojik iş

Sıra `PROJECT_MEMORY.md` ile aynıdır.

1. Kontak: birim çifti, sınır tipi (litoloji, faylı, uyumsuzluk, alterasyon, tenör),
   gençleşme tarafı. Skaler değer bu kayıttan gelsin.
2. Fay: atım ve kayma karakteri yoksa 1 m yer değiştirme yazılmasın.
3. Devam, kesme ve sonlanma ayrı kalsın. Yaş, uzunluktan ve devam adayından üretilmesin.
   Kesme ilişkisi jeolog onayından gelsin.
4. Z açıklığı eğimi taşımayan galeri izinde PCA eğimi bastırılsın.
   Etiket yoksa iz yalnızca gidiş kısıtı olsun.
5. Bir kot tutulup yüzeyin o izi tahmin etmesi sınansın. Tutmayan mesh gösterilmesin.

## 5. Çalışma kuralları

1. PCA, DXF parser ve mevcut mesafe metrikleri yeniden yazılmaz.
2. `pytest` içinde `test_server` çalıştırılmaz. Sunucu başlatılmaz.
3. Yeni jeolojik alanlar `backend/modeling/` ve mevcut veri modeli üzerinden eklenir.
   `plane_analysis.py`, `parser.py`, `importer.py` değişmez.
