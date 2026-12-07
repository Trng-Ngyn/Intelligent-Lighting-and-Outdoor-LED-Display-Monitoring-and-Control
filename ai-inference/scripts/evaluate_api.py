#!/usr/bin/env python3
"""Measure served predictions and HTTP latency on a labelled CSV."""

import argparse
import csv
import hashlib
import json
import math
import statistics
import time
from collections import Counter
from contextlib import closing, nullcontext
from datetime import datetime, timezone
from http.client import HTTPConnection, HTTPSConnection
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

FAULTS = ("F01", "F02", "F03", "F04")
KNOWN_LABELS = ("NORMAL", *FAULTS)
W3_CSV = Path("W3-ML_starter_project/W3-ML/data/labeled/pilot_50_led_labeled.csv")
NUMERIC_FEATURES = (
    "ambient_temp_c", "driver_temp_c", "led_temp_c", "voltage_v",
    "current_a", "power_w", "lumen_pct",
)
AT06_NUMBERS = (
    "voltage_v", "current_a", "requested_brightness_pct",
    "operating_temperature_c", "overheat_seconds", "telemetry_silence_seconds",
)
MODEL_KEYS = {"isolation_forest", "preprocessor", "autoencoder", "threshold"}


def as_bool(value):
    normalized = str(value).strip().lower()
    if normalized in {"1", "1.0", "true", "yes"}:
        return True
    if normalized in {"0", "0.0", "false", "no"}:
        return False
    raise ValueError(f"Invalid Boolean value {value!r}")


def model_sample(row):
    sample = {name: float(row[name]) for name in NUMERIC_FEATURES}
    sample.update(
        device_id=row["device_id"],
        display_sync_ok=as_bool(row["display_sync_ok"]),
        sync_error_count=int(float(row["sync_error_count"])),
    )
    for name in ("current_baseline_a", "power_baseline_w"):
        if row.get(name):
            sample[name] = float(row[name])
    return sample


def to_sample(row, taxonomy):
    if taxonomy == "w3-ml-v1":
        return model_sample(row)

    sample = {"device_id": row["device_id"], "taxonomy": taxonomy}
    for name in AT06_NUMBERS:
        if row.get(name):
            sample[name] = float(row[name])
    for name in ("relay_on", "dimming_stuck"):
        if row.get(name):
            sample[name] = as_bool(row[name])
    feature_fields = (*NUMERIC_FEATURES, "display_sync_ok", "sync_error_count")
    missing = [name for name in feature_fields if not row.get(name)]
    if not missing:
        sample["model_features"] = model_sample(row)
    elif any(row.get(name) for name in ("ambient_temp_c", "driver_temp_c", "led_temp_c", "lumen_pct",
                                         "display_sync_ok", "sync_error_count")):
        raise ValueError(f"Incomplete model features for {row['device_id']}: {', '.join(missing)}")
    return sample


def request_json(url, timeout, body=None, connection=None):
    headers = {"Content-Type": "application/json"} if body is not None else {}
    if connection is not None:
        destination = urlsplit(url)
        path = destination.path or "/"
        if destination.query:
            path += "?" + destination.query
        connection.request("POST" if body is not None else "GET", path, body=body, headers=headers)
        with connection.getresponse() as response:
            content = response.read()
            if not 200 <= response.status < 300:
                detail = content.decode("utf-8", errors="replace")
                raise RuntimeError(f"AI API returned HTTP {response.status}: {detail}")
            return json.loads(content), response.headers.get("Server-Timing", "")

    try:
        request = Request(url, data=body, headers=headers)
        with urlopen(request, timeout=timeout) as response:
            return json.load(response), response.headers.get("Server-Timing", "")
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"AI API returned HTTP {exc.code}: {detail}") from exc


def timing_ms(header, name):
    raw = header.partition(f"{name};dur=")[2].split(",", 1)[0].strip()
    try:
        value = float(raw)
    except ValueError:
        return None
    return value if math.isfinite(value) and value >= 0 else None


def post_batch(url, samples, taxonomy, timeout, connection=None):
    body = json.dumps({"batch": samples}, allow_nan=False).encode()
    reply, timing_header = request_json(url, timeout, body, connection)
    results = reply.get("results", [])
    if not reply.get("success") or reply.get("total_samples") != len(samples) or len(results) != len(samples):
        raise RuntimeError("AI API returned a mis-sized response")
    if any(result.get("device_id") != sample["device_id"] or result.get("taxonomy") != taxonomy
           for sample, result in zip(samples, results)):
        raise RuntimeError("AI API returned a different device or fault taxonomy")
    used = [taxonomy == "w3-ml-v1" or sample.get("model_features") is not None for sample in samples]
    if any(used):
        model_status = reply.get("model_status", {})
        if any(model_status.get(name) != "loaded" for name in MODEL_KEYS):
            raise RuntimeError(f"Incomplete model readiness: {model_status}")
        if any(bool(result.get("model_features_used")) != expected for result, expected in zip(results, used)):
            raise RuntimeError("Model use in the response differs from the requested input")
    return results, sum(used), timing_ms(timing_header, "inference"), timing_ms(timing_header, "app")


def percentile(values, pct):
    ordered = sorted(values)
    return ordered[math.ceil(pct * len(ordered)) - 1]


def binary_metrics(truth, predicted):
    count = Counter(zip(truth, predicted))
    tp, fp, tn, fn = (count[key] for key in ((True, True), (False, True), (False, False), (True, False)))
    precision = tp / (tp + fp) if tp + fp else 0
    recall = tp / (tp + fn) if tp + fn else 0
    return {
        "accuracy": (tp + tn) / len(truth), "precision": precision, "recall": recall,
        "f1": 2 * precision * recall / (precision + recall) if precision + recall else 0,
        "false_positive_rate": fp / (fp + tn) if fp + tn else 0,
        "tp": tp, "fp": fp, "tn": tn, "fn": fn,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, default=W3_CSV)
    parser.add_argument("--taxonomy", choices=("w3-ml-v1", "at06-v1"), default="w3-ml-v1")
    parser.add_argument("--dataset-kind", choices=("demo", "independent"), default="demo")
    parser.add_argument("--environment", default="local")
    parser.add_argument("--revision", default="")
    parser.add_argument("--url", default="http://127.0.0.1:18000/api/v1/ai/predict-anomaly")
    parser.add_argument("--health-url", help="Verify readiness before sending the first prediction")
    parser.add_argument("--reuse-connection", action="store_true",
                        help="Reuse a direct HTTP connection to the inference service when the server supports it")
    parser.add_argument("--batch-size", type=int, default=50)
    parser.add_argument("--timeout", type=float, default=30)
    parser.add_argument("--warmup-batches", type=int, default=3)
    parser.add_argument("--out-dir", type=Path, default=Path("reports/w6-run"))
    parser.add_argument("--check-targets", action="store_true", help="Return a nonzero exit code when a W6 gate fails")
    args = parser.parse_args()
    if not 1 <= args.batch_size <= 500 or args.warmup_batches < 0 or args.timeout <= 0:
        parser.error("Invalid batch size, warm-up count or timeout")
    if args.csv.resolve() == W3_CSV.resolve() and (args.taxonomy != "w3-ml-v1" or args.dataset_kind != "demo"):
        parser.error("The bundled W3 CSV uses w3-ml-v1 demo labels")
    with args.csv.open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    if len(rows) < args.batch_size:
        parser.error("The CSV must contain at least one full batch")

    truth_codes = [row["fault_code"].strip().upper() for row in rows]
    if any(code not in (*KNOWN_LABELS, "ANOMALY") for code in truth_codes):
        parser.error("fault_code must be NORMAL, F01–F04, or ANOMALY")
    truth_anomalies = [code != "NORMAL" for code in truth_codes]
    for row, truth in zip(rows, truth_anomalies):
        if row.get("anomaly_label") and as_bool(row["anomaly_label"]) != truth:
            parser.error("anomaly_label conflicts with fault_code")
    samples = [to_sample(row, args.taxonomy) for row in rows]
    connection_context = nullcontext()
    if args.reuse_connection:
        endpoint = urlsplit(args.url)
        health_endpoint = urlsplit(args.health_url) if args.health_url else endpoint
        if (endpoint.scheme, endpoint.netloc) != (health_endpoint.scheme, health_endpoint.netloc):
            parser.error("--reuse-connection requires the prediction and health URLs to use the same origin")
        if endpoint.scheme not in {"http", "https"} or not endpoint.hostname or endpoint.username is not None:
            parser.error("--reuse-connection requires a direct HTTP or HTTPS URL")
        connection_type = HTTPSConnection if endpoint.scheme == "https" else HTTPConnection
        connection_context = closing(connection_type(endpoint.hostname, endpoint.port, timeout=args.timeout))

    readiness_ms = None
    timings, inference_timings, api_timings, predictions, warmup_times = [], [], [], [], []
    model_samples = 0
    with connection_context as connection:
        if args.health_url:
            started = time.perf_counter()
            health, _ = request_json(args.health_url, args.timeout, connection=connection)
            readiness_ms = round((time.perf_counter() - started) * 1000, 3)
            if health.get("status") != "ok":
                raise RuntimeError("AI API is not ready")

        for _ in range(args.warmup_batches):
            started = time.perf_counter()
            post_batch(args.url, samples[:args.batch_size], args.taxonomy, args.timeout, connection)
            warmup_times.append(round((time.perf_counter() - started) * 1000, 3))

        for start in range(0, len(samples), args.batch_size):
            batch = samples[start:start + args.batch_size]
            started = time.perf_counter()
            result, used, inference_ms, api_ms = post_batch(args.url, batch, args.taxonomy, args.timeout, connection)
            elapsed_ms = (time.perf_counter() - started) * 1000
            if len(batch) == args.batch_size:
                timings.append(elapsed_ms)
                inference_timings.append(inference_ms)
                api_timings.append(api_ms)
            predictions.extend(result)
            model_samples += used

    predicted_codes = [row.get("fault_code") or "NORMAL" for row in predictions]
    metrics = binary_metrics(truth_anomalies, [p["is_anomaly"] for p in predictions])
    classes = {}
    for label in KNOWN_LABELS:
        c = binary_metrics([code == label for code in truth_codes], [code == label for code in predicted_codes])
        classes[label] = {k: c[k] for k in ("precision", "recall", "f1")}
        classes[label]["support"] = truth_codes.count(label)
    exact_accuracy = sum(a == b for a, b in zip(truth_codes, predicted_codes)) / len(rows)
    over_limit = [index + 1 for index, ms in enumerate(timings) if ms >= 150]
    reported_inference_times = [ms for ms in inference_timings if ms is not None]
    reported_api_times = [ms for ms in api_timings if ms is not None]
    latency = {
        "batch_size": args.batch_size, "batches_measured": len(timings),
        "mean_ms": statistics.mean(timings), "p50_ms": percentile(timings, 0.50),
        "p95_ms": percentile(timings, 0.95), "p99_ms": percentile(timings, 0.99),
        "max_ms": max(timings), "batches_over_or_equal_150ms": len(over_limit),
        "over_limit_batch_numbers": over_limit,
        "batch_times_ms": [round(ms, 3) for ms in timings],
        "inference_times_ms": inference_timings,
        "max_inference_ms": max(reported_inference_times, default=None),
        "api_times_ms": api_timings,
        "max_api_ms": max(reported_api_times, default=None),
        "reuse_connection_requested": args.reuse_connection,
        "readiness_ms": readiness_ms,
        "warmup_times_ms": warmup_times, "partial_batch_excluded_from_latency": len(samples) % args.batch_size,
    }
    targets = {
        "each_batch_of_50_under_150_ms": args.batch_size == 50 and not over_limit,
        "binary_accuracy_above_90_percent": metrics["accuracy"] > .90,
        "exact_code_accuracy_above_90_percent": exact_accuracy > .90,
        "normal_and_all_four_faults_present": all(row["support"] for row in classes.values()),
    }
    report = {
        "recorded_at": datetime.now(timezone.utc).isoformat(), "environment": args.environment,
        "revision": args.revision, "taxonomy": args.taxonomy, "dataset": args.csv.name,
        "dataset_kind": args.dataset_kind, "dataset_sha256": hashlib.sha256(args.csv.read_bytes()).hexdigest(),
        "total_samples": len(rows), "model_feature_samples": model_samples,
        "model_signal_count": sum(row.get("model_anomaly", False) for row in predictions),
        "model_signal_on_normal_labels": sum(
            row.get("model_anomaly", False) and label == "NORMAL"
            for row, label in zip(predictions, truth_codes)),
        "binary_anomaly_metrics": metrics,
        "fault_code_exact_accuracy": exact_accuracy, "per_class": classes, "latency": latency, "targets": targets,
    }

    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "w6_api_evaluation.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    lines = [
        "# W6 API evaluation", "",
        f"- Environment — {args.environment}", f"- Taxonomy — {args.taxonomy}",
        f"- Dataset — {args.csv.name} ({args.dataset_kind})",
        f"- Samples — {len(rows)} ({model_samples} with model features)",
        f"- Generic model signals on NORMAL labels — {report['model_signal_on_normal_labels']}",
        f"- Binary accuracy / precision / recall — {metrics['accuracy']:.2%} / {metrics['precision']:.2%} / {metrics['recall']:.2%}",
        f"- Exact fault-code accuracy — {exact_accuracy:.2%}",
        f"- Full batches of {args.batch_size} — {len(timings)}",
        f"- P95 / P99 / max — {latency['p95_ms']:.2f} / {latency['p99_ms']:.2f} / {latency['max_ms']:.2f} ms",
        f"- Batches at or above 150 ms — {len(over_limit)}",
        f"- First measured prediction — {timings[0]:.2f} ms",
        "", "| Label | Support | Precision | Recall | F1 |", "|---|---:|---:|---:|---:|",
    ]
    for label, row in classes.items():
        lines.append(f"| {label} | {row['support']} | {row['precision']:.2%} | {row['recall']:.2%} | {row['f1']:.2%} |")
    if readiness_ms is not None:
        lines.extend(["", f"- Readiness GET before predictions — {readiness_ms:.2f} ms"])
    if reported_inference_times:
        lines.extend(["", f"- Max inference time reported by AI — {latency['max_inference_ms']:.2f} ms"])
    if reported_api_times:
        lines.append(f"- Max time inside the API — {latency['max_api_ms']:.2f} ms")
    if args.reuse_connection:
        lines.append("- HTTP connection reuse requested")
    for index in over_limit:
        inference_ms = inference_timings[index - 1]
        detail = f", AI processing {inference_ms:.2f} ms" if inference_ms is not None else ""
        api_ms = api_timings[index - 1]
        if api_ms is not None:
            detail += f", API {api_ms:.2f} ms"
        lines.append(f"- Batch {index} exceeded the target, HTTP {timings[index - 1]:.2f} ms{detail}.")
    lines.extend(["", "Demo data validates the packaged flow under test conditions." if args.dataset_kind == "demo"
                  else "Independent labelling and the environment are supplied by the evaluator.", ""])
    (args.out_dir / "w6_api_evaluation.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    if args.check_targets and not all(targets.values()):
        raise SystemExit("A W6 target was not met. See the saved evidence.")


if __name__ == "__main__":
    main()
