"""Offline SCRUM-59 regression checks. No service or credentials required."""
import csv
import json
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

from tools.data.w8 import observe as audit


class ObservationTest(unittest.TestCase):
    def setUp(self):
        self.t = audit.hour("2026-12-15T00:00:00Z")
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.asset = dict(tenant_id="t", site_id="s", asset_id="a", kind="lighting",
                          active_start=audit.stamp(self.t), energy_mode="interval",
                          active_end=audit.stamp(self.t + audit.HOUR), bound=True, is_demo=True,
                          duplicate_rows=0, bad_receipts=0, receipts_without_data=0)

    def test_window_count_and_late_reconciliation(self):
        self.assertEqual(list(audit.windows(self.t, self.t + audit.DAY)), [])
        now = self.t + audit.DAY + timedelta(minutes=30)
        self.assertEqual([x[0] for x in audit.windows(self.t, now)], ["day-01-first"])
        windows = list(audit.windows(self.t, self.t + audit.DAY * 40))
        self.assertEqual(len(windows), 60)
        self.assertEqual(windows[-1][0], "day-30-recheck")
        self.assertEqual(windows[-1][2], self.t + audit.DAY * 30)

    def test_naive_and_partial_hours_rejected(self):
        for v in ["2026-12-15T01:00", "2026-12-15T00:01Z", "2026-12-15T00:00+07:00"]:
            with self.assertRaises(ValueError):
                audit.hour(v)

    def test_missing_hour_and_real_zero_are_distinct(self):
        data = {"quality": [self.asset], "energy": []}
        row = next(audit.baseline(data, self.t, self.t + audit.HOUR, "PREFLIGHT"))
        self.assertIsNone(row["energy_kwh"])
        self.assertIn("MISSING", row["flags"])
        data["energy"] = [dict(self.asset, hour_utc=audit.stamp(self.t), interval_s=3600,
                               result="MATCH", kwh=0)]
        row = next(audit.baseline(data, self.t, self.t + audit.HOUR, "PREFLIGHT"))
        self.assertEqual(row["energy_kwh"], 0)
        self.assertEqual(row["source"], "DEMO")
        self.assertEqual(row["flags"], "TECHNICAL_MATCH")

    def test_estimates_overlap_and_bad_receipt_flagged(self):
        self.asset.update(is_demo=False, bad_receipts=1)
        data = {"quality": [self.asset],
                "energy": [dict(self.asset, hour_utc=audit.stamp(self.t), interval_s=3600,
                                result="MATCH", kwh=1, overlap_count=1, estimated_wh=1000)]}
        row = next(audit.baseline(data, self.t, self.t + audit.HOUR, "PREFLIGHT"))
        self.assertEqual(row["source"], "UNVERIFIED")
        for label in ("HAS_ESTIMATES", "CHECK_INTERVALS", "CHECK_IDS"):
            self.assertIn(label, row["flags"])

    def test_resume_cannot_change_candidate(self):
        args = SimpleNamespace(start=self.t, out=self.root, release="test1", approval="lab",
                               database="testdb", container="test")
        audit.observe(args, [], self.t - audit.HOUR)
        self.assertEqual([f.name for f in self.root.iterdir()], ["plan.json"])
        args.release = "test2"
        with self.assertRaises(ValueError):
            audit.observe(args, [], self.t)

    def test_rollup_does_not_double_count(self):
        for v, n in [("first", 1), ("recheck", 2)]:
            path = self.root / f"day-01-{v}"
            path.mkdir()
            obj = dict(to_inclusive="utc", database={"as_of": "utc"}, review=[],
                       by_kind={k: {"stored": n} for k in audit.KINDS})
            (path / "summary.json").write_text(json.dumps(obj), encoding="utf-8")
        self.assertEqual(audit.rollup(self.root), 1)
        with (self.root / "progress.csv").open(encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual([r["stored"] for r in rows], ["2", "2"])
        self.assertEqual({r["kind"] for r in rows}, {"lighting", "led"})
