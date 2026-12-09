#!/usr/bin/env bash
set -euo pipefail

if [[ $# -lt 1 ]]; then
  printf 'Usage: bash %s quick|load|energy|energy-check [energy-run-directory]\n' "$0" >&2
  exit 2
fi

cd /home/nhath/W6-TL
export W6_DE_REPO=/home/nhath/pccom-main
export W6_DE_RUNTIME=/home/nhath/w6-de-config
compose=(docker compose -p w6-tl -f docker-compose.yml -f compose.w6-de.yml)

mode=$1
rate=0
duration=0
case "$mode" in
  quick) rate=100; duration=10 ;;
  load) rate=600; duration=30 ;;
  energy) rate=10 ;;
  energy-check)
    if [[ $# -ne 2 || ! -r "$2/energy-expected.json" ]]; then
      printf 'Pass the evidence directory printed by the energy run.\n' >&2
      exit 2
    fi
    out=$(realpath -- "$2")
    ;;
  *)
    printf 'Unknown mode: %s\n' "$mode" >&2
    exit 2
    ;;
esac

if [[ "$mode" == energy-check ]]; then
  db_api="$W6_DE_RUNTIME/secrets/db_api"
  test -r "$db_api" || { printf 'Cannot read the DB API credential file.\n' >&2; exit 1; }
  run_args=(-v "$db_api:/run/w6-test/db-api:ro"
    -e PGUSER=pccom_api -e PGPASSWORD_FILE=/run/w6-test/db-api)
else
  out=$(mkdir -p "$PWD/w6-evidence" && mktemp -d "$PWD/w6-evidence/$(date -u +%Y%m%dT%H%M%SZ)-$mode.XXXXXX")
  publisher="$PWD/certs/client/esp32-device-01"
  ca="$PWD/mosquitto/certs/ca.crt"
  for source in "$ca" "$publisher.crt" "$publisher.key" "$W6_DE_RUNTIME/registry.json"; do
    test -r "$source" || { printf 'Cannot read %s\n' "$source" >&2; exit 1; }
  done
  run_args=(-v "$ca:/run/w6-test/ca.crt:ro"
    -v "$publisher.crt:/run/w6-test/publisher.crt:ro"
    -v "$publisher.key:/run/w6-test/publisher.key:ro"
    -v "$W6_DE_RUNTIME/registry.json:/run/w6-test/registry.json:ro")
fi

printf 'Evidence directory: %s\n' "$out"
"${compose[@]}" run --rm --no-deps -T --user "$(id -u):$(id -g)" \
  "${run_args[@]}" -v "$out:/run/w6-evidence" \
  --entrypoint python ingestion -u - "$mode" "$rate" "$duration" <<'PY' 2>&1 | tee "$out/$mode.log"
from collections import Counter
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
import os
from pathlib import Path
import sys
from threading import Event
import time
from uuid import UUID, uuid4

import paho.mqtt.client as mqtt

from ingestion.worker import database_connection


OUTPUT = Path("/run/w6-evidence")
CONFIG = Path("/run/w6-test")
TOPIC = "telemetry/v1/SITE_01/light/LGT_NODE_001"
ID_FIELDS = ("tenant_id", "site_id", "asset_id")


def iso(timestamp):
    return timestamp.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def write_json(name, value):
    (OUTPUT / name).write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def identifiers(asset):
    return tuple(UUID(asset[field]) for field in ID_FIELDS)


def test_asset():
    registry = json.loads((CONFIG / "registry.json").read_text(encoding="utf-8"))
    matches = [asset for asset in registry["assets"]
               if (asset["field_site"], asset["device_code"], asset["kind"])
               == ("SITE_01", "LGT_NODE_001", "lighting")]
    if len(matches) != 1:
        raise SystemExit("Registry must contain exactly one binding for the W6 test asset.")
    return matches[0]


def event(asset, sequence, source_time, metrics):
    return {
        "schema_version": 1,
        "message_type": "telemetry.lighting",
        **{field: str(UUID(asset[field])) for field in (*ID_FIELDS, "device_id")},
        "message_id": str(uuid4()),
        "source_time": iso(source_time),
        "received_time": iso(datetime.now(timezone.utc)),
        "sequence": sequence,
        "firmware": asset["firmware"],
        "clock_quality": "synced",
        "metrics": metrics,
    }


def load_events(asset, rate, duration):
    first_time = datetime.now(timezone.utc) - timedelta(seconds=duration)
    metrics = {"power_w": {"value": 7, "unit": "W", "quality": "estimated"}}
    return [
        event(asset, index, first_time + timedelta(seconds=index / rate), metrics)
        for index in range(rate * duration)
    ]


def energy_events(conn, asset):
    midnight = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=1)
    days = []
    for offset in range(2, 13):
        day = midnight - timedelta(days=offset)
        populated, = conn.execute("""
            SELECT EXISTS (
                SELECT 1 FROM lighting.telemetry_lighting
                WHERE tenant_id = %s AND site_id = %s AND asset_id = %s
                  AND source_time >= %s AND source_time < %s
                  AND energy_interval_wh IS NOT NULL
            )
        """, (*identifiers(asset), day, day + timedelta(days=1))).fetchone()
        if not populated:
            days.append(day)
        if len(days) == 2:
            break
    if len(days) != 2:
        raise SystemExit("Could not find two closed UTC days without prior energy samples for this asset.")
    first, second = sorted(days)
    points = [(first, 1, 10, 10), (first, 1, 20, 15), (first, 2, 10, 5), (second, 1, 10, 6)]
    expected = {"asset": {field: asset[field] for field in ID_FIELDS}, "hourly": {}, "daily": {}}
    messages = []
    for sequence, (day, hour, minute, watt_hours) in enumerate(points):
        source_time = day.replace(hour=hour, minute=minute, microsecond=0)
        metrics = {"energy_interval_wh": {"value": watt_hours, "unit": "Wh", "quality": "estimated"}}
        message = event(asset, sequence, source_time, metrics)
        message["energy_interval_start"] = iso(source_time - timedelta(minutes=5))
        messages.append(message)
        hour_key = iso(day.replace(hour=hour))
        day_key = iso(day)
        expected["hourly"][hour_key] = expected["hourly"].get(hour_key, 0) + watt_hours
        expected["daily"][day_key] = expected["daily"].get(day_key, 0) + watt_hours
    expected["raw"] = {
        message["message_id"]: message["metrics"]["energy_interval_wh"]["value"]
        for message in messages
    }
    write_json("energy-expected.json", expected)
    return messages


def recorded(conn, asset, earliest_source, message_ids):
    return {
        row[0] for row in conn.execute("""
            SELECT message_id FROM lighting.telemetry_lighting
            WHERE tenant_id = %s AND site_id = %s AND asset_id = %s
              AND source_time >= %s AND message_id = ANY(%s::uuid[])
        """, (*identifiers(asset), earliest_source, message_ids)).fetchall()
    }


def pause_until(deadline):
    remaining = deadline - time.monotonic()
    if remaining > 0:
        time.sleep(remaining)


def benchmark(conn, asset, mode, rate, duration):
    messages = energy_events(conn, asset) if mode == "energy" else load_events(asset, rate, duration)
    message_ids = [UUID(message["message_id"]) for message in messages]
    earliest_source = min(datetime.fromisoformat(message["source_time"]) for message in messages)
    with (OUTPUT / "publisher.jsonl").open("w", encoding="utf-8") as manifest:
        for message in messages:
            manifest.write(json.dumps(message, separators=(",", ":")) + "\n")

    connected = Event()
    connection_result = []
    acknowledgments = Counter()
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, protocol=mqtt.MQTTv5,
                         client_id=f"pccom-w6-test-{uuid4().hex}", reconnect_on_failure=False)
    client.connect_timeout = 5
    client.max_inflight_messages_set(1000)
    client.max_queued_messages_set(3000)
    client.tls_set(str(CONFIG / "ca.crt"), str(CONFIG / "publisher.crt"), str(CONFIG / "publisher.key"))

    def on_connect(client, userdata, flags, reason, properties):
        connection_result.append(reason)
        connected.set()

    def on_publish(client, userdata, mid, reason, properties):
        acknowledgments[str(reason)] += 1

    client.on_connect = on_connect
    client.on_publish = on_publish
    client.connect(os.getenv("MQTT_HOST", "mosquitto"), int(os.getenv("MQTT_PORT", "8883")))
    client.loop_start()
    publish_errors = Counter()
    try:
        if not connected.wait(8):
            raise RuntimeError("Broker did not send CONNACK.")
        if connection_result[0].is_failure:
            raise RuntimeError(f"Broker refused connection: {connection_result[0]}")

        started_at = iso(datetime.now(timezone.utc))
        start = time.monotonic()
        for index, message in enumerate(messages):
            pause_until(start + index / rate)
            publication = client.publish(TOPIC, json.dumps(message, separators=(",", ":")), qos=1)
            if publication.rc != mqtt.MQTT_ERR_SUCCESS:
                publish_errors[mqtt.error_string(publication.rc)] += 1

        pause_until(start + duration)
        window_rows = recorded(conn, asset, earliest_source, message_ids)
        measured_seconds = time.monotonic() - start
        observed = window_rows
        drain_deadline = time.monotonic() + 15
        while len(observed) < len(message_ids) and time.monotonic() < drain_deadline:
            time.sleep(0.25)
            observed = recorded(conn, asset, earliest_source, message_ids)
    finally:
        client.disconnect()
        client.loop_stop()

    missing = set(message_ids) - observed
    throughput = len(window_rows) / measured_seconds
    loss_pct = 100 * len(missing) / len(message_ids)
    if mode == "load":
        passed = throughput > 500 and len(missing) * 1000 < len(message_ids)
    else:
        passed = not missing

    results = {
        "mode": mode,
        "data": "synthetic MQTT QoS 1",
        "topic": TOPIC,
        "started_at_utc": started_at,
        "finished_at_utc": iso(datetime.now(timezone.utc)),
        "target_rate_msg_s": rate,
        "target_duration_seconds": duration,
        "expected_unique": len(message_ids),
        "publish_queued": len(message_ids) - sum(publish_errors.values()),
        "publisher_errors": dict(publish_errors),
        "broker_pubacks": dict(acknowledgments),
        "committed_unique_at_window_end": len(window_rows),
        "observed_window_seconds": round(measured_seconds, 6),
        "throughput_db_msg_s": round(throughput, 6),
        "committed_unique_after_drain": len(observed),
        "missing_unique_after_drain": len(missing),
        "end_to_end_loss_pct": round(loss_pct, 6),
        "passed": passed,
    }
    write_json("result.json", results)
    write_json("missing-ids.json", sorted(map(str, missing)))
    print(json.dumps(results, indent=2))
    return passed


def check_energy(conn):
    expected = json.loads((OUTPUT / "energy-expected.json").read_text(encoding="utf-8"))
    asset = identifiers(expected["asset"])
    expected_raw = expected["raw"]
    raw = {
        str(mid): energy for mid, energy in conn.execute("""
            SELECT message_id, energy_interval_wh
            FROM lighting.telemetry_lighting
            WHERE tenant_id = %s AND site_id = %s AND asset_id = %s
              AND message_id = ANY(%s::uuid[])
        """, (*asset, [UUID(mid) for mid in expected_raw])).fetchall()
    }
    raw_match = all(raw.get(mid) == Decimal(wh) for mid, wh in expected_raw.items())
    rows = []
    for granularity in ("hourly", "daily"):
        values = expected[granularity]
        actual = {
            iso(bucket): energy for bucket, energy in conn.execute(f"""
                SELECT bucket, energy_wh FROM lighting.energy_lighting_{granularity}
                WHERE tenant_id = %s AND site_id = %s AND asset_id = %s
                  AND bucket = ANY(%s::timestamptz[])
            """, (*asset, [datetime.fromisoformat(bucket) for bucket in values])).fetchall()
        }
        for bucket, value in values.items():
            result = actual.get(bucket)
            rows.append({"granularity": granularity, "bucket_utc": bucket, "expected_wh": value,
                         "actual_wh": str(result) if result is not None else None,
                         "match": result == Decimal(value)})

    report = {"data": "synthetic fixture", "raw_matches_manifest": raw_match,
              "buckets": rows, "passed": raw_match and all(row["match"] for row in rows)}
    write_json("energy-check.json", report)
    print(json.dumps(report, indent=2))
    return report["passed"]


mode, rate, duration = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
with database_connection() as conn:
    if mode == "energy-check":
        passed = check_energy(conn)
    else:
        passed = benchmark(conn, test_asset(), mode, rate, duration)
raise SystemExit(0 if passed else 1)
PY
