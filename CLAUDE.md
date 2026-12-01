# DXF Fault / Contact Analysis Tool

## Proje Amacı

DXF dosyalarından fay ve kontak geometrilerini okuyarak
jeolojik analiz yapmak.

## Mevcut Durum

Çalışıyor:

- DXF okuma
- Fault tespiti
- Contact tespiti
- PCA Plane Fitting
- Strike hesaplama
- Dip hesaplama
- Dip Direction hesaplama

## Proje Yapısı

backend/
frontend/
tests/
docs/
data/

## Geliştirme Kuralları

1. Çalışan PCA koduna dokunma.
2. Çalışan DXF parser koduna dokunma.
3. Önce plan çıkar.
4. Sonra kod öner.
5. Kullanıcı onayı olmadan büyük değişiklik yapma.
6. Büyük refactor yapma.
7. Sadece ilgili dosyaları incele.
8. Tüm repository'i tarama.

## Tercihler

- Küçük commitler
- Küçük görevler
- Test odaklı geliştirme

## Öncelik

1. Doğruluk
2. Kararlılık
3. Bakım kolaylığı
4. Performans
5. Görsellik