# Geology Copilot Roadmap

## Hedef

DXF kaynakli fay ve kontak geometrilerini izlenebilir, jeolojik olarak
dogrulanabilir 3B verilere donusturmek; fay korelasyonunu jeolog denetiminde
desteklemek.

## Jeolojik ilkeler

- Fay izi ile fay duzlemi ayni veri/yorum olarak kabul edilmez.
- XYZ koordinatlari koordinat sistemi, birim ve dusey datum bilgisiyle tutulur.
- Otomatik korelasyon, jeolog onayi olmadan kesin jeolojik yorum sayilmaz.
- Dogrulanmis PCA ve DXF parser davranisi regresyon testleri olmadan degistirilmez.
- Analiz sonucu, kaynak geometri ve kaynak bilgisi izlenebilir kalir.

## Asama 0 - Import temelini sabitle

Durum: Tamamlandi

- [x] `backend/dxf/importer.py` icindeki sozdizimi/girinti hatasini duzelt.
- [x] Fay ve kontak JSON ciktilarini gecici dizine yazan smoke test ekle.
- [x] `backend/dxf/export_json.py` tek disari aktarma mantigi olsun; eski
      `importer.py` fonksiyonlari uyumluluk sarmalayicilari olarak kalsin.
- [x] Fault ve Contact fixture'lari icin kararlilik ve veri semasi kontrollerini
      tamamla.

Kabul: Import modulu yuklenir; testler gercek ornek DXF'leri okur, ortak veri
modeline uygun, tekrarlanabilir JSON uretir ve mevcut `data/` dosyalarini
test amaciyla ezmez. `python -m backend.dxf.export_json` iki veri turunu da
ureten tek komut satiri girisidir.

## Asama 1 - Veri sozlesmesi ve geometri QA

Durum: Tamamlandi

- [x] CRS'yi ITRF96 / TM30 olarak, yatay/dikey birimleri metre, eksenleri
      Easting/Northing/Kot ve +Z yukari
      olarak kaydet.
- [x] Fault ve Contact DXF'lerinin ayni koordinat referansinda oldugunu kaydet.
- [x] Yukseklik referansini deniz seviyesi olarak kaydet; datumin kesin adi
      bilinmediginden acikca belirt.
- [x] Kaynak dosya, layer, DXF entity turu ve Z degerinin kaynagini koru.
- [x] Bos/bozuk XYZ degerlerini acik hata ile reddet; iki noktalik izi koru
      fakat duzlem oryantasyonu icin yeterli sayma.
- [x] `POLYLINE` ve `LWPOLYLINE` destekle; LWPOLYLINE Z degerini entity
      elevation alanindan alip test et.

Kabul: Her geometri konumu ve kaynagi acikca tanimlidir; gecersiz veri sessizce
analize girmez. Bu kaynaklar arasi ortak referans kaydedilmistir; baska bir
datum/CRS'e donusum, kesin datum bilgisi olmadan yapilmaz.

## Asama 2 - Oryantasyonun jeolojik dogrulamasi

Durum: Tamamlandi

- [x] Fay POLYLINE noktalarinin duzlem yuzeyi ornekleri oldugunu kaydet.
- [x] PCA'ya girmeden once en az uc nokta ve sayisal olarak kollinear olmama
      kosulunu denetle.
- [x] Strike/dip/dip direction degerlerini enrichment akisina ekle; kalitatif
      oranlari ve dogrulanmamis durumunu sakla.
- [x] Sonuclari bilinen saha olcumleriyle karsilastir (`FAY_ETIKET` Datamine
      olcumleriyle 38/38 ana fay karsilastirildi; medyan aci hatasi 0.577 derece).
- [x] Dogrulanmis PCA fonksiyonunu degistirmeden sentetik bilinen duzlem testleri
      ekle.

Kabul: Oryantasyon degerleri referans olcumlerle raporlanir; kararsiz girdiler icin
guven/kalite durumu vardir. Saha olcumleri gelene kadar sonuclar
`computed_unvalidated` olarak sunulur; kalite oranlari guven olasiligi degildir.

## Asama 3 - Aciklanabilir 3B fay korelasyonu

Durum: Dogrulama bekliyor

- [x] Paylasilan CRS yoksa karsilastirmayi reddet.
- [x] Strike/dip farki, 3B centroid/en yakin ornek mesafesi ve kot araligi farkini
      kanit olarak raporla.
- [x] Adaylari onayli iliskiye cevirme; hepsini jeolog incelemesine sun.
- [ ] Jeolog tarafindan etiketlenmis bir dogrulama setinde precision/recall ve
      yanlis eslesmeleri olc; esik/puanlama kalibrasyonu yap.

Kabul: Esiklerin jeolojik dayanagi ve dogrulama sonuclari belgelenmistir; her
eslesme girdilerine kadar izlenebilir. Dogrulama verisi olmadan adaylar
onceliklendirilmez ve otomatik iliski olusturulmaz.

## Asama 4 - Contact ve jeolojik baglam

Durum: Tamamlandi

- [x] Contact nesnelerine litoloji/birim, kontak turu ve stratigrafik baglam ekle.
- [x] Fay-contact yakinlik adaylarini otomatik iliskiye cevirmeden review icin
      sakla ve Contact yorum baglamini veritabaninda koru.
- [x] Fay-contact geometrik kesismelerini yakinlik adaylarindan ayir
      (`measure_polyline_intersection` ile 3B parca/uc mesafesi analizi: 8 kesisme,
      9 sonlanma, 75 yakinlik, 183 uzak aday).
- [x] Kesisme, sonlanma ve olasi yer degistirme iliskilerini jeolog onayina sun
      (`geometric_relation` ve `possible_offset_candidate` / `offset_evidence` alanlari
      `automatic_relation=False` ile rapor ve arayuzde sunulur).

Kabul: Contact cizgileri harita geometrisinin otesinde jeolojik birim sinirlari
olarak sorgulanabilir ve denetlenebilir.

## Asama 5 - Kalici saklama ve gorsel QA

Durum: Tamamlandi

- [x] Import gecmisi, kaynak ozeti, veri/algoritma surumu ve kullanici
      duzeltmelerini SQLite'ta sakla.
- [x] Yerel API'de veri, review karari ve Contact baglami okuma/yazma akislarini
      sagla ve test et.
- [x] Kaynak geometri ile analiz/korelasyon sonucunu gosteren etkilesimli QA
      arayuzunu tamamla.
- [x] 3B gorunum, kot/slice inceleme, layer filtreleme ve onay/ret arayuzu ekle.

Not: `frontend/index.html`, `frontend/css/style.css` ve `frontend/js/app.js`
uzerinden Plotly 3B sahne, katman filtreleri, kot dilimi (`level-slicer`),
inceleme butonlari (`/api/reviews`) ve kontak baglami formu calisir durumdadir.

Kabul: Bir yorum kaynagindan sonuca kadar yeniden olusturulabilir; jeolog sonucu
inceleyip duzeltebilir.

## Asama 6 - Ajan destekli raporlama

Durum: Tamamlandi - deterministik yerel raporlama

- [x] `fault_agent.py` ve `contact_agent.py` mevcut analiz kanitlarini
      aciklayan deterministik rapor iddialari uretir.
- [x] `chief_geologist.py` uzman raporunu birlestirir; her iddia feature ID ve
      hesaplanmis metriklerle baglantilidir.
- [x] Saha olcumu ve etiketli dogrulama olmadiginda belirsizligi acikca yazar;
      precision/recall degerlerini hesaplanmamis olarak `null` tutar.
- [x] Harici servis, model veya API anahtari kullanmaz; tekrarlanabilirlik
      asama testleriyle dogrulanir.

Kabul: Ajan raporu ayni veri uzerinde deterministik analizle celismez ve jeolog
tarafindan denetlenebilir.

## Kalan dis bagimliliklar

- Asama 3 icin etiketli korelasyon ciftleri ve jeolog review'i.

## v0.5 kapanis raporu

- Tamamlandi: Asama 0, 1 ve 6; Asama 4 veri modeli/review temeli; Asama 5
  kalici saklama ve API.
- Dogrulama bekliyor: Asama 2 saha oryantasyon olcumleri ve Asama 3 etiketli
  korelasyon verisi olmadan jeolojik performans onaylanamaz.
- Kismen tamamlandi: Asama 4 geometrik kesisim/sonlanma ayirimi; Asama 5
  etkilesimli frontend. `frontend/js/app.js` degistirilmedi.
- Gercek DXF verisiyle deterministik rapor denemesi: 55 fay, 5 Contact, 1.485
  fay adayi, 275 fay-Contact adayi ve 1.822 kanita bagli iddia.
- Dogrulama: `test_deterministic_agents.py` (4), `test_fault_correlation.py`
  (3), `test_geological_relations.py` (1) ve `test_server.py` (1) gecti.
