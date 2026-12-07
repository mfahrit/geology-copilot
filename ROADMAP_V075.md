# ROADMAP V0.7.5 — Saha güvenilirliği köprüsü

Durum: **taslak (saha modeli netleşti; kalan açık sorular aşağıda)**.  
Kod adımları, işaretli açık sorular kilitlenmeden veya “varsayılan kabul” ile
ilerlenmeden başlamaz. Uç birleşme **0.1 m** uygulandı.

Amaç: V0.7 örtük yüzey + kat QA + Datamine export’u sahada **yalan söylemeden**
kullanılabilir hale getirmek. Yeni jeolojik ontoloji (birim, yaş, devam/kesme)
yoktur; o iş V0.8’dedir.

Ürün cümlesi: *“Yüzey ve Datamine köprüsü sahada yalan söylemesin.”*

---

## 0. Saha okuma modeli (kilitlendi)

Yeraltı süreksizlik DXF’i şöyle üretilir:

1. Jeolog aynada kağıt harita çizer.
2. Harita teknikeri total station ile gösterilen fay/kontağı **nokta nokta** okur.
3. Aynı aynada birden fazla yapı varsa sıra ile okunur (önce fay1, sonra …).
4. Noktalar, 3B’de **doğrultu + eğim** verecek geometri kuracak şekilde seçilir.
5. Cihaza “aynı fay ID” girilmez. DXF’e yazılırken yalnız **layer**
   (`FAY` / `KONTAK`; örnek setlerde ayrıca `FAY_HAT` / `FAY_TEKIL` vb.).
6. Bir fay/kontak bu yüzden **birden fazla çizgi/segment** olabilir.
7. Parçaların birleşmesi **uç çakışması** ile olur (tolerans **0.1 m**,
   total station nokta kayması payı). Yakın ama ucu değmeyen izler birleşmez.

Doğrulama (2026-12-07, örnek + arşiv):

| Kaynak | Gözlem |
|--------|--------|
| `samples/*_gruplu.dxf` | Ham DXF’e Datamine **MRS** (`merge-string-segments`) uygulanmış; `FAY_HAT`+etiket, `FAY_TEKIL` |
| `D:\arşiv\dxf\levels\1115\*_fay` | MRS **öncesi** ham: ~3554× **2 noktalı** `FAY`; etiket yok |
| Aynı ham dosya, kod içi merge 0.1 m | 3554 → ~882 birleşmiş string (MRS’nin yazılım karşılığı) |
| `1115` / `1055` enrich (ham) | Neredeyse hepsi `plan_strike_only` — **birleşme öncesi** 2 nokta düzlem vermez |

Sonuç: Analiz **uzayda** yapılır; “galeri enkesiti” dip eşiği değildir.
Kritik adım, yönelimi **uç birleşmesinden sonra** (veya yeterli 3B nokta
bulutunda) hesaplamaktır. Ham 2 noktalı `plan_strike_only` nihai dip değildir.

Referans veri: `samples/` önce; yetmezse `D:\arşiv\dxf\` (kot klasörleri).

---

## 1. Sınırlar

### Bu sürümde yapılır
- Dip kaynağı dürüstlüğü (birleşmiş iz + FIELD hiyerarşisi; sahte dip yok)
- Kat QA akışının uçtan uca netleşmesi (aday ≠ onay)
- Export’ta onaylı / aday ayrımı
- Tutulan-kot (hold-out) kalite kapısı
- Motor giriş disiplini + `skipped` görünürlüğü
- Taşınabilir paket / kısa kullanım notu sertleştirme
- Uç birleşme 0.1 m (trace_grouping + DXF LINE zinciri) — **kısmen yapıldı**

### Bu sürümde yapılmaz (V0.8)
1. Kontak birim çifti, sınır tipi, gençleşme → skaler
2. Devam / kesme / sonlanma ayrı ilişki modeli; motora onaylı kesme bağlama
3. Atım / kinematik / yaş sırası / litoloji hacmi
4. `fault_optimizer` kesme listesini otomatik `add_fault_relationship`

### Çalışma kuralları
1. `plane_analysis.py`, `parser.py`, `importer.py` dokunulmaz
2. Büyük refactor yok; iş `backend/modeling/` (+ gerekirse `server.py` / `frontend` / `export_json` toleransı)
3. `pytest` geçmeden sonraki adım yok; `test_server` ve sunucu yok
4. Terminal: `.\.venv\Scripts\python.exe`

---

## Adım A — Dip dürüstlüğü (birleşmiş iz)

**Gerekçe:** Total station parçaları birleşmeden çoğu zaman 2 noktalıdır;
PCA/dip burada anlamsızdır. Birleşmiş (veya zaten yeterli) 3B izde düzlem
hesabı yapılır. `FAY_ETIKET` / Datamine ölçü varsa dip kaynağı `FIELD` olur.

### Yapılacaklar
1. Ortak dip kaynağı sözlüğü (export + motor + UI aynı):
   - `FIELD` — saha etiketi
   - `PCA` — birleşmiş / ≥3 nokta + yeterli 3B açıklık sonrası düzlem
   - `PLAN_STRIKE` — yalnız gidiş; dip yok (ham segment veya yetersiz bulut)
   - `NONE` / `NEEDS_DIP` — eğim kullanılamaz
2. Yönelim hesabı / model girişi **uç birleşmesi (0.1 m) sonrası** sonucu esas alır
   (`select_model_traces` / `merge_coincident_endpoints` yolu güçlendirilir)
3. `plan_strike_only` veya `NEEDS_DIP` iz **dik dip uydurmaz**; örtük modele
   dip’siz zorlanmaz (mevcut `_modelable` ile uyumlu tutulur / boşluklar kapatılır)
4. Galeri enkesiti (5×5 / 8×5) **eşik olarak kullanılmaz**

Not: `fault_orientation._MIN_Z_SPAN_M` (0.5 m) düzlem kalitesi kapısıdır;
galeri yüksekliği değildir. Değiştirmek ayrı karar ister (`analysis/` dikkat).

### Kabul
- [ ] Arşiv tipi 2 noktalı zincir birleşince (yeterli 3B ise) `PCA` / computed dip üretebilir
- [ ] Birleşmemiş 2 noktalı iz modele dik dip sokmaz
- [ ] `FIELD` izinde dip korunur; `DIP_SRC` API/CSV/UI’da aynı anlam
- [ ] İlgili pytest yeşil

### Muhtemel dosyalar
`trace_grouping.py`, `data_adapter.py`, `model_faults_export.py`,
`implicit_engine.py`, `frontend/js/app.js`, testler

### Durum
- [x] Uç toleransı 0.1 m (`trace_grouping`)
- [x] DXF `LINE` zinciri toleransı 0.1 m (`export_json._LINE_JOIN_TOLERANCE_M`)
- [x] DIP_SRC sözlüğü (`backend/modeling/dip_source.py` + export/motor/UI)
- [x] Birleşme-sonrası yönelim yolu (merge → `dip_src`; plan_strike modele girmez)

---

## Adım B — Kat QA akışı (aday ≠ onay)

### Yapılacaklar
1. `same_level_only` → `level-set/save` → `cross_level_reps` zinciri net
2. Onaysız aday “doğrulandı” dilini taşımasın
3. Boş set / oryantasyon eksik uyarıları tutarlı

### Kabul
- [ ] Set yokken `cross_level_reps` anlamlı uyarı
- [ ] Review’suz ilişki kesin sayılmaz
- [ ] İlgili pytest yeşil

### Açık soru
- V0.7.5 onayı yalnız mevcut `/api/reviews` mi? **Varsayılan öneri: evet**
  (ayrı level-set onay UI’si V0.8’e bırakılabilir)

---

## Adım C — Export: onaylı / aday ayrımı

### Yapılacaklar
1. Model Faults zip: hazır iz vs aday Starts/Stops net ayrık
2. Filtreli DXF: `JOINED_*` / `TRACE_*` anlamı dokümante; karışmasın
3. Yaş/atım yazılmaz

### Kabul
- [ ] README + sütun/layer ayrımı testle sabit
- [ ] pytest yeşil

### “Onaylı iz” varsayılanı (inceleme)
**(b)+(level_set):** dip’i `READY`/`FIELD`/`PCA` olan izler + kayıtlı
`AUTO_MERGED` temsilciler. Kesin kesme yok.

---

## Adım D — Tutulan-kot (hold-out)

### Yapılacaklar
1. Build’de tutulan kot penceresi eğitimden çıksın
2. Tutulan izlere mesafe özeti; `pass|fail`
3. Fail: **sarı uyarı + mesh yine göster** *(varsayılan öneri; gizleme sert)*

### Açık soru
- Mesafe eşiği: varsayılan **5 m** (ölçek profiline bağlanabilir)

---

## Adım E — Motor giriş + skipped

1. `NEEDS_DIP` / `plan_strike_only` / `FAY_TEKIL` politikası Adım A ile aynı — **yapıldı**
2. Build yanıtında `intake` (elenen) + `skipped` (+ `*_by_reason`) — **yapıldı**
3. UI kısa özet (`formatModelBuildStatus`) — **yapıldı**

---

## Adım F — Paket / doküman

1. `build_portable.ps1` duman notu
2. Sınır cümleleri README + UI (kesme listesi motora bağlı değil; kesişim =
   köşe yakınlığı; aday ≠ onay; birleşme = uç 0.1 m)
3. `PROJECT_MEMORY` / `Project_map` V0.7.5 bitince güncelle

---

## Önerilen sıra

| Sıra | Adım | Not |
|------|------|-----|
| 1 | A | LINE 0.1 + DIP_SRC; birleşme sonrası yönelim |
| 2 | E | A’ya bağlı |
| 3 | B | A ile paralel olabilir |
| 4 | C | B’nin “onaylı” varsayılanı ile |
| 5 | D | A + E sonrası |
| 6 | F | en sonda |

---

## Kalan netleştirme (ihtiyacında kullanıcı)

Varsayılanlarla ilerlenebilir; itiraz edilirse durulur:

1. Hold-out eşiği 5 m ve fail = uyarı (gizleme değil) — **varsayılan**
2. Onay = mevcut reviews; level-set ayrı UI yok — **varsayılan**
3. Onaylı export = READY dip + level_set temsilci — **varsayılan**
4. `_MIN_Z_SPAN_M = 0.5` düzlem kapısı kalsın mı — **şimdilik evet** (galeri değil)

Saha modeli ve uç 0.1 m **kilitli**.
