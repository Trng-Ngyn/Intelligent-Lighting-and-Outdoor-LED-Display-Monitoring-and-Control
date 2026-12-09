import sys
import time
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


class InferenceBatchTests(unittest.TestCase):
    def test_batch_50_latency(self):
        client = TestClient(app)
        self.addCleanup(client.close)
        sample = {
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
        batch = [dict(sample, device_id=f"LED_{i:03d}") for i in range(50)]
        passthrough = SimpleNamespace(transform=np.asarray)
        preprocessor = {"features": FEATURES, "imputer": passthrough, "scaler": passthrough}

        with patch.object(models, "preprocessor", preprocessor):
            start = time.perf_counter()
            response = client.post("/api/v1/ai/predict-anomaly", json={"batch": batch})
            elapsed_ms = (time.perf_counter() - start) * 1000

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["total_samples"], len(batch))
        print(f"50-sample request latency: {elapsed_ms:.2f} ms")
