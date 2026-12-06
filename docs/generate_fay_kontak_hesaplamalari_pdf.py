"""Generate the Turkish technical PDF for fault/contact calculations."""

from pathlib import Path

from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    ListFlowable,
    ListItem,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)
from reportlab.lib import colors

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(__file__).resolve().parent / "Fay_Kontak_Hesaplamalari.pdf"
FONT_DIR = Path(r"C:\Windows\Fonts")

pdfmetrics.registerFont(TTFont("AppFont", str(FONT_DIR / "segoeui.ttf")))
pdfmetrics.registerFont(TTFont("AppFont-Bold", str(FONT_DIR / "segoeuib.ttf")))


def styles():
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle(
            "title",
            parent=base["Title"],
            fontName="AppFont-Bold",
            fontSize=18,
            leading=24,
            alignment=TA_CENTER,
            spaceAfter=12,
        ),
        "subtitle": ParagraphStyle(
            "subtitle",
            parent=base["Normal"],
            fontName="AppFont",
            fontSize=10,
            leading=14,
            alignment=TA_CENTER,
            textColor=colors.HexColor("#444444"),
            spaceAfter=18,
        ),
        "h1": ParagraphStyle(
            "h1",
            parent=base["Heading1"],
            fontName="AppFont-Bold",
            fontSize=13,
            leading=18,
            spaceBefore=14,
            spaceAfter=8,
            textColor=colors.HexColor("#1a3a4a"),
        ),
        "h2": ParagraphStyle(
            "h2",
            parent=base["Heading2"],
            fontName="AppFont-Bold",
            fontSize=11,
            leading=15,
            spaceBefore=10,
            spaceAfter=6,
            textColor=colors.HexColor("#2a5568"),
        ),
        "body": ParagraphStyle(
            "body",
            parent=base["Normal"],
            fontName="AppFont",
            fontSize=9.5,
            leading=13,
            alignment=TA_JUSTIFY,
            spaceAfter=6,
        ),
        "bullet": ParagraphStyle(
            "bullet",
            parent=base["Normal"],
            fontName="AppFont",
            fontSize=9.5,
            leading=13,
            leftIndent=4,
        ),
        "code": ParagraphStyle(
            "code",
            parent=base["Normal"],
            fontName="AppFont",
            fontSize=8.5,
            leading=11,
            backColor=colors.HexColor("#f3f5f7"),
            borderPadding=4,
            spaceAfter=8,
        ),
        "note": ParagraphStyle(
            "note",
            parent=base["Normal"],
            fontName="AppFont",
            fontSize=9,
            leading=12,
            textColor=colors.HexColor("#5a3a10"),
            backColor=colors.HexColor("#fff8e8"),
            borderPadding=6,
            spaceBefore=6,
            spaceAfter=10,
        ),
        "footer": ParagraphStyle(
            "footer",
            parent=base["Normal"],
            fontName="AppFont",
            fontSize=8,
            textColor=colors.HexColor("#666666"),
            alignment=TA_CENTER,
        ),
    }


def bullets(items, style):
    return ListFlowable(
        [ListItem(Paragraph(item, style), leftIndent=8, bulletColor=colors.HexColor("#2a5568")) for item in items],
        bulletType="bullet",
        start="•",
        leftIndent=12,
        spaceAfter=8,
    )


def table(data, col_widths):
    styled_rows = []
    for row_index, row in enumerate(data):
        styled_rows.append(
            [
                Paragraph(
                    cell,
                    ParagraphStyle(
                        f"t{row_index}{col_index}",
                        fontName="AppFont-Bold" if row_index == 0 else "AppFont",
                        fontSize=8.5,
                        leading=11,
                        alignment=TA_LEFT,
                    ),
                )
                for col_index, cell in enumerate(row)
            ]
        )
    table_obj = Table(styled_rows, colWidths=col_widths, hAlign="LEFT")
    table_obj.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1a3a4a")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("BACKGROUND", (0, 1), (-1, -1), colors.HexColor("#f7fafb")),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c5d0d5")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                (
                    "ROWBACKGROUNDS",
                    (0, 1),
                    (-1, -1),
                    [colors.HexColor("#f7fafb"), colors.white],
                ),
            ]
        )
    )
    return table_obj


def build():
    s = styles()
    story = []

    story.append(Paragraph("Geology Copilot", s["title"]))
    story.append(
        Paragraph(
            "Mevcut Fay / Kontak Hesaplamaları<br/>Teknik açıklama belgesi",
            s["subtitle"],
        )
    )
    story.append(
        Paragraph(
            "Bu belge, programın DXF izlerinden yönelim, devam adayı, otomatik birleşme, "
            "örtük yüzey ve filtreli DXF çıktısına kadar uyguladığı mevcut hesapları özetler. "
            "Üretilen yüzey litoloji, tenör veya kaynak modeli değildir.",
            s["body"],
        )
    )

    story.append(Paragraph("1. Genel akış", s["h1"]))
    story.append(
        Paragraph(
            "Veri DXF’ten okunur; fay ve kontak olarak ayrılır. Her iz için yönelim "
            "(strike / dip / dip direction) hesaplanır veya saha etiketinden alınır. "
            "Kullanıcı kot penceresi ve sınır kutularıyla aday korelasyonu çalıştırır. "
            "İsteğe bağlı örtük yüzey (LoopStructural) kurulur. Filtreli indirme string ve "
            "wireframe DXF üretir.",
            s["body"],
        )
    )
    story.append(
        bullets(
            [
                "DXF okuma ve katman ayrımı → Fault / Contact nesneleri",
                "Yönelim: PCA düzlem veya yatay kot izinde plan doğrultusu + dip 90°",
                "Aday korelasyon: fay–fay devam, kontak–kontak devam, fay–kontak yakınlık",
                "Örtük yüzey: seyreltilmiş nokta + normal → isosurface mesh",
                "Dışa aktarım: filtreli-kot_st.dxf (string) + filtreli-kot_wftr.dxf (wireframe)",
            ],
            s["bullet"],
        )
    )

    story.append(Paragraph("2. Yönelim (strike / dip / dip direction)", s["h1"]))
    story.append(Paragraph("2.1 PCA düzlem uydurma", s["h2"]))
    story.append(
        Paragraph(
            "En az 3 nokta ve Z açıklığı ≥ 0.5 m ise noktalara düzlem uydurulur. "
            "Sonuçlar: strike, dip, dip_direction; durum "
            "<b>computed_unvalidated</b>. Tekil (iki noktalı / FAY_TEKIL) izler düzlem "
            "korelasyonuna girmez; Datamine saha ölçüsü yoksa atlanır.",
            s["body"],
        )
    )
    story.append(Paragraph("2.2 Yatay kot planı yedeği", s["h2"]))
    story.append(
        Paragraph(
            "Z açıklığı &lt; 0.5 m veya yalnızca 2 nokta varsa PCA eğimi güvenilir değildir. "
            "Program XY uzanımından doğrultu (strike) hesaplar, eğimi varsayılan "
            "<b>90°</b> (düşey) alır; dip direction = strike + 90°. "
            "Kalite bayrağı: <b>plan_trace_assumed_vertical</b>. "
            "Bu sayede 1115 gibi kot string dosyalarında birleştirme motoru izleri "
            "yönelimsiz diye atmaz.",
            s["body"],
        )
    )
    story.append(Paragraph("2.3 Saha etiketi", s["h2"]))
    story.append(
        Paragraph(
            "Datamine strike/dip alanları varsa bunlar önceliklidir. PCA varsa açısal "
            "fark karşılaştırılır; çakışan uç birleştirmesinde çelişen etiketler "
            "field_measurement_conflict üretir ve yönelim kullanılmaz.",
            s["body"],
        )
    )

    story.append(Paragraph("3. Kot penceresi ve ölçek sınırları", s["h1"]))
    story.append(
        Paragraph(
            "Aday üretimi yalnızca hedef kot ± tolerans penceresindeki izlerde çalışır. "
            "Arayüzdeki sınır kutuları özel profil oluşturur (same / nearest / strike / dip / "
            "band / far). Aynı kot &lt; ara kot &lt; uzak kot olmalıdır.",
            s["body"],
        )
    )
    story.append(
        table(
            [
                ["Profil / kutu", "Aynı kot", "Yatay", "Doğrultu", "Eğim", "Ara / uzak bant"],
                ["Galeri varsayılan", "6 m", "15 m", "20°", "20°", "6–20 / 20–40 m"],
                ["Standart saha", "15 m", "40 m", "25°", "25°", "15–40 / 40–80 m"],
                ["Bölgesel", "40 m", "150 m", "35°", "30°", "40–120 / 120–300 m"],
                ["Arayüz kutuları", "same_m", "nearest_m", "strike_deg", "dip_deg", "band_m / far_m"],
            ],
            [3.2 * cm, 2.2 * cm, 2.2 * cm, 2.2 * cm, 2.0 * cm, 4.5 * cm],
        )
    )
    story.append(Spacer(1, 8))

    story.append(Paragraph("4. Devam adayı üretimi (fay–fay / kontak–kontak)", s["h1"]))
    story.append(
        Paragraph(
            "Yalnızca yönelimi olan izler aday havuzuna girer. Adaylar kot basamaklarıyla üretilir:",
            s["body"],
        )
    )
    story.append(
        bullets(
            [
                "<b>Aynı kot:</b> kot aralığı boşluğu ≤ same; yapısal uyum gerekir.",
                "<b>Ara kot / uzak kot:</b> yalnızca zaten aynı-kot bağı olan izden basamaklanarak; "
                "100 m ile 1000 m doğrudan eşleşmez.",
                "<b>Yapısal uyum:</b> doğrultu ve eğim farkı limit içinde; yatay en yakın mesafe ≤ nearest; "
                "fayda komşu doğrultu boyunca olmalı (yan yana paralel faylar devam sayılmaz, "
                "azimut farkı ≤ 35°).",
                "<b>Uç komşusu sınırı:</b> her izin doğrultu ucunda en yakın bir devam + kot olarak "
                "üst üste binen komşu tutulur; N×N şişme engellenir.",
            ],
            s["bullet"],
        )
    )

    story.append(Paragraph("4.1 Otomatik birleşme (AUTO_MERGED / sarı çizgi)", s["h2"]))
    story.append(
        Paragraph(
            "Durum satırındaki “birleşir” sayısı yalnızca <b>AUTO_MERGED</b> çiftleridir. "
            "Koşulların hepsi gerekir:",
            s["body"],
        )
    )
    story.append(
        bullets(
            [
                "level_stage = same_level (ara/uzak bant otomatik birleşmez; gri aday kalır)",
                "Uç boşluğu veya centroid mesafesinin küçüğü ≤ yatay limit "
                "(özel profilde nearest; sabit galeride ~3 m)",
                "Kot aralığı ve centroid Z farkı ≤ same (özel) veya ~2 m (galeri)",
                "Doğrultu / eğim farkı ≤ kutu değerleri (özel) veya ~12° (galeri)",
            ],
            s["bullet"],
        )
    )
    story.append(
        Paragraph(
            "<b>Not:</b> Binlerce iz görünmesi aday veya birleşme demek değildir. "
            "Yönelimi olmayan izler (eski davranış: düz kot string) aday üretmez. "
            "Durum satırı artık: pencere sayısı, yönelimli sayısı, aday / birleşen diye ayrılır.",
            s["note"],
        )
    )

    story.append(Paragraph("5. Fay–kontak adayları", s["h1"]))
    story.append(
        Paragraph(
            "Aynı kot basamakları ve yapısal sınırlarla fay ile kontak eşleştirilir. "
            "Geometrik yakınlık / kesişim ölçütleri kaydedilir. Bu yakınlık tek başına "
            "kesişme, ötelenme veya stratigrafik ilişki kanıtı değildir; inceleme adayıdır.",
            s["body"],
        )
    )

    story.append(Paragraph("6. Örtük yüzey (özet)", s["h1"]))
    story.append(
        bullets(
            [
                "İz noktaları seyreltilir (~2 m); düzlem normali yazılır.",
                "Motora en fazla ~60 fay / ~30 kontak; uçları çakışan izler (0.05 m) birleştirilebilir.",
                "Atım yoksa yer değiştirme varsayılanı 1 m; kontak skalerı boşsa 0.",
                "Kesme listesi (fault_optimizer) motora bağlı değildir.",
                "Mesh isosurface’tir; fay–kontak “kesişim”i örneklenmiş köşe yakınlığıdır.",
            ],
            s["bullet"],
        )
    )

    story.append(PageBreak())
    story.append(Paragraph("7. Filtreli DXF çıktısı", s["h1"]))
    story.append(
        Paragraph(
            "İndirme <b>filtreli-kot.zip</b> üretir (sunucu güncel olmalıdır; aksi halde düz DXF "
            ".zip diye kaydedilebilir).",
            s["body"],
        )
    )
    story.append(
        table(
            [
                ["Dosya", "İçerik", "Katmanlar"],
                [
                    "filtreli-kot_st.dxf",
                    "String: birleşmiş/tekil izler, strike–dip tick+yazı, yüzey üçgen kenarları",
                    "JOINED_*, TRACE_*, STRIKE_DIP, SURFACE_*",
                ],
                [
                    "filtreli-kot_wftr.dxf",
                    "Wireframe: örtük model 3DFACE (kot penceresiyle kesişen üçgenler)",
                    "SURFACE_FAULT, SURFACE_CONTACT",
                ],
            ],
            [3.8 * cm, 7.5 * cm, 5.0 * cm],
        )
    )
    story.append(Spacer(1, 10))
    story.append(
        Paragraph(
            "Orijinal DXF katman adları (FAY, KONTAK) bu çıktıda bilinçli olarak değiştirilir; "
            "Datamine’de filtre net olsun diye. Dip/Dip Dir özellik paneli DXF polyline ile "
            "dolmaz; strike/dip STRIKE_DIP katmanında tick ve metin olarak gider.",
            s["body"],
        )
    )

    story.append(Paragraph("8. Bilinçli sınırlar", s["h1"]))
    story.append(
        bullets(
            [
                "Kontak birimi, stratigrafik sıra ve gençleşme çoğu izde yoktur.",
                "Fay atım karakteri (normal/ters/doğrultu atımlı) yoksa uydurma yer değiştirme kullanılır.",
                "HIGH_PROBABILITY / aday = inceleme önceliği; doğrulanmış jeolojik ilişki değildir.",
                "Yatay galeri/kot izinde varsayılan dip 90° varsayımdır; gerçek eğim saha etiketinden gelmelidir.",
                "Koordinat: ITRF96 / TM30 varsayımı; farklı datumlar dönüştürülmez.",
            ],
            s["bullet"],
        )
    )

    story.append(Paragraph("9. Ana kod konumları", s["h1"]))
    story.append(
        table(
            [
                ["Modül", "Görev"],
                ["backend/analysis/fault_orientation.py", "PCA + yatay plan yönelim yedeği"],
                ["backend/analysis/plane_analysis.py", "Düzlem uydurma (dokunulmaz)"],
                ["backend/modeling/level_association.py", "Kot basamaklı aday / AUTO_MERGED"],
                ["backend/modeling/filtered_dxf_export.py", "String + wireframe DXF"],
                ["backend/modeling/implicit_engine.py", "Örtük yüzey"],
                ["backend/server.py", "correlate / export / model API"],
            ],
            [6.5 * cm, 9.8 * cm],
        )
    )

    story.append(Spacer(1, 16))
    story.append(
        Paragraph(
            f"Belge Geology Copilot kaynak kodundan üretilmiştir. Çıktı: {OUT.name}",
            s["footer"],
        )
    )

    doc = SimpleDocTemplate(
        str(OUT),
        pagesize=A4,
        leftMargin=1.8 * cm,
        rightMargin=1.8 * cm,
        topMargin=1.6 * cm,
        bottomMargin=1.6 * cm,
        title="Fay / Kontak Hesaplamaları — Geology Copilot",
        author="Geology Copilot",
    )
    doc.build(story)
    return OUT


if __name__ == "__main__":
    path = build()
    print(path)
