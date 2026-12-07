import unittest
from html.parser import HTMLParser

from backend import config


class _PageStructure(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()
        self.scripts = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if "id" in attributes:
            self.ids.add(attributes["id"])
        if tag == "script" and "src" in attributes:
            self.scripts.append(attributes["src"])


class FrontendPresentationTests(unittest.TestCase):
    def test_page_uses_local_plotly_and_contains_qa_controls(self):
        html_path = config.FRONTEND_DIR / "index.html"
        html = html_path.read_text(encoding="utf-8")
        page = _PageStructure()
        page.feed(html)

        self.assertIn("/js/vendor/plotly.min.js", page.scripts)
        self.assertIn("/js/app.js", page.scripts)
        self.assertNotIn("https://", html)
        self.assertIn('data-tab="raster-view"', html)
        self.assertIn('data-src="/raster/index.html"', html)
        self.assertTrue(
            {
                "scene",
                "import-fault-dxf",
                "import-contact-dxf",
                "import-dxf",
                "simple-merge-levels",
                "simple-level-list",
                "build-model",
                "holdout-zmin",
                "holdout-zmax",
                "contact-select",
                "unit-a",
                "unit-b",
                "younger-side",
                "relation-kind",
                "candidate-kind",
                "show-main-faults",
                "show-single-traces",
                "show-contacts",
                "relation-visibility",
                "multilevel-linked-count",
                "multilevel-unlinked-count",
                "multilevel-min-faults",
                "level-slicer",
                "level-center",
                "level-tolerance",
                "limit-same",
                "limit-nearest",
                "limit-strike",
                "limit-dip",
                "limit-band",
                "limit-far",
                "level-clear",
                "level-window",
                "correlate",
                "save-level-set",
                "correlate-level-sets",
                "level-set-list",
                "export-filtered-dxf",
                "export-model-faults",
                "view-3d",
                "view-3d-label",
                "report-view",
                "report-summary",
                "raster-view",
                "raster-frame",
            }.issubset(page.ids)
        )
        self.assertIn('id="scale-profile"', html)
        self.assertIn('value="acik_ocak_galeri"', html)
        self.assertIn("Seçilen kotları birleştir", html)
        self.assertIn("Model Faults CSV", html)
        self.assertIn("onaylı TRUNCATION", html)
        self.assertIn("birim yalnız UI", html)
        app_js = (config.FRONTEND_DIR / "js" / "app.js").read_text(encoding="utf-8")
        self.assertIn("function runSimpleMergeLevels", app_js)
        self.assertIn("function relationVisibility", app_js)
        self.assertIn("function setRelationVisibility", app_js)
        self.assertIn("linkedIdsCache", app_js)
        self.assertIn("function holdoutPayload", app_js)
        self.assertIn("HOLD-OUT UYARI", app_js)
        self.assertIn('value="linked"', html)
        self.assertIn('value="unlinked"', html)
        self.assertNotIn("show-multilevel-linked", html)
        self.assertIn('id="limit-same"', html)
        self.assertIn('id="level-tolerance"', html)
        self.assertIn('value="5"', html)
        self.assertIn('value="15"', html)
        self.assertIn('value="40"', html)
        self.assertIn('value="25"', html)
        self.assertIn('value="80"', html)
        self.assertNotIn("~1120m Alt Kat", html)
        self.assertNotIn("~1135m Üst Kat", html)
        self.assertNotIn("LEVEL_BOUNDARY_M", app_js)
        self.assertIn("function resolveDipSource", app_js)
        self.assertIn("PLAN_STRIKE", app_js)
        self.assertIn("NEEDS_DIP", app_js)
        self.assertIn("function formatModelBuildStatus", app_js)
        self.assertIn("girişte elenen", app_js)


        raster_html = (config.FRONTEND_DIR / "raster" / "index.html").read_text(
            encoding="utf-8"
        )
        self.assertIn("OCR ile değerleri oku", raster_html)
        self.assertIn("DXF indir", raster_html)
        self.assertNotIn("/js/app.js", raster_html)
        self.assertNotIn("plotly", raster_html.lower())

        plotly_path = config.FRONTEND_DIR / "js" / "vendor" / "plotly.min.js"
        license_path = config.FRONTEND_DIR / "js" / "vendor" / "plotly.LICENSE"
        self.assertGreater(plotly_path.stat().st_size, 1_000_000)
        self.assertTrue(license_path.is_file())


if __name__ == "__main__":
    unittest.main()
