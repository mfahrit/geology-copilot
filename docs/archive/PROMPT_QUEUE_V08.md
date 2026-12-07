# PROMPT QUEUE — V0.8 (Jeolojik iskelet)

**Kaynak:** `docs/archive/ROADMAP_V08.md` | **Durum:** tamamlandı (2026-12-07; 1A + 2B).  
**Çalışma Şekli:** Ajan her görevi sırayla uygular, doğrulama testini çalıştırır,
yeşil olmadan bir sonraki göreve geçmez.

---

## GENEL KURALLAR

1. **Dokunulmaz:** `backend/analysis/plane_analysis.py`, `backend/dxf/parser.py`,
   `backend/dxf/importer.py`.
2. **Kapsam:** Büyük refactor yok; yeni iş `backend/modeling/` (+ `server.py` /
   `frontend/` / `database.py` gerektiğinde).
3. **Saha:** Uç birleşme 0.1 m. Onaysız aday kesin sayılmaz. DXF’ten birim
   okunmaz (1A). Optimizer listesi motora otomatik bağlanmaz.
4. **Test:** Yalnız `.\.venv\Scripts\python.exe` + `pytest`. Sunucu /
   `test_server.py` yok.

---

## GÖREV 1 — Adım A: Kontak bağlamı → skaler

### Yapılacaklar
1. Contact context alanlarını netleştir / genişlet: `unit_a`, `unit_b`,
   `contact_type`, `younger_side` (veya eşdeğer), `stratigraphic_order`.
   Kaynak yalnız UI + `/api/contact-context` (1A).
2. `backend/modeling/data_adapter.py` içinde `_scalar_value`: dolu
   `stratigraphic_order` (veya birim çiftinden türetilen sıra) → `val`;
   yoksa **0**. Uydurma yok.
3. Frontend contact paneli eksik alanları göstersin / kaydetsin.
4. Test: `tests/test_data_adapter.py` (+ gerekirse contact-context / models).

### Doğrulama
- [ ] `.\.venv\Scripts\python.exe -m pytest tests/test_data_adapter.py` yeşil.

---

## GÖREV 2 — Adım B: İlişki türü önerisi (2B)

### Yapılacaklar
1. `backend/modeling/relation_kinds.py` ekle: sözlük
   `CONTINUATION` | `TRUNCATION` | `TERMINATION`.
2. Öneri kuralları (kaba, kesin değil):
   - PRO / level devam adayları → `CONTINUATION`
   - `fault_optimizer` overprint → `TRUNCATION` adayı
   - belirsiz uç yakınlığı → tür önerme (jeolog seçer) veya sıkı
     `TERMINATION` kuralı
3. Korelasyon / optimizer çıktılarına `relation_kind` (öneri) yaz.
4. Model Faults relations CSV: `RELATION_KIND` + mevcut `EXPORT_ROLE`.
5. Test: yeni `tests/test_relation_kinds.py` + export güncellemesi.

### Doğrulama
- [ ] `.\.venv\Scripts\python.exe -m pytest tests/test_relation_kinds.py tests/test_model_faults_export.py` yeşil.

---

## GÖREV 3 — Adım C: İnceleme kapısı

### Yapılacaklar
1. `/api/reviews` + `save_review`: `decision` yanında isteğe bağlı
   `relation_kind` (jeolog düzeltmesi).
2. `accept` olmadan ilişki motor / “onaylı” export rolüne girmez.
3. Frontend: aday detayında kind seçici + mevcut accept/reject.
4. Test: database / server review yolu (mevcut test dosyalarına ekle).

### Doğrulama
- [ ] `.\.venv\Scripts\python.exe -m pytest tests/test_database.py tests/test_frontend.py` yeşil.

---

## GÖREV 4 — Adım D: Onaylı TRUNCATION → motor

### Yapılacaklar
1. Build sırasında yalnız `relation_kind=TRUNCATION` + `decision=accept`
   çiftlerini oku.
2. `ImplicitModelEngine` içinde LoopStructural `add_fault_relationship`
   (veya güvenli eşdeğer) **yalnız** bu çiftlere.
3. Optimizer listesi tek başına motora girmez; build özetinde
   `approved_truncation_count` göster.
4. Test: `tests/test_implicit_engine.py`.

### Doğrulama
- [ ] `.\.venv\Scripts\python.exe -m pytest tests/test_implicit_engine.py` yeşil.

---

## GÖREV 5 — Adım E: Doküman ve kapanış

### Yapılacaklar
1. `PROJECT_MEMORY.md`, `Project_map.txt`, `README.md`, UI sınır notu:
   onaylı kesme motora bağlanır; otomatik değil; birim yalnız UI.
2. `ROADMAP_V08.md` + bu kuyruk → `docs/archive/` (sürüm bitince).
3. Tam pytest: `pytest -k "not test_server"`.

### Doğrulama
- [ ] `.\.venv\Scripts\python.exe -m pytest -k "not test_server"` yeşil.
