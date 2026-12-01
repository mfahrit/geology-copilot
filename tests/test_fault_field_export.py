import tempfile
import unittest
from pathlib import Path
from statistics import median
from unittest.mock import patch

import ezdxf

from backend import config
from backend.analysis.enrichment import enrich_feature
from backend.dxf.export_json import export_faults
from backend.dxf.importer import extract_texts
from backend.models.fault import Fault


class FaultFieldExportTests(unittest.TestCase):
    def _write_tied_label_dxf(self, path, labels_adjacent=True):
        document = ezdxf.new()
        modelspace = document.modelspace()
        first_points = [[0, 0, 0], [1, 1, -1], [0, 2, 0]]
        second_points = [[2, 0, -2], [1, 1, -1], [2, 2, -2]]

        modelspace.add_polyline3d(
            first_points,
            dxfattribs={"layer": "FAY_HAT"},
        )
        if labels_adjacent:
            modelspace.add_text(
                "G1 0/45",
                dxfattribs={
                    "layer": "FAY_ETIKET",
                    "insert": (1, 1, -1),
                },
            )
        modelspace.add_polyline3d(
            second_points,
            dxfattribs={"layer": "FAY_HAT"},
        )
        if labels_adjacent:
            modelspace.add_text(
                "G2 0/45",
                dxfattribs={
                    "layer": "FAY_ETIKET",
                    "insert": (1, 1, -1),
                },
            )
        if not labels_adjacent:
            modelspace.add_text(
                "G1 0/45",
                dxfattribs={
                    "layer": "FAY_ETIKET",
                    "insert": (1, 1, -1),
                },
            )
            modelspace.add_text(
                "G2 0/45",
                dxfattribs={
                    "layer": "FAY_ETIKET",
                    "insert": (1, 1, -1),
                },
            )
        modelspace.add_polyline3d(
            [[0, 0, 0], [1, 1, 1]],
            dxfattribs={"layer": "FAY_TEKIL"},
        )
        document.saveas(path)

    def test_extracts_text_on_requested_layer_with_xyz_and_sequence(self):
        document = ezdxf.new()
        modelspace = document.modelspace()
        modelspace.add_text(
            "G1 98/82",
            dxfattribs={
                "layer": "FAY_ETIKET",
                "insert": (1.25, 2.5, 3.75),
            },
        )
        modelspace.add_text(
            "ignored",
            dxfattribs={"layer": "OTHER", "insert": (0, 0, 0)},
        )

        texts = extract_texts(document, layer="FAY_ETIKET")

        self.assertEqual(len(texts), 1)
        self.assertEqual(texts[0]["text"], "G1 98/82")
        self.assertEqual(texts[0]["insertion_point"], [1.25, 2.5, 3.75])
        self.assertEqual(texts[0]["sequence_index"], 0)

    def test_resolves_shared_vertices_by_sequence_and_marks_single_traces(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            dxf_path = Path(temp_dir) / "faults.dxf"
            json_path = Path(temp_dir) / "faults.json"
            self._write_tied_label_dxf(dxf_path)
            with patch.object(config, "FAULT_DXF", dxf_path):
                with patch.object(config, "FAULTS_JSON", json_path):
                    features = export_faults()

        main_faults = [
            feature for feature in features if feature["layer"] == "FAY_HAT"
        ]
        single_traces = [
            feature for feature in features
            if feature["attributes"]["is_single_trace"]
        ]
        by_code = {
            feature["attributes"]["field_code"]: feature
            for feature in main_faults
        }

        self.assertEqual(set(by_code), {"G1", "G2"})
        self.assertEqual(len(single_traces), 1)
        self.assertEqual(single_traces[0]["vertex_count"], 2)
        for field_code in ("G1", "G2"):
            attributes = by_code[field_code]["attributes"]
            self.assertEqual(attributes["datamine_strike"], 0.0)
            self.assertEqual(attributes["datamine_dip"], 45.0)
            self.assertEqual(attributes["datamine_dip_direction"], 90.0)
            self.assertEqual(
                attributes["match_method"],
                "distance_plus_sequence_tiebreak",
            )
            self.assertEqual(attributes["angular_error_deg"], 0.0)
        self.assertNotIn("field_code", single_traces[0]["attributes"])

    def test_rejects_tied_matches_without_sequence_adjacency(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            dxf_path = Path(temp_dir) / "faults.dxf"
            json_path = Path(temp_dir) / "faults.json"
            self._write_tied_label_dxf(dxf_path, labels_adjacent=False)
            with patch.object(config, "FAULT_DXF", dxf_path):
                with patch.object(config, "FAULTS_JSON", json_path):
                    with self.assertRaisesRegex(ValueError, "no unique adjacent"):
                        export_faults()

    def test_rejects_label_at_exact_tolerance_boundary(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            dxf_path = Path(temp_dir) / "faults.dxf"
            json_path = Path(temp_dir) / "faults.json"
            document = ezdxf.new()
            modelspace = document.modelspace()
            modelspace.add_polyline3d(
                [[0, 0, 0], [1, 0, 0]],
                dxfattribs={"layer": "FAY_HAT"},
            )
            modelspace.add_text(
                "G1 0/45",
                dxfattribs={
                    "layer": "FAY_ETIKET",
                    "insert": (0.05, 0, 0),
                },
            )
            document.saveas(dxf_path)

            with patch.object(config, "FAULT_DXF", dxf_path):
                with patch.object(config, "FAULTS_JSON", json_path):
                    with self.assertRaisesRegex(ValueError, "no FAY_ETIKET"):
                        export_faults()

    def test_exports_actual_fault_labels_and_separates_single_traces(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            json_path = Path(temp_dir) / "faults.json"
            with patch.object(config, "FAULTS_JSON", json_path):
                features = export_faults()

        main_faults = [
            feature for feature in features if feature["layer"] == "FAY_HAT"
        ]
        single_traces = [
            feature
            for feature in features
            if feature["attributes"]["is_single_trace"]
        ]
        self.assertEqual(len(main_faults), 38)
        self.assertEqual(len(single_traces), 17)
        self.assertEqual(
            {feature["attributes"]["field_code"] for feature in main_faults},
            {f"G{number}" for number in range(1, 39)},
        )
        self.assertEqual(
            next(
                feature["attributes"]["datamine_strike"]
                for feature in main_faults
                if feature["attributes"]["field_code"] == "G1"
            ),
            98.0,
        )
        self.assertEqual(
            next(
                feature["attributes"]["datamine_dip_direction"]
                for feature in main_faults
                if feature["attributes"]["field_code"] == "G1"
            ),
            188.0,
        )
        self.assertTrue(
            all(
                feature["attributes"]["field_comparison_status"] == "compared"
                for feature in main_faults
            )
        )
        self.assertEqual(
            next(
                feature["attributes"]["match_method"]
                for feature in main_faults
                if feature["attributes"]["field_code"] == "G5"
            ),
            "distance_plus_sequence_tiebreak",
        )
        self.assertTrue(
            all(feature["vertex_count"] == 2 for feature in single_traces)
        )
        angular_errors = [
            feature["attributes"]["angular_error_deg"]
            for feature in main_faults
        ]
        self.assertLessEqual(median(angular_errors), 5.0)

    def test_angular_error_wraps_dip_direction_across_north(self):
        fault = Fault(
            fault_id="F001",
            layer="FAY_HAT",
            source_file="orientation-test",
            geometry={
                "type": "POLYLINE",
                "points": [[0, 0, 0], [10, 0, 0], [0, 10, -10]],
            },
            attributes={
                "field_code": "G1",
                "datamine_strike": 269.0,
                "datamine_dip": 45.0,
            },
        )

        enriched = enrich_feature(fault)

        self.assertEqual(
            enriched.attributes["datamine_dip_direction_error_deg"],
            1.0,
        )
        self.assertAlmostEqual(
            enriched.attributes["angular_error_deg"],
            0.707,
            places=3,
        )


if __name__ == "__main__":
    unittest.main()
