import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

AI_ROOT = str(Path(__file__).resolve().parents[1] / "ai-inference")
if AI_ROOT not in sys.path:
    sys.path.insert(0, AI_ROOT)

import numpy as np
from fastapi.testclient import TestClient
from app.main import app, models
from app.predictor import FEATURES


class InferenceApiTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def test_health(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)

    def test_predict_batch(self):
        healthy = {
            "device_id": "LED_002",
            "ambient_temp_c": 30,
            "driver_temp_c": 45,
            "led_temp_c": 45,
            "voltage_v": 220,
            "current_a": 0.12,
            "power_w": 25,
            "lumen_pct": 100,
            "display_sync_ok": True,
            "sync_error_count": 0,
        }
        overheating = dict(healthy, device_id="LED_001", driver_temp_c=85)
        passthrough = SimpleNamespace(transform=np.asarray)
        preprocessor = {"features": FEATURES, "imputer": passthrough, "scaler": passthrough}

        with patch.object(models, "preprocessor", preprocessor):
            response = self.client.post(
                "/api/v1/ai/predict-anomaly", json={"batch": [overheating, healthy]}
            )

        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertEqual(data["total_samples"], 2)
        self.assertEqual(data["results"][0]["fault_code"], "F01")
