# Saha okuma, DXF ve birleşme — kalıcı not

Bu dosya, jeolog–geliştirici konuşmalarında kilitlenen **saha gerçeğini** tutar.
Amaç: aynı konuları her oturumda yeniden tartışmamak. Yeni ajan / geliştirici
önce bunu, sonra `PROJECT_MEMORY.md` okusun.
Tamamlanmış V0.5–V0.7.5 planları: `docs/archive/`.

Son güncelleme: 2026-12-07

---

## 1. Yeraltında süreksizlik nasıl okutulur?

1. Jeolog ilgili **aynaya** iner; kağıt üzerine **ayna haritası** çizer.
2. Harita teknikeri **total station** ile jeologun gösterdiği süreksizlikleri
   (fay veya kontak) **nokta nokta** okur.
3. Aynı aynada örneğin 5 fay + 1 kontak varsa: önce fay1 nokta nokta bitirilir,
   sonra sıradaki yapıya geçilir.
4. Noktalar bilerek seçilir: sonuç 3B uzayda **doğrultu ve eğim** verebilecek
   bir geometri oluşsun.
5. Bu yüzden **tek bir fay veya kontak birden fazla çizgi/segment** olabilir.
   Bu hata değil; düzlemi kuran parçalardır.

### Cihaza / DXF’e ne yazılır?

- Total station’a “bu segment aynı fay ID” türü meta veri **girilmez**.
- DXF’e kaydederken esas ayrım **layer**:
  - fay → fay layer (`FAY`, örnek setlerde `FAY_HAT` / `FAY_TEKIL` vb.)
  - kontak → kontak layer (`KONTAK`, `KONTAK_HAT` / `KONTAK_TEKIL` vb.)
- Parçaların “aynı yapı” sayılması **uç çakışması** ile olur; sahada ID birleşimi yok.

---

## 2. Hesap uzayda mı, galeri mi?

**Hesap 3B uzayda yapılır.** Strike / dip / mesafe / örtük yüzey için üretim
galerisi enkesiti (5×5, 8×5, …) **girdi parametresi değildir**.

- Galeri, çoğu yeraltı işinde **okuma ortamı / kot iş akışı**dır
  (`level_sets`, aynı-kat QA).
- Dip eşiğini “galeri yüksekliği”ne kilitlemek **yanlış bağkurmadır**.
- Dar Z’li veya 2 noktalı ham segmentlerde PCA dip’inin anlamsız olması,
  galeri yüzünden değil; **örnekleme parçası henüz düzlem kurmadığı** içindir.

---

## 3. Uç birleşme (kilitli kural)

| Kural | Değer | Nerede |
|--------|--------|--------|
| Uç çakışma toleransı | **0.1 m** | `trace_grouping._COINCIDENT_ENDPOINT_M` |
| DXF `LINE` zinciri | **0.1 m** | `export_json._LINE_JOIN_TOLERANCE_M` |
| `FAY_ETIKET` eşleme | **0.05 m** | `export_json._FAULT_LABEL_TOLERANCE_M` (ayrı kural; etiket–hat) |

Neden 0.1 m? Total station nokta kayması olabilir; 0.05 m sahada sıkı kalır.

- Uçlar ≤ 0.1 m → birleşebilir (aynı layer).
- Yakın ama uçları değmeyen / ayrı düzlem izleri **birleşmez**.
- Birleşme sonrası yönelim yeniden hesaplanır (`analyze_fault_orientation`).

---

## 4. Ham DXF vs `samples/*_gruplu.dxf` — Datamine **MRS**

### MRS nedir?

Datamine Studio’da **MRS** = komut `merge-string-segments`
([Studio RM command help](https://docs.dataminesoftware.com/StudioRM/Latest/command_help/merge-string-segments.htm)).

- Seçili string **segmentlerini**, uçları çakışıyorsa **tek string** yapar.
- Özellikle CAD/DXF’ten gelen “her parça ayrı segment” verisini yeniden
  polyline haline getirmek içindir.
- Kenar attribute’ları birleşince korunmayabilir; attribute saklamak için
  `merge-string-segments-attrib` ayrı komuttur.
- Bu projedeki `trace_grouping.merge_coincident_endpoints` (0.1 m) aynı
  jeolojik/CAD ihtiyacın yazılım içi karşılığıdır.

### Samples nasıl üretildi?

Ham fay/kontak DXF’leri Datamine’de açılıp **MRS** uygulandıktan sonra
`samples/fay_gruplu.dxf` ve `samples/kontak_gruplu.dxf` olarak kaydedildi.
Bu yüzden samples, arşiv kot string’lerinden **bilerek farklıdır**.

| Özellik | Ham / arşiv (`D:\arşiv\dxf\levels\…`) | Samples (`*_gruplu.dxf`, MRS sonrası) |
|---------|--------------------------------------|----------------------------------------|
| Tipik entity | Çok sayıda 2 noktalı `POLYLINE` (+ çoğu dosyada `POINT`) | Daha az, **çok noktalı** `POLYLINE` |
| Layer | Çoğunlukla tek `FAY` / `KONTAK` | `FAY_HAT` + `FAY_TEKIL` + `FAY_ETIKET` (kontakta `KONTAK_*`) |
| Saha etiketi TEXT | Yok | Var (`G1 98/82` gibi strike/dip metni) |
| Örnek sayım (1115 fay vs fay_gruplu) | 3554 polyline, **hepsi 2 nokta** | 55 polyline: 38× `FAY_HAT` (çoğu ≥3 nokta), 17× `FAY_TEKIL` (2 nokta) |
| Enrich (ham) | Çoğu `plan_strike_only` | `FAY_HAT` → düzlem/PCA + etiket karşılaştırması mümkün |

`FAY_TEKIL` / `KONTAK_TEKIL`: MRS ile birleştirilmeyen (veya birleşmeye
uygun olmayan) **iki noktalı** izler; düzlem korelasyonuna girmezler.

### Ne için hangi dosya?

- **Arşiv ham string:** üretim birleşme + `plan_strike` → merge → PCA yolu
- **Samples gruplu:** etiket eşleme, PCA–saha doğrulama, katman sözleşmesi QA

Yönelim kuralı değişmez: nihai dip **birleşmiş** (MRS veya kod içi 0.1 m)
3B izde; ham 2 noktalı `plan_strike_only` tek başına dik dip değildir.

### Dip kaynağı sözlüğü (ortak kod: `backend/modeling/dip_source.py`)

| Kod | Anlam |
|-----|--------|
| `FIELD` | `FAY_ETIKET` / Datamine ölçü |
| `PCA` | Birleşmiş / yeterli 3B bulut sonrası düzlem |
| `PLAN_STRIKE` | Yalnız gidiş; dip yok |
| `NONE` | Yönelim yok |
| Status `READY` / `NEEDS_DIP` | Dip kullanılabilir mi |

Export (`DIP_SRC`), örtük motor ve UI bilgi kartı aynı sözlüğü kullanır.
Örtük modele `PLAN_STRIKE` / `NEEDS_DIP` **dik dip olarak zorlanmaz**.
`POST /api/model/build` yanıtında `intake.rejected*` (birleşme/dip elenenleri)
ve `skipped*` (motor atlamaları) ayrı listelenir; UI durum satırında özetlenir.

**Katlar arası PRO:** Yalnız **farklı** `level_set_id` ve Z’ye göre **komşu**
set çiftleri arasında çalışır (ör. 1100↔1115, 1115↔1130; 1100↔1130 doğrudan
yok). Aynı set içi yeniden N×N yapılmaz — aksi halde binlerce temsilci tarayıcıyı
dondurur (“sayfa yanıt vermiyor”).

**Basit UI (Üretim sekmesi):** 1) DXF aç → 2) kotları seç + birleştir →
3) üç çıktı: 3B yüzey/WF, katlar arası string+WF DXF, Model Faults CSV.
Eski laboratuvar kontrolleri “Gelişmiş laboratuvar” altındadır.

`fault_orientation._MIN_Z_SPAN_M = 0.5` **düzlem kalitesi** kapısıdır;
galeri yüksekliği değildir. Değiştirmek ayrı bilinçli karardır (`plane_analysis`
dokunulmaz; oryantasyon eşiği dikkatli ele alınır).

---

## 5. Veri konumları

| Yer | Ne için |
|-----|---------|
| `samples/fay_gruplu.dxf`, `kontak_gruplu.dxf` | **MRS uygulanmış** gruplu iz + etiket; QA / birim test |
| `samples/har*.jpeg` | Ayna / saha görselleri |
| `D:\arşiv\dxf\` | **Ham** kot string paketleri (MRS öncesi; 2 noktalı segment ağırlıklı) |
| `data/imports/` | Uygulamanın aktif seçili DXF’leri |

Önce `samples/` (MRS’li QA); üretim birleşme davranışı için arşiv ham DXF.

---

## 6. Sürüm çerçevesi (konuşuldu, kilit özeti)

| Sürüm | Ne |
|--------|-----|
| V0.6 | Yapısal okuma, aday ilişkiler |
| V0.7 | Örtük yüzey + kat QA + Datamine ön-veri export |
| **V0.7.5** | Saha güvenilirliği: dip dürüstlüğü, QA dili, export ayrımı, hold-out, skipped — **jeolojik ontoloji yok** |
| V0.8 | Birimli kontak, devam/kesme/sonlanma ayrımı, onaylı kesmenin motora bağlanması |

V0.7.5 ürün cümlesi: *Yüzey ve Datamine köprüsü sahada yalan söylemesin.*

Ayrıntılı maddeler (arşiv): `docs/archive/ROADMAP_V075.md`.

### V0.7.5 varsayılanlar (itiraz edilmezse böyle)

- Hold-out mesafe eşiği: **5 m**; fail → **uyarı + mesh göster** (gizleme değil)
- Onay: mevcut `/api/reviews`; ayrı level-set onay UI’si yok (V0.8’e bırakılabilir)
- Export “hazır iz”: dip `READY`/`FIELD`/`PCA` + `level_sets` temsilcileri; Starts/Stops aday kalır
- Kesme listesi (`fault_optimizer`) motora **otomatik bağlanmaz** (V0.8)

---

## 7. Bilinçli sınırlar (yinelemeyelim)

- Üretilen yüzey litoloji / tenör / kaynak modeli değildir.
- Atım yoksa yer değiştirme **0 m**; uzunluktan yaş üretilmez.
- Fay–kontak “kesişim” raporu = örneklenmiş mesh köşe yakınlığı; ötelenme ölçülmez.
- Aday devam ≠ doğrulanmış devam; `AUTO_MERGED` inceleme / temsilci üretimidir.
- `plane_analysis.py`, `parser.py`, `importer.py` dokunulmaz.
- Test: `.\.venv\Scripts\python.exe -m pytest`; `test_server` ve sunucu başlatma yok.

---

## 8. Bu dosya ne zaman güncellenir?

Yalnızca saha iş akışı, MRS/ham DXF ayrımı, birleşme toleransı, dip kaynağı
sözlüğü veya “galeri ≠ dip eşiği” gibi **domain kuralları** değişince.
Checklist arşivi: `docs/archive/`; anlık hedef: `PROJECT_MEMORY.md` (V0.8).
