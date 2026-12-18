"""SCRUM-59 | Read-only TimescaleDB preflight and 30 daily evidence windows."""
import argparse
import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
SQL = HERE / "snapshot.sql"
UTC = timezone.utc
DAY = timedelta(days=1)
HOUR = timedelta(hours=1)
KINDS = ("lighting", "led")
SECTIONS = ("database", "policies", "quality", "energy", "freshness", "alerts")


def stamp(t):
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def hour(text):
    dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if dt.utcoffset() != timedelta(0) or dt.minute or dt.second or dt.microsecond:
        raise ValueError("Use an exact UTC hour such as 2026-12-15T00:00:00Z.")
    return dt


def query(cmd, lo, hi, clock=None):
    # 'clock' is only supplied by the disposable rehearsal.
    if not lo < hi <= lo + DAY:
        raise ValueError("Window must contain 1 to 24 closed UTC hours")
    args = [*cmd, "-X", "-qAt", "-v", "ON_ERROR_STOP=1", "-v", "lo=" + stamp(lo),
            "-v", "hi=" + stamp(hi), "-v", "clock=" + (stamp(clock) if clock else "")]
    res = subprocess.run(args, input=SQL.read_bytes(), stdout=subprocess.PIPE,
                         check=True, timeout=420)
    data = {k: [] for k in SECTIONS}
    for line in res.stdout.decode("utf-8").splitlines():
        if line.strip():
            obj = json.loads(line, parse_float=Decimal)
            data[obj["section"]].append(obj["data"])
    if len(data["database"]) != 1 or data["database"][0]["read_only"] != "on":
        raise RuntimeError("Missing read-only snapshot")
    if datetime.fromisoformat(data["database"][0]["as_of"]) < hi:
        raise ValueError("Window ends after the database clock")
    return data


def assess(data):
    db = data["database"][0]
    q, energy, fresh = (data[x] for x in ("quality", "energy", "freshness"))
    problems, items = [], {}
    for kind in KINDS:
        rows = [r for r in q if r["kind"] == kind]
        hr = [r for r in energy if r["kind"] == kind]
        raw = [r["raw_wh"] for r in hr if r["raw_wh"] is not None]
        totals = {name: sum((r[name] or 0) for r in rows) for name in
                  ("expected", "covered", "stored", "unique_ids", "receipts", "duplicate_rows",
                   "bad_receipts", "receipts_without_data", "outside_active", "uncertain_clock",
                   "future_gt60", "delay_gt180", "out_of_order", "flagged_rows",
                   "counter_gaps", "gaps_gt180")}
        totals.update(assets=len(rows), hours_with_energy=len(raw),
                      excluded=sum(r["excluded"] or 0 for r in hr),
                      crosses_hour=sum(r["crosses_hour"] or 0 for r in hr),
                      matched=sum(r["result"] == "MATCH" for r in hr),
                      kwh=str(sum(raw) / Decimal(1000)) if raw else None)
        n = totals["expected"]
        totals["coverage_pct"] = round(100 * totals["covered"] / n, 3) if n else None
        items[kind] = totals
        if not rows or not totals["stored"] or not raw:
            problems.append(kind + "/EMPTY_OR_NO_ENERGY")
        if len(hr) != totals["matched"]:
            problems.append(kind + "/CHECK_HOURLY")
        if not n or n != totals["covered"]:
            problems.append(kind + "/MISSING_OR_UNKNOWN_SLOTS")
        if any(not r["bound"] or r["energy_mode"] == "none" for r in rows):
            problems.append(kind + "/CHECK_BINDING_OR_METER")
        if any(r["is_demo"] is not False for r in rows):
            problems.append(kind + "/DEMO_OR_UNCLASSIFIED")
        flags = ("bad_receipts", "duplicate_rows", "receipts_without_data", "outside_active",
                 "future_gt60", "uncertain_clock", "flagged_rows", "counter_gaps", "excluded",
                 "crosses_hour", "out_of_order", "delay_gt180", "gaps_gt180")
        if any(totals[k] for k in flags):
            problems.append(kind + "/REVIEW_QUALITY")
        if any(r["cross_boundary_stale"] for r in rows):
            problems.append(kind + "/STALE_ACROSS_BOUNDARY")
        if any(r["partial_s"] for r in rows):
            problems.append(kind + "/REVIEW_PARTIAL_HEARTBEAT")
    if {r["kind"] for r in fresh} != set(KINDS) or any(r["status"] != "FRESH" for r in fresh):
        problems.append("CHECK_FRESHNESS")
    if db["uncommissioned"] or db["in_recovery"] or not db["ai_unique"]:
        problems.append("CHECK_SCHEMA_OR_COMMISSIONING")
    if db["dlq_all_sites"]:
        problems.append("REVIEW_GLOBAL_DLQ")
    if any(r["is_demo"] is not False for r in fresh):
        problems.append("DEMO_OR_UNKNOWN_CURRENT")
    if not data["alerts"]:
        problems.append("NO_ALERTS_IN_WINDOW")
    if any(r["unresolved_in_window"] or r["duplicate_pairs"] for r in data["alerts"]):
        problems.append("REVIEW_ALERTS")
    if any(r["kind"] not in KINDS for r in q):
        problems.append("REVIEW_ORPHAN_RECEIPTS")
    p = data["policies"]
    good = {r["target"] for r in p if r["job"] == "policy_refresh_continuous_aggregate"
            and r["scheduled"] and r["last_run_status"] == "Success"}
    ht = {r["target"] for r in p if r["target"].startswith("telemetry_")}
    if len(good) != 6 or len(ht) != 2:
        problems.append("CHECK_HYPERTABLES_OR_REFRESH_JOBS")
    retention = [r for r in p if r["job"] == "policy_retention" and r["scheduled"]]
    if len({r["target"] for r in retention}) != 8:
        problems.append("VERIFY_RETENTION_OR_EXTERNAL_ARCHIVE")
    elif retention:
        problems.append("VERIFY_RETENTION_PERIODS")
    return {"by_kind": items, "alert_count": sum(r["n"] for r in data["alerts"]),
            "alert_linked": sum(r["linked"] for r in data["alerts"]),
            "stale_gt180": sum(r["stale_180"] for r in fresh),
            "refresh_jobs_success": len(good), "review": problems}


def write_json(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, default=str) + "\n",
                    encoding="utf-8")


KEY = ("tenant_id", "site_id", "asset_id", "kind")


def baseline(data, lo, hi, scope):
    # Produce an explicit row for an active hour with no energy. Never interpolate.
    def key(row):
        return tuple(row[k] for k in KEY)

    index = {(key(r), datetime.fromisoformat(r["hour_utc"])): r for r in data["energy"]}
    for asset in data["quality"]:
        if not asset["active_start"] or asset["kind"] not in KINDS:
            continue
        start, end = (datetime.fromisoformat(asset[k]) for k in ("active_start", "active_end"))
        t = lo
        while t < hi:
            nxt = t + HOUR
            if start < nxt and end > t:
                row = index.get((key(asset), t), {})
                flags = []
                if start > t or end < nxt:
                    flags.append("PARTIAL_ACTIVE")
                if row.get("result") != "MATCH":
                    flags.append(row.get("result", "MISSING"))
                if (row.get("interval_s") != 3600 or row.get("overlap_count")
                        or row.get("crosses_hour")):
                    flags.append("CHECK_INTERVALS")
                if row.get("excluded"):
                    flags.append("EXCLUDED_INPUT")
                if row.get("estimated_wh") is not None:
                    flags.append("HAS_ESTIMATES")
                if any(asset[k] for k in ("duplicate_rows", "bad_receipts",
                                          "receipts_without_data")):
                    flags.append("CHECK_IDS")
                if not asset["bound"] or asset["energy_mode"] == "none":
                    flags.append("CHECK_METER")
                label = "DEMO" if asset["is_demo"] or scope == "SYNTHETIC_LAB" else "UNVERIFIED"
                yield {**dict(zip(KEY, key(asset))), "hour_utc": stamp(t),
                       "energy_mode": asset["energy_mode"], "source": label,
                       "calibration": "NOT_VERIFIED", "interval_s": row.get("interval_s"),
                       "measured_wh": row.get("measured_wh"),
                       "estimated_wh": row.get("estimated_wh"),
                       "energy_kwh": row.get("kwh"), "flags": "|".join(flags) or "TECHNICAL_MATCH"}
            t = nxt


def export(dest, data, lo, hi, scope, release, evidence=None):
    info = dict(scope=scope, release=release, from_exclusive=stamp(lo), to_inclusive=stamp(hi),
                sql_sha256=hashlib.sha256(SQL.read_bytes()).hexdigest(),
                database=data["database"][0], **assess(data))
    if evidence:
        info["fixture_checks"] = evidence
    dest.parent.mkdir(mode=0o700, exist_ok=True, parents=True)
    if dest.exists():
        raise FileExistsError("Refusing to overwrite " + str(dest))
    stage = Path(tempfile.mkdtemp(prefix=".w8-", dir=dest.parent))
    try:
        tables = {k: data[k] for k in SECTIONS[1:]}
        base = list(baseline(data, lo, hi, scope))
        for kind in KINDS:
            rows = [r for r in base if r["kind"] == kind]
            tables["baseline_" + kind] = rows
            if any(r["flags"] != "TECHNICAL_MATCH" for r in rows):
                info["review"].append(kind + "/CHECK_BASELINE_FLAGS")
        for key, rows in tables.items():
            with (stage / (key + ".csv")).open("w", newline="", encoding="utf-8") as out:
                if rows:
                    writer = csv.DictWriter(out, fieldnames=list(rows[0]), lineterminator="\n")
                    writer.writeheader()
                    writer.writerows(rows)
                else:
                    out.write("no_rows_in_window\n")
        write_json(stage / "summary.json", info)
        lines = ["# SCRUM-59 · AT 07 và DAT 02/03", "",
                 f"Phạm vi **{scope}** · Bản {release} · UTC ({stamp(lo)}, {stamp(hi)}]", "",
                 "| Nguồn | Bản tin | Receipt | Kỳ có tin / dự kiến | kWh | Giờ khớp |",
                 "|---|---:|---:|---:|---:|---:|"]
        for k, t in info["by_kind"].items():
            val = t["kwh"] if t["kwh"] is not None else "N/A"
            lines.append(f"| {k} | {t['stored']} | {t['receipts']} | {t['covered']} / "
                         f"{t['expected']} | {val} | {t['matched']} |")
        lines.extend(["", f"Cảnh báo truy được về nguồn trong kỳ {info['alert_linked']}/"
                      f"{info['alert_count']}. Thiết bị im lặng trên 180 giây tại thời điểm đọc "
                      f"{info['database']['as_of']} có {info['stale_gt180']}.",
                      f"Job tổng hợp chạy thành công gần nhất {info['refresh_jobs_success']}/6.",
                      "", "## Cần xem xét", ""])
        lines.extend("- " + x for x in info["review"] or ["Không có cờ tự động."])
        lines += ["", "Số liệu phục vụ đối soát kỹ thuật. Cần xác nhận nguồn đo, hiệu chuẩn, "
                  "mẫu số, điều kiện so sánh và phê duyệt trước khi kết luận AT 07.",
                  "Không coi lịch sử không có cảnh báo là mất cảnh báo.", ""]
        (stage / "report.md").write_text("\n".join(lines), encoding="utf-8")
        stage.rename(dest)
    finally:
        if stage.exists():
            shutil.rmtree(stage)
    print(f"{scope} {dest} | alerts {info['alert_linked']}/{info['alert_count']} | "
          f"review: {', '.join(info['review']) or 'none'}")
    return info


def windows(start, now):
    # A grace period lets the 15-minute refresh jobs complete. Keep the original
    # and the D+1 reconciliation as distinct snapshots. Never create a future day.
    for day in range(1, 31):
        hi = start + day * DAY
        if now < hi + timedelta(minutes=30):
            break
        for version, delay in (("first", timedelta(0)), ("recheck", DAY)):
            if now >= hi + timedelta(minutes=30) + delay:
                yield f"day-{day:02d}-{version}", hi - DAY, hi


def rollup(root):
    # One row per day and kind. Never add first and recheck together.
    rows, done = [], 0
    for day in range(1, 31):
        for version in ("recheck", "first"):
            source = root / f"day-{day:02d}-{version}" / "summary.json"
            if not source.exists():
                continue
            item = json.loads(source.read_text(encoding="utf-8"))
            done += int(version == "recheck")
            for k in KINDS:
                rows.append({"day": day, "version": version, "kind": k,
                             "end": item["to_inclusive"], "as_of": item["database"]["as_of"],
                             **item["by_kind"][k], "review": "|".join(item["review"])})
            break
    if rows:
        with tempfile.NamedTemporaryFile(dir=root, newline="", encoding="utf-8",
                                         mode="w", delete=False) as tmp:
            writer = csv.DictWriter(tmp, fieldnames=list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        os.replace(tmp.name, root / "progress.csv")
    return done


def observe(args, cmd, now):
    plan = {"start": stamp(args.start), "end": stamp(args.start + 30 * DAY),
            "release": args.release, "approval": args.approval, "container": args.container,
            "database": args.database, "sql_sha256": hashlib.sha256(SQL.read_bytes()).hexdigest(),
            "tool_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    args.out.mkdir(mode=0o700, parents=True, exist_ok=True)
    marker = args.out / "plan.json"
    if marker.exists():
        if json.loads(marker.read_text(encoding="utf-8")) != plan:
            raise ValueError("Plan, target or SQL changed. Preserve evidence and review with TL.")
    else:
        if any(args.out.iterdir()):
            raise ValueError("Choose a new output directory for this observation.")
        if now >= args.start + DAY * 30:
            raise ValueError("Cannot activate an elapsed observation.")
        with marker.open("x", encoding="utf-8") as f:
            json.dump(plan, f, indent=2)
    if now < args.start:
        print("Scheduled T0 has not arrived yet.")
        return
    if not (args.out / "opening").is_dir():
        # Record an initial snapshot, explicitly outside the observation totals.
        data = query(cmd, args.start - DAY, args.start)
        export(args.out / "opening", data, args.start - DAY, args.start,
               "PRE_T0_CHECK", args.release)
    for label, lo, hi in windows(args.start, now):
        if (args.out / label).exists() and not (args.out / label / "summary.json").is_file():
            raise ValueError("Incomplete evidence folder: " + label)
        if not (args.out / label).exists():
            data = query(cmd, lo, hi)
            export(args.out / label, data, lo, hi, "OBSERVATION_WINDOW", args.release)
    done = rollup(args.out)
    print(f"Daily D+1 exports: {done}/30. Review data quality and capture gaps separately.")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["check", "observe"])
    target = p.add_mutually_exclusive_group(required=True)
    target.add_argument("--container", help="Existing DB container name")
    target.add_argument("--psql", action="store_true", help="Local psql using libpq settings")
    p.add_argument("--database", default="pccom_staging")
    p.add_argument("--user", default="postgres")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--end", type=hour, help="Last full UTC hour, only for check")
    p.add_argument("--start", type=hour, help="Approved T0, only for observe")
    p.add_argument("--release", default="unconfirmed")
    p.add_argument("--approval", help="Reference to the actual decision, no secrets")
    args = p.parse_args()
    for s in (args.user, args.container, args.database, args.release, args.approval):
        if s and not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,126}", s):
            p.error("Use a simple name / decision ID.")
    cmd = (["docker", "exec", "-i", args.container] if args.container else [])
    cmd += ["psql", "-w", "-U", args.user, "-d", args.database]
    if args.container == "" or not args.user or not args.database or not args.release:
        p.error("Empty target or release")
    now = datetime.now(UTC)
    if args.action == "check":
        if args.start or args.approval:
            p.error("check accepts --end only, no T0 or approval")
        end = args.end or (now - HOUR).replace(minute=0, second=0, microsecond=0)
        data = query(cmd, end - DAY, end)
        export(args.out, data, end - DAY, end, "PREFLIGHT", args.release)
    else:
        if not args.start or not args.approval or args.release == "unconfirmed" or args.end:
            p.error("observe requires --start, --release and --approval, without --end")
        observe(args, cmd, now)


if __name__ == "__main__":
    if os.name == "posix":
        os.umask(0o077)
    try:
        main()
    except (OSError, subprocess.SubprocessError, ValueError, RuntimeError) as exc:
        sys.exit(f"Audit stopped: {exc}")
