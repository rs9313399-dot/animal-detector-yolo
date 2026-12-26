import base64
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app import app
from backend.config import CAPTURES_DIR


SAMPLE_IMAGE = Path(__file__).resolve().parent.parent / "animal_captures" / "cat_20261108_103723_0001.jpg"


class ApiIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client_cm = TestClient(app)
        cls.client = cls.client_cm.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client_cm.__exit__(None, None, None)

    def test_health_and_status_endpoints(self):
        health = self.client.get("/api/health")
        self.assertEqual(health.status_code, 200)
        health_data = health.json()
        self.assertEqual(health_data["status"], "operational")
        self.assertTrue(health_data["model_loaded"])

        status = self.client.get("/api/status")
        self.assertEqual(status.status_code, 200)
        status_data = status.json()
        self.assertEqual(len(status_data["supported_animals"]), 10)
        self.assertIn("total_captures", status_data)

    def test_settings_get_and_validation(self):
        get_res = self.client.get("/api/settings")
        self.assertEqual(get_res.status_code, 200)
        self.assertIn("confidence_threshold", get_res.json())

        bad_class = self.client.post("/api/settings", json={"active_classes": [999]})
        self.assertEqual(bad_class.status_code, 400)

        bad_model = self.client.post("/api/settings", json={"model_name": "nonexistent-model"})
        self.assertEqual(bad_model.status_code, 400)

    def test_detect_valid_and_invalid_payloads(self):
        bad_res = self.client.post("/api/detect", json={"image": "invalid-base64"})
        self.assertEqual(bad_res.status_code, 400)

        if not SAMPLE_IMAGE.exists():
            self.skipTest("Sample capture image not present")

        encoded = base64.b64encode(SAMPLE_IMAGE.read_bytes()).decode("ascii")
        res = self.client.post(
            "/api/detect",
            json={"image": f"data:image/jpeg;base64,{encoded}", "auto_capture": False},
        )
        self.assertEqual(res.status_code, 200)
        payload = res.json()
        self.assertEqual(payload["model_status"], "active")
        self.assertIn("Cat", payload["found_animals"])
        self.assertGreater(payload["highest_confidence"], 0.5)

    def test_manual_capture_and_delete_syncs_count(self):
        if not SAMPLE_IMAGE.exists():
            self.skipTest("Sample capture image not present")

        before_count = self.client.get("/api/status").json()["total_captures"]
        encoded = base64.b64encode(SAMPLE_IMAGE.read_bytes()).decode("ascii")

        cap_res = self.client.post(
            "/api/capture",
            json={"image": f"data:image/jpeg;base64,{encoded}", "animal": "Cat", "confidence": 0.9},
        )
        self.assertEqual(cap_res.status_code, 200)
        filename = cap_res.json()["filename"]
        self.assertTrue((CAPTURES_DIR / filename).exists())

        try:
            after_cap = self.client.get("/api/status").json()["total_captures"]
            self.assertEqual(after_cap, before_count + 1)

            del_res = self.client.delete(f"/api/captures/{filename}")
            self.assertEqual(del_res.status_code, 200)
            self.assertFalse((CAPTURES_DIR / filename).exists())

            after_del = self.client.get("/api/status").json()["total_captures"]
            self.assertEqual(after_del, before_count)
        finally:
            for orphan in (CAPTURES_DIR / filename, CAPTURES_DIR / f"{filename}.json"):
                if orphan.exists():
                    orphan.unlink()


if __name__ == "__main__":
    unittest.main()
