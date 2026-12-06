import unittest
from pathlib import Path

from unittest.mock import patch

from backend import config
from backend.dxf.dxf_import import (
    apply_saved_dxf_sources,
    export_uploaded_dxf,
    import_project_dxf,
    parse_multipart_files,
)


class DxfImportTests(unittest.TestCase):
    def test_multipart_reads_selected_dxf_parts(self):
        body = (
            b"--bound\r\n"
            b'Content-Disposition: form-data; name="fault"; filename="fay.dxf"\r\n'
            b"\r\n"
            b"fault-bytes\r\n"
            b"--bound\r\n"
            b'Content-Disposition: form-data; name="contact"; filename="kontak.dxf"\r\n'
            b"\r\n"
            b"contact-bytes\r\n"
            b"--bound--\r\n"
        )

        files = parse_multipart_files(body, "multipart/form-data; boundary=bound")

        self.assertEqual(files["fault"], ("fay.dxf", b"fault-bytes"))
        self.assertEqual(files["contact"], ("kontak.dxf", b"contact-bytes"))

    def test_uploaded_fault_dxf_exports_without_replacing_the_sample_path(self):
        import tempfile

        raw = config.FAULT_DXF.read_bytes()
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            destination, features = export_uploaded_dxf(
                "fault",
                "sahadaki_fay.dxf",
                raw,
                folder / "faults.json",
                folder,
            )

        self.assertEqual(destination.name, "sahadaki_fay.dxf")
        self.assertGreater(len(features), 0)
        self.assertEqual(features[0]["source_file"], "sahadaki_fay.dxf")
        self.assertTrue(features[0]["geometry"]["points"])
        self.assertEqual(config.FAULT_DXF, config.SAMPLES_DIR / "fay_gruplu.dxf")

    def test_connected_lines_become_one_polyline(self):
        import tempfile

        import ezdxf

        from backend.dxf.export_json import _export_features

        document = ezdxf.new()
        space = document.modelspace()
        space.add_line((0, 0, 0), (1, 0, 0), dxfattribs={"layer": "FAY"})
        space.add_line((1, 0, 0), (2, 0, 1), dxfattribs={"layer": "FAY"})
        space.add_line((10, 0, 0), (11, 0, 0), dxfattribs={"layer": "FAY"})
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            source = folder / "lines.dxf"
            document.saveas(source)
            features = _export_features(
                source,
                folder / "faults.json",
                "Fault",
                "F",
            )

        self.assertEqual(len(features), 2)
        lengths = sorted(feature["vertex_count"] for feature in features)
        self.assertEqual(lengths, [2, 3])
        joined = next(feature for feature in features if feature["vertex_count"] == 3)
        self.assertEqual(joined["geometry"]["points"][0], [0, 0, 0])
        self.assertEqual(joined["geometry"]["points"][-1], [2, 0, 1])

    def test_multi_layer_dxf_keeps_the_fault_layer(self):
        import tempfile

        import ezdxf

        from backend.dxf.dxf_import import _filter_role

        document = ezdxf.new()
        space = document.modelspace()
        space.add_line((0, 0, 0), (1, 0, 0), dxfattribs={"layer": "FAY"})
        space.add_line((5, 0, 0), (6, 0, 0), dxfattribs={"layer": "GRID"})
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "mine.dxf"
            document.saveas(source)
            filtered = _filter_role(
                "mine.dxf",
                source.read_bytes(),
                {"FAY", "FAY_HAT", "FAY_TEKIL", "FAY_ETIKET"},
            )
            self.assertIsNotNone(filtered)
            out = Path(temporary) / "kept.dxf"
            out.write_bytes(filtered[1])
            kept = ezdxf.readfile(out)
            layers = {entity.dxf.layer for entity in kept.modelspace()}
            self.assertEqual(layers, {"FAY"})
            self.assertEqual(len(list(kept.modelspace())), 1)

    def test_contact_only_import_clears_the_other_dxf(self):
        self._assert_single_side_import("contact", "KONTAK", "yalniz_kontak.dxf")

    def test_fault_only_import_clears_the_other_dxf(self):
        self._assert_single_side_import("fault", "FAY", "yalniz_fay.dxf")

    def _assert_single_side_import(self, kind, layer, filename):
        import json
        import tempfile

        import ezdxf

        document = ezdxf.new()
        document.modelspace().add_line(
            (0, 0, 100),
            (10, 0, 100),
            dxfattribs={"layer": layer},
        )
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            source = folder / filename
            document.saveas(source)
            previous = {
                "FAULT_DXF": config.FAULT_DXF,
                "CONTACT_DXF": config.CONTACT_DXF,
                "FAULTS_JSON": config.FAULTS_JSON,
                "CONTACTS_JSON": config.CONTACTS_JSON,
                "DATA_DIR": config.DATA_DIR,
            }
            config.DATA_DIR = folder
            config.FAULTS_JSON = folder / "faults.json"
            config.CONTACTS_JSON = folder / "contacts.json"
            config.FAULT_DXF = previous["FAULT_DXF"]
            config.CONTACT_DXF = previous["CONTACT_DXF"]
            try:
                with patch(
                    "backend.server.refresh_project_data",
                    return_value=(0, 1),
                ):
                    result = import_project_dxf({kind: (filename, source.read_bytes())})
                kept = "fault" if kind == "fault" else "contact"
                cleared = "contact" if kind == "fault" else "fault"
                self.assertEqual(result[f"{kept}_file"], filename)
                self.assertIsNone(result[f"{cleared}_file"])
                cleared_json = (
                    config.CONTACTS_JSON if kind == "fault" else config.FAULTS_JSON
                )
                self.assertEqual(json.loads(cleared_json.read_text(encoding="utf-8")), [])
                active = config.CONTACT_DXF if kind == "fault" else config.FAULT_DXF
                self.assertEqual(active.name, "_secilmedi.dxf")
                self.assertNotEqual(active.resolve(), previous[f"{cleared.upper()}_DXF"].resolve())
                manifest = json.loads(
                    (folder / "imports" / "active.json").read_text(encoding="utf-8")
                )
                self.assertIsNone(manifest[cleared])
                self.assertTrue(str(manifest[kept]).endswith(filename))

                config.FAULT_DXF = previous["FAULT_DXF"]
                config.CONTACT_DXF = previous["CONTACT_DXF"]
                apply_saved_dxf_sources()
                reopened = config.FAULT_DXF if kind == "fault" else config.CONTACT_DXF
                untouched = config.CONTACT_DXF if kind == "fault" else config.FAULT_DXF
                self.assertEqual(reopened.name, filename)
                self.assertEqual(untouched.name, "_secilmedi.dxf")
            finally:
                for name, value in previous.items():
                    setattr(config, name, value)

    def test_rejects_a_file_that_is_not_dxf(self):
        import tempfile

        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaises(ValueError):
                export_uploaded_dxf(
                    "fault",
                    "notlar.txt",
                    b"0\nSECTION\n",
                    Path(temporary) / "faults.json",
                    Path(temporary),
                )


if __name__ == "__main__":
    unittest.main()
