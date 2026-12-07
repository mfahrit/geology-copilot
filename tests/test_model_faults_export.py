import csv
import io
import tempfile
import unittest
import zipfile
from pathlib import Path

from backend.database.database import replace_project_data
from backend.modeling.model_faults_export import (
    README_NAME,
    RELATIONS_CSV_NAME,
    TRACES_CSV_NAME,
    build_model_faults_export,
    pack_model_faults_zip,
)
from backend.models.contact import Contact
from backend.models.fault import Fault
from backend.server import export_model_faults


def _fault(fault_id, points, **attributes):
    attrs = {
        "strike": 0.0,
        "dip": 70.0,
        "dip_direction": 90.0,
        "orientation_status": "computed_unvalidated",
    }
    attrs.update(attributes)
    return Fault(
        fault_id=fault_id,
        layer="FAY",
        source_file="mf-export-test",
        geometry={"type": "POLYLINE", "points": points},
        attributes=attrs,
    )


def _read_csv(zip_bytes, name):
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as archive:
        text = archive.read(name).decode("utf-8")
    return list(csv.DictReader(io.StringIO(text)))


class ModelFaultsExportTests(unittest.TestCase):
    def test_traces_csv_has_faultid_dip_and_pvalue_strings(self):
        faults = [
            _fault("F1", [[0.0, 0.0, 100.0], [0.0, 10.0, 100.0], [0.0, 20.0, 100.0]]),
            _fault("F2", [[50.0, 0.0, 100.0], [50.0, 20.0, 100.0]]),
        ]
        export = build_model_faults_export(faults)
        rows = list(
            csv.DictReader(io.StringIO(export["traces_csv"].decode("utf-8")))
        )
        self.assertEqual(export["counts"]["trace_count"], 2)
        self.assertEqual(export["counts"]["point_count"], 5)
        self.assertEqual({row["PVALUE"] for row in rows}, {"1", "2"})
        self.assertTrue(all(row["FAULTID"].startswith("FG") for row in rows))
        self.assertTrue(all(row["DIP"] == "70" for row in rows))
        self.assertTrue(all(row["DIPDIRN"] == "90" for row in rows))
        self.assertTrue(all(row["DIP_SRC"] == "PCA" for row in rows))
        self.assertTrue(all(row["STATUS"] == "READY" for row in rows))
        self.assertTrue(all(row["EXPORT_ROLE"] == "PREPARED" for row in rows))
        self.assertEqual({row["TRACEID"] for row in rows}, {"F1", "F2"})
        self.assertIn("EXPORT_ROLE=PREPARED", export["readme"].decode("utf-8"))
        self.assertIn("CANDIDATE_RELATION", export["readme"].decode("utf-8"))

    def test_auto_merged_same_level_shares_faultid(self):
        first = _fault(
            "F1",
            [[0.0, 0.0, 0.0], [0.0, 20.0, 0.0], [0.0, 0.0, 5.0]],
        )
        second = _fault(
            "F2",
            [[0.0, 22.0, 1.0], [0.0, 40.0, 1.0], [0.0, 22.0, 6.0]],
        )
        export = build_model_faults_export([first, second])
        rows = list(
            csv.DictReader(io.StringIO(export["traces_csv"].decode("utf-8")))
        )
        by_trace = {row["TRACEID"]: row for row in rows}
        self.assertEqual(by_trace["F1"]["FAULTID"], by_trace["F2"]["FAULTID"])
        self.assertEqual(by_trace["F1"]["GRP_SRC"], "AUTO_MERGED")
        self.assertEqual(export["counts"]["fault_id_count"], 1)

    def test_field_dip_preferred_and_plan_strike_needs_dip(self):
        field = _fault(
            "FF",
            [[0.0, 0.0, 10.0], [10.0, 0.0, 10.0]],
            datamine_strike=15.0,
            datamine_dip=55.0,
            datamine_dip_direction=105.0,
        )
        plan = _fault(
            "FP",
            [[100.0, 0.0, 10.0], [110.0, 0.0, 10.0]],
            strike=0.0,
            orientation_status="plan_strike_only",
        )
        # drop computed dip keys so attitude is plan_strike
        plan.attributes.pop("dip", None)
        plan.attributes.pop("dip_direction", None)

        export = build_model_faults_export([field, plan])
        rows = list(
            csv.DictReader(io.StringIO(export["traces_csv"].decode("utf-8")))
        )
        by_trace = {row["TRACEID"]: row for row in rows}
        self.assertEqual(by_trace["FF"]["DIP_SRC"], "FIELD")
        self.assertEqual(by_trace["FF"]["DIP"], "55")
        self.assertEqual(by_trace["FF"]["STATUS"], "READY")
        self.assertEqual(by_trace["FF"]["EXPORT_ROLE"], "PREPARED")
        self.assertEqual(by_trace["FP"]["DIP_SRC"], "PLAN_STRIKE")
        self.assertEqual(by_trace["FP"]["DIP"], "")
        self.assertEqual(by_trace["FP"]["STATUS"], "NEEDS_DIP")
        self.assertEqual(by_trace["FP"]["EXPORT_ROLE"], "HOLD_DIP")
        self.assertEqual(export["counts"]["ready_dip_count"], 1)
        self.assertEqual(export["counts"]["needs_dip_count"], 1)
        relation_rows = list(
            csv.DictReader(io.StringIO(export["relations_csv"].decode("utf-8")))
        )
        for row in relation_rows:
            self.assertEqual(row["STATUS"], "CANDIDATE")
            self.assertEqual(row["EXPORT_ROLE"], "CANDIDATE_RELATION")
            self.assertEqual(row["RELATION_KIND"], "TRUNCATION")
            self.assertIn("kesin", row["NOTE"])

    def test_z_window_empty_explains_existing_faults(self):
        faults = [
            _fault("OUT", [[0.0, 0.0, 900.0], [0.0, 10.0, 900.0]]),
        ]
        with self.assertRaises(ValueError) as raised:
            build_model_faults_export(faults, elevation=1115, tolerance=5)
        self.assertIn("Hedef kot penceresinde fay izi yok", str(raised.exception))
        self.assertIn("projede 1 fay var", str(raised.exception))

    def test_contacts_ignored_and_z_window_filters(self):
        faults = [
            _fault("IN", [[0.0, 0.0, 1115.0], [0.0, 10.0, 1115.0]]),
            _fault("OUT", [[0.0, 0.0, 900.0], [0.0, 10.0, 900.0]]),
        ]
        contact = Contact(
            contact_id="C1",
            layer="KONTAK",
            source_file="mf-export-test",
            geometry={"type": "POLYLINE", "points": [[1, 1, 1115], [2, 2, 1115]]},
            attributes={
                "strike": 0.0,
                "dip": 45.0,
                "dip_direction": 90.0,
                "orientation_status": "computed_unvalidated",
            },
        )
        export = build_model_faults_export(
            faults + [contact],
            elevation=1115,
            tolerance=6,
        )
        rows = list(
            csv.DictReader(io.StringIO(export["traces_csv"].decode("utf-8")))
        )
        self.assertEqual({row["TRACEID"] for row in rows}, {"IN"})
        self.assertEqual(export["counts"]["trace_count"], 1)

    def test_zip_and_server_export(self):
        faults = [
            _fault("F1", [[0.0, 0.0, 50.0], [0.0, 10.0, 50.0]]),
            _fault("F2", [[80.0, 0.0, 50.0], [80.0, 10.0, 50.0]]),
        ]
        with tempfile.TemporaryDirectory() as temp_dir:
            database_path = Path(temp_dir) / "geology.sqlite3"
            replace_project_data(faults, [], [], [], database_path)
            zip_bytes, counts = export_model_faults(
                {"scale_profile": "acik_ocak_galeri"},
                database_path,
            )
            self.assertEqual(counts["trace_count"], 2)
            with zipfile.ZipFile(io.BytesIO(zip_bytes)) as archive:
                self.assertEqual(
                    sorted(archive.namelist()),
                    sorted([TRACES_CSV_NAME, RELATIONS_CSV_NAME, README_NAME]),
                )
            rows = _read_csv(zip_bytes, TRACES_CSV_NAME)
            self.assertTrue(rows)
            self.assertIn("FAULTID", rows[0])
            packed = pack_model_faults_zip(
                build_model_faults_export(faults)
            )
            self.assertGreater(len(packed), 0)


if __name__ == "__main__":
    unittest.main()
