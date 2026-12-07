# ROADMAP V0.8 — Jeolojik iskelet

Durum: **tamamlandı (2026-12-07; 1A + 2B)**.

Ürün cümlesi: *Kontak skalerı ve fay ilişkisi, jeologun girdiği / onayladığı
anlamdan gelsin; uzunluk veya DXF’ten uydurulmasın.*

## Kilit kararlar

- **1A:** Ham DXF geometrisi / layer / etiket aynı kalır. `unit_a` / `unit_b` /
  sınır tipi / gençleşme **yalnız** `/api/contact-context` + UI. DXF’ten birim
  okunmaz.
- **2B:** Sistem kaba `relation_kind` önerir; jeolog düzeltir ve `/api/reviews`
  ile onaylar.
- Atım yoksa displacement **0 m** — uydurma yasak.
- Motora **otomatik** `fault_optimizer` listesi bağlanmaz; yalnız
  `TRUNCATION` + `accept`.

## Bu sürümde yapılmaz

Litoloji / tenör hacmi, yaş motoru, kinematik / atım, `plane_analysis` /
`parser` / `importer` değişikliği, ayrı level-set onay UI’si.

## Çalışma kuralları

1. `plane_analysis.py`, `parser.py`, `importer.py` dokunulmaz
2. Büyük refactor yok; iş `backend/modeling/` (+ gerekirse server / frontend)
3. `pytest` geçmeden sonraki adım yok; `test_server` ve sunucu yok
4. Terminal: `.\.venv\Scripts\python.exe`

## Adımlar

| Sıra | Adım | Özet |
|------|------|------|
| A | Kontak → skaler | UI bağlamı → `val`; boşsa 0 |
| B | İlişki türü (2B) | CONTINUATION / TRUNCATION / TERMINATION önerisi |
| C | İnceleme kapısı | decision + düzeltilmiş kind; accept olmadan kesin değil |
| D | Onaylı kesme → motor | yalnız TRUNCATION+accept |
| E | Doküman | memory / map / README; arşiv |

Ayrıntılı görevler: `docs/PROMPT_QUEUE_V08.md`.
