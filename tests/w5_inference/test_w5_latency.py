from time import perf_counter
from unittest import TestCase

from fastapi.testclient import TestClient

from app.main import app


class InferenceLatencyTests(TestCase):
    def test_warm_batch_of_50_under_150_ms(self):
        payload = {"batch": [
            {"device_id": f"LED-{index:03d}", "W": 48, "V": 220, "A": 0.42, "Temp": 57, "Lux": 1000}
            for index in range(50)
        ]}
        path = "/api/v1/ai/predict-anomaly"
        with TestClient(app) as client:
            self.assertEqual(client.post(path, json=payload).status_code, 200)
            start = perf_counter()
            response = client.post(path, json=payload)
            elapsed_ms = (perf_counter() - start) * 1000

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["total_samples"], 50)
        self.assertLess(elapsed_ms, 150)
