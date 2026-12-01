# GEOLOGY COPILOT - VERI MODELI ## 
Temel Prensip 
Sisteme giren her veri ortak bir veri modeline dönüştürülür. 
Kaynak: 
- DXF 
- Datamine 
- CSV 
- Drillhole 
- PDF 
- Excel 
fark etmez. 
Tüm veriler aynı yapıya dönüştürülür. 

-------------------------------------------------- 

## Fault 
Zorunlu Alanlar 
id 
type 
layer 
source_file 
vertex_count 
geometry 
attributes 
relations 
spatial_reference

Örnek 
{ 
"id": "F001", 
"type": "Fault", 
"layer": "FAY_HAT", 
"source_file": "fay_gruplu.dxf", 
"vertex_count": 15, 
"geometry": {}, 
"attributes": {}, 
"relations": [],
"spatial_reference": {
  "crs": "ITRF96 / TM30",
  "horizontal_units": "m",
  "vertical_units": "m",
  "elevation_reference": "sea level (specific datum unspecified)",
  "sources_share_reference": true,
  "axes": {
    "x": "easting",
    "y": "northing",
    "z": "elevation",
    "positive_x": "east",
    "positive_y": "north",
    "positive_z": "up"
  }
}
}

 -------------------------------------------------- 
 
 ## Contact 
 
 Örnek 
 { 
 "id": "K001", 
 "type": "Contact", 
 "layer": "KONTAK_HAT", 
 "source_file": "kontak_gruplu.dxf", 
 "vertex_count": 12, 
 "geometry": {}, 
 "attributes": {}, 
 "relations": [],
 "geological_context": {
   "unit_a": null,
   "unit_b": null,
   "contact_type": null,
   "stratigraphic_order": null,
   "interpretation_status": "unclassified"
 },
 "spatial_reference": {
   "crs": "ITRF96 / TM30",
   "horizontal_units": "m",
   "vertical_units": "m",
   "elevation_reference": "sea level (specific datum unspecified)",
   "sources_share_reference": true,
   "axes": {
     "x": "easting",
     "y": "northing",
     "z": "elevation",
     "positive_x": "east",
     "positive_y": "north",
     "positive_z": "up"
   }
 }
 } 
 
 -------------------------------------------------- 
 
 ## Geometry 
 Örnek 
 { 
 "type": "POLYLINE", 
 "points": [ [X,Y,Z] ],
 "z_source": "vertex_coordinate"
 } 

 DXF export su anda `POLYLINE` ve `LWPOLYLINE` entity'lerini destekler.
 `LWPOLYLINE` icin Z, entity elevation degerinden gelir ve `z_source` bunu belirtir.
 
 -------------------------------------------------- 
 
 ## Attributes 
 Jeolojik özellikler burada tutulur. 
 
 Örnek 
 { 
 "strike": 45, 
 "dip": 70, 
 "dip_direction": 135, 
 "confidence": 0.92 
 } 
 
 -------------------------------------------------- 

  Fault oryantasyon analizi `strike`, `dip` ve `dip_direction` degerlerini
  uretebilir. `FAY_HAT` icin `FAY_ETIKET` TEXT olcumundeki ilk aci sag el
  kuralina gore dogrultu, ikinci aci egimdir; `field_code`,
  `datamine_strike`, `datamine_dip` ve
  `datamine_dip_direction = (datamine_strike + 90) % 360` olarak saklanir.
  `field_comparison_status=compared` oldugunda `datamine_dip_error_deg`,
  `datamine_dip_direction_error_deg` ve `angular_error_deg` raporlanir.
  Sonuncusu, PCA ve Datamine saha duzlemlerinin yukari bakan birim normalleri
  arasindaki 3B acidir.
 `orientation_status=computed_unvalidated`, PCA algoritmasinin bagimsiz genel
 dogrulamasinin yapilmadigini belirtir; varsa saha karsilastirmasi ayri alanda
 sunulur. `orientation_quality` oranlari guven olasiligi degildir. Yetersiz veya
 kollinear noktalar `not_computed` olarak isaretlenir; bu durumda acisal hata
 hesaplanmaz.

 Iki noktalı `FAY_TEKIL` geometrileri `attributes.is_single_trace=true` ile
 isaretlenir ve duzlem korelasyonu adaylarina katilmaz.
 
 ## Relations 
 
 Nesneler arası ilişki bilgileri. 
 
 Örnek 
 [ "F002", "K012" ] 

 Korelasyon adaylari `relations` listesine otomatik eklenmez. Aday raporu
 strike/dip/dip direction farklarini ve geometrik uzakliklari ayri kanitlar olarak
 sunar; jeolog onayi gelmeden kesin iliski sayilmaz.
 Tum ana fay ciftleri aday olarak korunur. `HIGH_PROBABILITY_CONTINUATION`
 yalnizca inceleme onceligini belirtir: centroid kot farki en az 8 m, strike ve
 dip farklari en fazla 25 derece, iki PCA duzleminin diger centroidlere olan
 3B dik uzakliklarinin kucugu en fazla 5 m olmalidir. Saha dogrultu/egim
 olcumleri iki fayda da varsa yonelim farkinda kullanilir; yoksa iki PCA tahmini
 kullanilir. Bu siniflandirma otomatik jeolojik iliski veya dogrulanmis devam
 anlami tasimaz.

 Contact litoloji/birim ve kontak yorumlari kaynak veride yoksa null ve
 `unclassified` olarak kalir. Fay-contact yakinligi da tek basina kesisme veya
 jeolojik iliski kaniti sayilmaz.
 
 -------------------------------------------------- 
 
 ## Kurallar 
 1. Tüm koordinatlar XYZ tutulacaktır. 
 2. Geometri geometry nesnesi içinde saklanacaktır. 
 3. Ham DXF bilgisi Agent'lara verilmez. 
 4. Agent'lar sadece ortak veri modelini kullanır. 
 5. Gelecekteki tüm veri kaynakları aynı modele dönüştürülür.
 6. Yeni DXF ciktisi kaynak entity turunu ve Z degerinin kaynagini korur.
 7. Kaynaklar ITRF96 / TM30, metre ve ortak deniz seviyesi referansinda
    tanimlanmistir; dusel datumin kesin adi bilinmediginden bu bilgi acikca
    belirtilir, farkli referans sistemleri arasinda donusum yapilmaz.
 8. En az iki nokta cizgisel geometriyi korur; uc nokta tek basina duzlem
    oryantasyonunu garanti etmez.
 9. `FAY_ETIKET` eslesmesi XYZ mesafesi `<0.05 m` kosulunu saglamalidir. Mesafe
    eslesmesi birden fazla poliline icin esit oldugunda, modelspace ardicikligi
    tie-break olarak kullanilir ve `match_method` kaydedilir.