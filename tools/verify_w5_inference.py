"""Measure warm latency and F01/F02 classification over the labeled W3-ML simulation."""

import argparse
import csv
from collections import Counter
from math import ceil
from pathlib import Path
from statistics import median
from time import perf_counter

import httpx

REPO_ROOT = Path(__file__).resolve().parents[1]
DATASET = (
    REPO_ROOT / "W3-ML_starter_project" / "W3-ML" / "data" / "labeled" / "pilot_50_led_labeled.csv"
)
BATCH_SIZE = 50
PREDICT = "/api/v1/ai/predict-anomaly"
READINGS = (
    "ambient_temp_c", "driver_temp_c", "led_temp_c", "voltage_v", "current_a",
    "power_w", "lumen_pct", "current_baseline_a", "power_baseline_w",
)


def read_dataset(path: Path) -> tuple[list[dict], list[str]]:
    samples, labels = [], []
    with path.open(encoding="utf-8-sig", newline="") as source:
        for row in csv.DictReader(source):
            sample = {name: float(row[name]) for name in READINGS}
            sample["device_id"] = row["device_id"]
            sample["display_sync_ok"] = bool(int(row["display_sync_ok"]))
            sample["sync_error_count"] = int(row["sync_error_count"])
            samples.append(sample)
            labels.append(row["fault_code"])
    return samples, labels


def predict(client: httpx.Client, samples: list[dict]) -> tuple[list[str | None], float]:
    start = perf_counter()
    response = client.post(PREDICT, json={"batch": samples})
    response.raise_for_status()
    data = response.json()
    elapsed_ms = (perf_counter() - start) * 1000
    result_ids = [row["device_id"] for row in data["results"]]
    if not data["success"] or result_ids != [sample["device_id"] for sample in samples]:
        raise ValueError("Prediction results do not match the ordered input batch")
    return [row["fault_code"] for row in data["results"]], elapsed_ms


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8000", help="Service base URL")
    parser.add_argument("--dataset", type=Path, default=DATASET)
    args = parser.parse_args()
    samples, labels = read_dataset(args.dataset)
    if len(samples) < BATCH_SIZE:
        parser.error("The test dataset must contain at least 50 samples")

    latencies, predictions = [], []
    with httpx.Client(base_url=args.url, timeout=10, trust_env=False) as client:
        response = client.get("/health")
        response.raise_for_status()
        health = response.json()
        if health["status"] != "ok" or any(
            health["models"].get(model) != "loaded" for model in ("isolation_forest", "autoencoder")
        ):
            raise ValueError("Both inference models must be loaded")

        for _ in range(5):
            predict(client, samples[:BATCH_SIZE])

        for offset in range(0, len(samples), BATCH_SIZE):
            batch = samples[offset:offset + BATCH_SIZE]
            results, elapsed_ms = predict(client, batch)
            predictions.extend(results)
            if len(batch) == BATCH_SIZE:
                latencies.append(elapsed_ms)

    p95 = sorted(latencies)[ceil(0.95 * len(latencies)) - 1]
    slowest = max(latencies)
    print(f"{len(samples)} samples, {len(latencies)} HTTP batches of 50 (after 5 warm-ups)")
    print(f"Latency p50={median(latencies):.2f} ms, p95={p95:.2f} ms, max={slowest:.2f} ms")

    ok = slowest < 150
    expected_counts = Counter(labels)
    predicted_counts = Counter(predictions)
    correct_counts = Counter(expected for expected, found in zip(labels, predictions, strict=True)
                             if expected == found)
    for code in ("F01", "F02"):
        precision = correct_counts[code] / max(predicted_counts[code], 1)
        recall = correct_counts[code] / max(expected_counts[code], 1)
        print(f"{code}: {correct_counts[code]}/{expected_counts[code]} correct, "
              f"precision={precision:.2%}, recall={recall:.2%}")
        ok = ok and precision > 0.90 and recall > 0.90
    print("PASS" if ok else "FAIL")
    return int(not ok)


if __name__ == "__main__":
    raise SystemExit(main())
