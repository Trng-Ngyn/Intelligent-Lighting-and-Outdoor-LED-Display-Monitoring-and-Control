from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from fastapi.testclient import TestClient

from app.main import app
from app.model_loader import ModelBundle

PREDICT = "/api/v1/ai/predict-anomaly"
COMPACT = {"W": 48, "V": 220, "A": 0.42, "Temp": 57, "Lux": 1_000}
LEGACY = {
    "device_id": "LED-002",
    "ambient_temp_c": 29,
    "driver_temp_c": 57,
    "led_temp_c": 61,
    "power_w": 48,
    "voltage_v": 220,
    "current_a": 0.42,
    "lumen_pct": 96,
    "display_sync_ok": True,
    "sync_error_count": 0,
}


class InferenceApiTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = cls.enterClassContext(TestClient(app))

    def predict(self, *samples):
        response = self.client.post(PREDICT, json={"batch": list(samples)})
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertTrue(payload["success"])
        self.assertEqual(payload["total_samples"], len(samples))
        self.assertEqual(payload["model_status"]["autoencoder"], "loaded")
        return payload["results"]

    def test_health_requires_both_models(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {
            "status": "ok",
            "models": {
                "isolation_forest": "loaded", "autoencoder": "loaded",
                "preprocessor": "loaded", "threshold": "loaded",
            },
        })

    def test_compact_and_legacy_batches_preserve_order_and_priority(self):
        results = self.predict(
            dict(COMPACT, device_id="OVERHEAT", Temp=85, V=185, display_sync_ok=False),
            LEGACY,
            dict(LEGACY, device_id="SYNC", display_sync_ok=False),
            dict(COMPACT, Lux=650, baseline_lux=1_000),
        )
        self.assertEqual(
            [row["device_id"] for row in results], ["OVERHEAT", "LED-002", "SYNC", None]
        )
        self.assertEqual([row["fault_code"] for row in results], ["F01", None, "F04", "F03"])
        reasons = results[0]["reasons"]
        self.assertTrue(any("Isolation Forest" in reason for reason in reasons))
        self.assertTrue(any("Autoencoder" in reason for reason in reasons))
        self.assertGreater(results[0]["anomaly_score"], results[1]["anomaly_score"])
        self.assertFalse(results[1]["is_anomaly"])

    def test_f02_uses_device_baselines_and_voltage(self):
        results = self.predict(
            dict(COMPACT, A=0.55, current_baseline_a=0.42),
            dict(COMPACT, W=37, power_baseline_w=48),
            dict(COMPACT, W=61, power_baseline_w=48),
            dict(COMPACT, V=190),
            dict(COMPACT, W=25, A=0.12, power_baseline_w=25, current_baseline_a=0.12),
        )
        self.assertEqual([row["fault_code"] for row in results[:4]], ["F02"] * 4)
        self.assertNotEqual(results[4]["fault_code"], "F02")

    def test_exact_limits_and_missing_reference_do_not_assign_faults(self):
        results = self.predict(
            dict(COMPACT, Temp=80, V=198, A=0.5, W=38.4,
                 current_baseline_a=0.4, power_baseline_w=48, lumen_pct=80),
            dict(COMPACT, Lux=15),
            dict(LEGACY, driver_temp_c=None, led_temp_c=81),
            dict(LEGACY, sync_error_count=1),
        )
        self.assertIn(results[0]["fault_code"], [None, "ANOMALY"])
        self.assertIn(results[1]["fault_code"], [None, "ANOMALY"])
        self.assertEqual(results[2]["fault_code"], "F01")
        self.assertEqual(results[3]["fault_code"], "F04")

    def test_invalid_batches_return_422(self):
        for batch in ([], [COMPACT] * 501, [dict(COMPACT, W=-1)],
                      [dict(COMPACT, baseline_lux=0)], [dict(COMPACT, Temp=None)],
                      [dict(COMPACT, Lux=None)], [dict(COMPACT, A="Infinity")],
                      [dict(COMPACT, unknown_sensor=1)]):
            with self.subTest(length=len(batch), sample=batch[:1]):
                response = self.client.post(PREDICT, json={"batch": batch})
                self.assertEqual(response.status_code, 422, response.text)

        response = self.client.post(
            PREDICT,
            content='{"batch":[{"W":NaN,"V":220,"A":0.42,"Temp":57,"Lux":1000}]}',
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(response.status_code, 422, response.text)

    def test_missing_model_prevents_startup(self):
        with TemporaryDirectory() as empty_models, self.assertRaises(FileNotFoundError):
            ModelBundle.load(Path(empty_models))
