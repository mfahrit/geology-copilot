## V0.6 Güncel Uygulama Planı (Saha Jeoloğu İş Akışına Göre)

### Aşama 1 & 2 — Datamine Etiket Eşleme & 3B Düzlem Doğrulama [TAMAMLANDI]
- [x] `FAY_ETIKET` (`Strike/Dip`) okuması ve ortak vertexlerde `distance_plus_sequence_tiebreak` eşleşmesi (38/38).
- [x] `FAY_TEKIL` (17 adet 2 noktalı iz) ayrımı.
- [x] Python SVD düzlem hesabı ile Datamine yönelimleri arasında `0.577°` medyan doğruluk.
- [x] Kontak (`K001–K005`) 3B PCA yönelimi, dar Z aralığı (`>= 0.5 m`) koruması ve dikey düzlem dar açı (`acute_plane_angle_deg`) düzeltmesi.

### Aşama 3 — Kademeli Devamlılık Korelasyonu (Önce Aynı Kot, Sonra Alt-Üst Kot) [TAMAMLANDI]
- [x] **1. Öncelik (`PRIORITY_1_SAME_LEVEL_CONTINUATION`):** Aynı galeri katında (`|ΔZ| <= 4.0 m`) uç uca/yakın (`<= 10.0 m`) ve doğrultusu uyumlu (`<= 20°`) devam eden fay-fay (33 çift) ve fay-kontak (14 çift) adaylarını bağla.
- [x] **2. Öncelik (`PRIORITY_2_CROSS_LEVEL_CONTINUATION`):** Alt ve üst katlar arasında (`|ΔZ| > 4.0 m`, `1120m ↔ 1135m`) düzlem izdüşümü (`<= 15.0 m`) ve doğrultusu (`<= 20°`) tutan devam adaylarını bağla (62 fay-fay, 22 fay-kontak).
- [x] **3. Uzak Yapılar (`LEAVE_TO_GEOLOGIST`):** Mesafe ve açı sınırlarının dışındaki uzak yapıları sistem tahmine boğmadan doğrudan jeolog kararına bırak (608 fay-fay, 239 fay-kontak).

### Aşama 4 — 3B Arayüz Güncellemesi & Taşınabilir Paket Yenileme [TAMAMLANDI]
- [x] `frontend/js/app.js` (`index.html` ve `style.css` ile birlikte) içinde yeni öncelik etiketlerini (`1. Sıra: Aynı Kat Devam`, `2. Sıra: Alt-Üst Kat Devam`, `Uzak / Jeolog Kararı`) rozet ve gizle/göster filtresi olarak göster.
- [x] Güncel V0.6 kodları, arayüz ve veri dosyaları `dist_portable/` paketine aktarılıp `python_portable` smoke testiyle doğrulandı.
