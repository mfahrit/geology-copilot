# GEOLOGY COPILOT

## PROJE AMACI

DXF dosyalarından fay ve kontak geometrilerini okuyarak
3 boyutlu jeolojik analiz yapmak.

---

## TAMAMLANANLAR

- DXF okuma
- Fault tespiti
- Contact tespiti
- Geometry işlemleri
- Structure analysis
- PCA Plane Fitting
- Strike hesaplama
- Dip hesaplama
- Dip Direction hesaplama

---

## PROJE YAPISI

backend/
frontend/
tests/
docs/
data/

---

## KRİTİK KURALLAR

- Çalışan PCA koduna dokunma.
- Çalışan DXF parser koduna dokunma.
- Büyük refactor yapma.
- Önce plan oluştur.
- Sonra kod öner.
- Küçük adımlarla ilerle.
- Test odaklı geliştir.

---

## JEOLOJİ KURALLARI

Bir fay en az 3 noktadan oluşmalıdır.

Strike, Dip ve Dip Direction
fault correlation için temel parametrelerdir.

Fay ilişkilendirmesinde:

- Strike benzerliği
- Dip benzerliği
- Z kotu ilişkisi

birlikte değerlendirilmelidir.

---

## ŞU ANKİ HEDEF

3D Fault Correlation sistemi geliştirmek.