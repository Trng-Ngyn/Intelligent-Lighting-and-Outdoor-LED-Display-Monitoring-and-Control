"""Run SCRUM-59 on a new, disposable DB only. Does not contact the MQTT broker."""
import argparse
import copy
import csv
import io
import tempfile
from contextlib import redirect_stdout
from types import SimpleNamespace
import os
import secrets
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import NAMESPACE_URL, uuid4, uuid5

import psycopg

from observe import DAY, HERE, export, observe, query, write_json

ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "src"))
from ingestion.adapters import TopicAdapter  # noqa: E402
from ingestion.fixtures import demo_registry  # noqa: E402
from ingestion.publish_demo import encode, packet, topic_for  # noqa: E402
from ingestion.registry import register_assets  # noqa: E402
from ingestion.worker import BatchStore, Delivery, PayloadValidator, SCHEMA_DIR  # noqa: E402

ZERO = datetime(2026, 12, 15, tzinfo=timezone.utc)  # synthetic fixture time
END = ZERO + DAY
IMAGE = ("timescale/timescaledb:2.32.0-pg17@sha256:"
         "6a6b7d7a346d7c6be03a310c240706f3bbc6d7adbdf3fbc07823570b34337f5e")


def require(value, msg):
    if not value:
        raise RuntimeError(msg)


def seed(db):
    name, empty = db.execute(
        "SELECT current_database(),to_regnamespace('lighting') IS NULL").fetchone()
    require(name.startswith("w8_sandbox_") and empty, "Need a fresh, disposable database.")
    for path in (ROOT / "docs/data_contracts/001_init.sql", ROOT / "sql/w5_ingestion.sql",
                 *sorted((ROOT / "database/staging").glob("*.sql"))):
        db.execute(path.read_text(encoding="utf-8-sig"))
    registry = demo_registry()
    registry["assets"] = [registry["assets"][0], registry["assets"][2]]
    for asset in registry["assets"]:
        asset["heartbeat_s"] = 60
    register_assets(db, registry, allow_demo=True)
    db.execute("UPDATE lighting.assets SET commissioned_at=%s", (ZERO,))
    store = BatchStore(db, PayloadValidator(SCHEMA_DIR, TopicAdapter(enforce=True)))
    records, expected, sources = [], [], {}
    for kind, wh in [("lighting", 1), ("led", 2)]:
        for seq in range(1, 1441):
            t = ZERO + timedelta(minutes=seq)
            mid = uuid5(NAMESPACE_URL, f"pccom/scrum59/demo/{kind}/{seq}")
            payload = packet(kind, mid, seq, t, wh, 60)
            payload["received_time"] = payload["source_time"]
            records.append(Delivery(topic_for(kind), encode(payload), received_time=t))
            expected.append((payload["asset_id"], str(mid)))
            sources[kind, seq] = payload
    for index in range(0, len(records), 240):
        batch = records[index:index + 240]
        require(store.save_batch(batch) == (len(batch), 0, 0), "Unexpected write result")
    require(store.save_batch([records[0], records[-1]]) == (0, 2, 0), "Replay check failed")
    bad = copy.deepcopy(sources["lighting", 1])
    bad["metrics"]["power_w"]["value"] = 99
    conflict = Delivery(topic_for("lighting"), encode(bad), received_time=END)
    require(store.save_batch([conflict]) == (0, 0, 1), "Conflict not quarantined")
    for relation in ["telemetry_lighting", "telemetry_led"]:
        # No post hoc data changes to make the manifest match.
        require(db.execute(f"SELECT count(*) FROM lighting.{relation}").fetchone()[0] == 1440,
                "Unexpected stored count")
    got = db.execute(
        "SELECT asset_id::text,message_id::text FROM lighting.ingestion_receipts"
    ).fetchall()
    require(set(got) == set(expected), "Different receipt ID set")
    alerts = []
    for i, (kind, seq) in enumerate([("lighting", 51), ("lighting", 110),
                                     ("led", 456), ("led", 1400)], start=1):
        p = sources[kind, seq]
        delay = 181 if i == 4 else 1
        alerts.append((p["tenant_id"], p["site_id"], p["asset_id"], p["message_id"],
                       str(uuid5(NAMESPACE_URL, "demo-alert-" + str(i))), "F0" + str(i),
                       p["source_time"], ZERO + timedelta(minutes=seq, seconds=delay)))
    # These are history-storage fixtures, not results from the AI model.
    for row in alerts + [alerts[-1]]:
        db.execute("""
        INSERT INTO lighting.ai_alerts
          (tenant_id,site_id,asset_id,source_message_id,correlation_id,fault_code,
           severity,message,source_time,received_at)
        VALUES (%s,%s,%s,%s,%s,%s,'INFO','SCRUM-59 synthetic storage test',%s,%s)
        ON CONFLICT (tenant_id,site_id,asset_id,source_message_id,fault_code) DO NOTHING
        """, row)
    stored = db.execute("SELECT fault_code,source_message_id FROM lighting.ai_alerts").fetchall()
    require(sorted(stored) == [(r[5], r[3]) for r in alerts], "Different alert pair set")
    for kind in ("lighting", "led"):
        db.execute("CALL refresh_continuous_aggregate('lighting.energy_" + kind +
                   "_hourly', %s::timestamptz, %s::timestamptz)",
                   (ZERO + timedelta(microseconds=1), END + timedelta(microseconds=1)))

    return store


def replay(db, store, cmd, out):
    """Replay 29 additional synthetic days and run the export scheduler with a virtual clock."""
    start = END - 30 * DAY
    db.execute("UPDATE lighting.assets SET commissioned_at=%s", (start,))
    for day in range(29):
        rows = []
        for kind, wh in [("lighting", 1), ("led", 2)]:
            for minute in range(1, 1441):
                t = start + day * DAY + timedelta(minutes=minute)
                key = uuid5(NAMESPACE_URL, f"pccom/scrum59/replay/{day}/{kind}/{minute}")
                msg = packet(kind, key, day * 1440 + minute, t, wh, 60)
                msg["received_time"] = msg["source_time"]
                rows.append(Delivery(topic_for(kind), encode(msg), received_time=t))
        for i in range(0, len(rows), 240):
            require(store.save_batch(rows[i:i + 240]) == (240, 0, 0), "Replay write error")
    for kind in ("lighting", "led"):
        db.execute("CALL refresh_continuous_aggregate('lighting.energy_" + kind +
                   "_hourly', %s::timestamptz, %s::timestamptz)",
                   (start + timedelta(microseconds=1), END + timedelta(microseconds=1)))
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        args = SimpleNamespace(start=start, out=root, release="synthetic-clock",
                               approval="lab-only", container="lab", database="lab")
        with redirect_stdout(io.StringIO()):
            for d in range(32):
                observe(args, cmd, start + d * DAY + timedelta(minutes=30))
            observe(args, cmd, END + 2 * DAY)
        with (root / "progress.csv").open(encoding="utf-8") as fp:
            records = list(csv.DictReader(fp))
        require(len(records) == 60 and len(list(root.glob("day-*-first/summary.json"))) == 30
                and len(list(root.glob("day-*-recheck/summary.json"))) == 30, "Missing exports")
        for row in records:
            require(row["version"] == "recheck" and row["matched"] == "24" and
                    row["covered"] == row["expected"] == row["stored"] == row["receipts"]
                    == row["unique_ids"] == "1440", "Unexpected daily metrics")
        totals = {kind: sum(Decimal(r["kwh"]) for r in records if r["kind"] == kind)
                  for kind in ("lighting", "led")}
        require(totals == {"lighting": Decimal("43.2"), "led": Decimal("86.4")},
                "Energy totals were double counted")
        columns = ("day", "kind", "covered", "stored", "receipts", "matched", "kwh")
        compact = [{k: r[k] for k in columns} for r in records]
        with (out / "synthetic-days.csv").open("x", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(compact[0]), lineterminator="\n")
            w.writeheader()
            w.writerows(compact)
        write_json(out / "replay.json", {
            "scope": "SYNTHETIC_ACCELERATED_REPLAY_ONLY", "live_observation": False,
            "day_windows": 30, "first_exports": 30, "rechecks": 30, "rollup_rows": 60,
            "hourly_groups_matched": sum(int(r["matched"]) for r in records),
            "unique_records": sum(int(r["unique_ids"]) for r in records),
            "kwh_by_kind": totals, "manual_refresh": True,
            "test": "day grouping, export, resume and no double counting, no 30-day uptime claim"
        })
    print("PASS | simulated calendar only | 30 first + 30 rechecks | 86400 rows")


def check_counter(db, store, cmd, out):
    """Exercise resets, missing data and late arrivals outside the baseline day."""
    asset = demo_registry()["assets"][1]
    asset.update(heartbeat_s=10, energy_mode="counter")
    register_assets(db, {"version": 1, "assets": [asset]}, allow_demo=True)
    db.execute("UPDATE lighting.assets SET commissioned_at=%s WHERE asset_id=%s",
               (END, asset["asset_id"]))
    # Reuse the writer's session-local batch tables, reload the new test binding.
    store.last_route_refresh = 0
    store.refresh_routes()
    hi = END + timedelta(hours=1)

    def find(data, section):
        return next(r for r in data[section] if r["asset_id"] == asset["asset_id"])

    idle = query(cmd, END, hi, hi)
    before = find(idle, "quality")
    fresh = find(idle, "freshness")
    require(before["covered"] == 0 and before["expected"] == 360 and fresh["stale_180"]
            and fresh["status"] == "NEVER_SEEN", "Silent asset disappeared")
    epoch = str(uuid5(NAMESPACE_URL, "pccom/scrum59/counter"))

    def send(seq, reading, received):
        t = END + timedelta(seconds=seq * 10)
        rx = END + timedelta(seconds=received)
        key = uuid5(NAMESPACE_URL, f"pccom/scrum59/counter/{seq}")
        p = packet("lighting", key, seq, t, 1, 10)
        p.update(asset_id=asset["asset_id"], device_id=asset["device_id"],
                 received_time=rx.isoformat().replace("+00:00", "Z"), counter_epoch=epoch)
        p.pop("energy_interval_start")
        p["metrics"].pop("energy_interval_wh")
        p["metrics"]["energy_register_wh"] = dict(value=reading, unit="Wh", quality="measured")
        event = Delivery("telemetry/v1/W5_DEMO/light/W5_LIGHT_002", encode(p), received_time=rx)
        require(store.save_batch([event]) == (1, 0, 0), "Counter write error")

    for event in [(1, 100, 10), (3, 106, 30), (2, 102, 31), (4, 1, 40), (5, 4, 250)]:
        send(*event)
    result = query(cmd, END, hi, hi)
    q = find(result, "quality")
    e = find(result, "energy")
    require(e["raw_wh"] == e["estimated_wh"] == 9 and e["excluded"] == 2
            and q["counter_gaps"] == 2 and q["out_of_order"] == q["delay_gt180"] == 1
            and q["covered"] == 5 and q["gaps_gt180"] == 2, "Wrong counter or DQ result")
    send(350, 6, 3500)
    send(370, 8, 3700)
    stop = hi + timedelta(hours=1)
    bridge = find(query(cmd, hi, stop, stop), "quality")
    require(bridge["carry_in_s"] == 100 and bridge["cross_boundary_stale"],
            "Did not see a 200 s gap split across two reporting periods")
    write_json(out / "counter.json", {
        "scope": "SYNTHETIC_NEGATIVE_CASES_OUTSIDE_BASELINE",
        "before_first_message": fresh["status"], "expected_per_hour": before["expected"],
        "covered_before": before["covered"], "covered_after": q["covered"],
        "readings_wh_in_receive_order": [100, 106, 102, 1, 4],
        "out_of_order": q["out_of_order"], "delay_gt180": q["delay_gt180"],
        "gaps_gt180": q["gaps_gt180"], "first_or_reset_gaps": q["counter_gaps"],
        "estimated_wh": e["estimated_wh"], "measured_interval_wh": e["measured_wh"],
        "stale_split_100s_plus_100s": bridge["cross_boundary_stale"]
    })
    print("PASS | counter 9 Wh estimated | never seen, late, out-of-order, reset")


def rehearse(db, cmd, out, replay_30=False):
    store = seed(db)
    data = query(cmd, ZERO, END, END)
    require(len(data["quality"]) == 2 and len(data["energy"]) == 48, "Unexpected group count")
    for r in data["quality"]:
        require(r["covered"] == r["expected"] == r["unique_ids"] == r["stored"]
                == r["receipts"] == 1440 and not r["duplicate_rows"] and not r["bad_receipts"]
                and not r["receipts_without_data"], "Quality mismatch")
    for r in data["energy"]:
        expected = Decimal(60 if r["kind"] == "lighting" else 120)
        require(r["result"] == "MATCH" and r["raw_wh"] == r["aggregate_wh"] == expected
                and r["valid_samples"] == 60, "Hourly mismatch")
    require(data["database"][0]["conflicting_id_all_sites"] == 1, "Conflict count mismatch")
    require(sum(r["linked"] for r in data["alerts"]) == 4, "Alert source mismatch")
    for seconds in (180, 181):
        rows = query(cmd, ZERO, END, END + timedelta(seconds=seconds))["freshness"]
        require(len(rows) == 2 and all(r["stale_180"] == (seconds > 180) for r in rows),
                "Wrong freshness boundary")
    checks = {"unique_offered": 2880, "receipt_id_set": "MATCH", "replays_ignored": 2,
              "conflict_to_dlq": 1, "ai_fixtures": 4, "ai_replay_ignored": 1,
              "hourly_matches": 48, "manual_hourly_refresh": True,
              "at_180s_stale": False, "at_181s_stale": True,
              "ai_inference_tested": False, "mqtt_tested": False,
              "executed_utc": datetime.now(timezone.utc).isoformat()}
    export(out, data, ZERO, END, "SYNTHETIC_LAB", "main-54a36d7-schema", checks)
    print("PASS | synthetic fixture only | receipts 2880/2880 | energy 48/48 | AI rows 4/4")
    if replay_30:
        replay(db, store, cmd, out)
    check_counter(db, store, cmd, out)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=ROOT / "artifacts" / ("w8-lab-" + uuid4().hex[:8]))
    p.add_argument("--replay-30", action="store_true", help="Also replay a 30-day lab calendar")
    args = p.parse_args()
    name = "w8_sandbox_" + uuid4().hex[:12]
    pw = secrets.token_urlsafe(32)
    env = dict(os.environ, POSTGRES_PASSWORD=pw)
    cid = subprocess.check_output([
        "docker", "run", "--rm", "-d", "--name", name, "-p", "127.0.0.1::5432",
        "-e", "POSTGRES_PASSWORD", "-e", "POSTGRES_DB=" + name, IMAGE,
        "-c", "timescaledb.telemetry_level=off", "-c", "max_worker_processes=32"
    ], env=env, text=True).strip()
    try:
        addr = subprocess.check_output(["docker", "port", cid, "5432/tcp"], text=True).strip()
        require(addr.startswith("127.0.0.1:"), "Use local Docker only")
        cmd = ["docker", "exec", "-i", cid, "psql", "-w", "-U", "postgres", "-d", name]
        for i in range(60):
            try:
                db = psycopg.connect(host="127.0.0.1", port=int(addr.split(":")[-1]),
                                     user="postgres", password=pw, dbname=name, sslmode="disable",
                                     connect_timeout=3, autocommit=True)
                break
            except psycopg.OperationalError:
                if i == 59:
                    raise
                time.sleep(1)
        with db:
            rehearse(db, cmd, args.out, args.replay_30)
    finally:
        subprocess.run(["docker", "stop", cid], check=True)


if __name__ == "__main__":
    main()
