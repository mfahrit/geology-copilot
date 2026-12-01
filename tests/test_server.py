import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from http.server import ThreadingHTTPServer
from unittest.mock import patch

from backend import config
from backend.database.database import get_project_data
from backend.server import GeologyRequestHandler, refresh_project_data


def compact_project_data():
    data = get_project_data()
    data["fault_candidates"] = data["fault_candidates"][:3]
    required_fault_ids = {
        feature_id
        for candidate in data["fault_candidates"]
        for feature_id in (candidate["fault_a"], candidate["fault_b"])
    }
    data["features"] = [
        feature for feature in data["features"]
        if feature["id"] in required_fault_ids
        or feature["type"] == "Contact"
    ]
    data["features"] = [
        feature
        for feature in data["features"]
        if feature["type"] == "Fault"
    ] + [
        next(
            feature
            for feature in data["features"]
            if feature["type"] == "Contact"
        )
    ]
    data["fault_contact_candidates"] = []
    return data


class ServerTests(unittest.TestCase):
    def test_local_api_reads_data_and_persists_reviews(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            database_path = Path(temp_dir) / "geology.sqlite3"
            with patch.object(config, "DATABASE_PATH", database_path):
                refresh_project_data()
                with patch(
                    "backend.server.get_project_data",
                    side_effect=compact_project_data,
                ):
                    server = ThreadingHTTPServer(
                        ("127.0.0.1", 0),
                        GeologyRequestHandler,
                    )
                    thread = threading.Thread(target=server.serve_forever)
                    thread.start()
                    base_url = f"http://127.0.0.1:{server.server_port}"
                    try:
                        with urllib.request.urlopen(f"{base_url}/") as response:
                            self.assertEqual(response.status, 200)
                            page = response.read().decode("utf-8")
                        self.assertIn(
                            'src="/js/vendor/plotly.min.js"',
                            page,
                        )
                        self.assertNotIn("https://", page)

                        with urllib.request.urlopen(
                            f"{base_url}/js/vendor/plotly.min.js"
                        ) as response:
                            self.assertEqual(response.status, 200)
                            declared_length = int(
                                response.headers["Content-Length"]
                            )
                            received_length = sum(
                                len(block)
                                for block in iter(
                                    lambda: response.read(64 * 1024),
                                    b"",
                                )
                            )
                            self.assertGreater(declared_length, 1_000_000)
                            self.assertEqual(received_length, declared_length)

                        with urllib.request.urlopen(
                            f"{base_url}/api/data"
                        ) as response:
                            data = json.load(response)

                        self.assertEqual(data["latest_run"]["fault_count"], 55)
                        self.assertEqual(data["latest_run"]["contact_count"], 5)
                        self.assertTrue(data["fault_candidates"])
                        self.assertEqual(len(data["fault_candidates"]), 3)
                        self.assertEqual(
                            data["fault_candidates"][0]["priority_tier"],
                            "PRIORITY_1_SAME_LEVEL_CONTINUATION",
                        )
                        self.assertTrue(data["features"])

                        decisions = ("accept", "reject", "needs_more_data")
                        for candidate, decision in zip(
                            data["fault_candidates"],
                            decisions,
                        ):
                            request = urllib.request.Request(
                                f"{base_url}/api/reviews",
                                data=json.dumps({
                                    "candidate_type": "fault_fault",
                                    "candidate_id": candidate["candidate_id"],
                                    "decision": decision,
                                    "reviewer": "local test",
                                    "note": f"Reviewed as {decision}.",
                                }).encode("utf-8"),
                                headers={"Content-Type": "application/json"},
                                method="POST",
                            )
                            with urllib.request.urlopen(request) as response:
                                self.assertTrue(json.load(response)["saved"])

                        with urllib.request.urlopen(
                            f"{base_url}/api/data"
                        ) as response:
                            updated_data = json.load(response)

                        for candidate, decision in zip(
                            updated_data["fault_candidates"],
                            decisions,
                        ):
                            self.assertEqual(
                                candidate["latest_review"]["decision"],
                                decision,
                            )

                        with urllib.request.urlopen(
                            f"{base_url}/api/report"
                        ) as response:
                            report = json.load(response)
                        self.assertEqual(
                            report["summary"]["approved_candidate_count"],
                            1,
                        )
                        self.assertEqual(
                            report["summary"]["rejected_candidate_count"],
                            1,
                        )
                        self.assertEqual(
                            report["summary"]["uncertain_candidate_count"],
                            1,
                        )

                        contact = next(
                            feature
                            for feature in data["features"]
                            if feature["type"] == "Contact"
                        )
                        context_request = urllib.request.Request(
                            f"{base_url}/api/contact-context",
                            data=json.dumps(
                                {
                                    "contact_id": contact["id"],
                                    "context": {
                                        "unit_a": "Unit A",
                                        "contact_type": "conformable",
                                    },
                                }
                            ).encode("utf-8"),
                            headers={"Content-Type": "application/json"},
                            method="POST",
                        )
                        with urllib.request.urlopen(context_request) as response:
                            self.assertEqual(
                                json.load(response)["context"]["interpretation_status"],
                                "reviewed",
                            )

                        with urllib.request.urlopen(
                            f"{base_url}/api/data"
                        ) as response:
                            updated_contact = next(
                                feature
                                for feature in json.load(response)["features"]
                                if feature["type"] == "Contact"
                            )
                        self.assertEqual(
                            updated_contact["geological_context"]["unit_a"],
                            "Unit A",
                        )

                        invalid_request = urllib.request.Request(
                            f"{base_url}/api/reviews",
                            data=json.dumps(
                                {
                                    "candidate_type": "fault_fault",
                                    "candidate_id": data["fault_candidates"][0]["candidate_id"],
                                    "decision": "auto_match",
                                }
                            ).encode("utf-8"),
                            headers={"Content-Type": "application/json"},
                            method="POST",
                        )
                        with self.assertRaises(urllib.error.HTTPError) as error:
                            urllib.request.urlopen(invalid_request)
                        self.assertEqual(error.exception.code, 400)
                    finally:
                        server.shutdown()
                        server.server_close()
                        thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
