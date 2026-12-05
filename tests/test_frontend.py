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
                "show-main-faults",
                "show-single-traces",
                "show-contacts",
                "level-slicer",
                "candidate-rows",
                "candidate-detail",
                "report-view",
                "report-summary",
                "raster-view",
                "raster-frame",
            }.issubset(page.ids)
        )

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
