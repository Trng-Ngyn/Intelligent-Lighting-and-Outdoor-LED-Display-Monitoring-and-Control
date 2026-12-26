from dataclasses import replace
from fractions import Fraction
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from tools.qa.scrum33.evidence import sha256_file, write_json
from tools.qa.scrum33.harness import Commit, Offer, Record, fixture_manifest, pace, reconcile


FIXTURE_ID = "wp04-unit-v1"


class FakeClock:
    def __init__(self):
        self.ns = 10
        self.waits = []

    def now(self):
        return self.ns

    def wait(self, ns):
        self.waits.append(ns)
        self.ns += ns


class ManifestAndPacingTests(TestCase):
    def test_manifest_is_stable_and_namespaced(self):
        manifest = fixture_manifest(FIXTURE_ID, 3)
        self.assertEqual(manifest, fixture_manifest(FIXTURE_ID, 3))
        self.assertEqual(len({row.key for row in manifest}), 3)
        self.assertNotEqual(manifest[0].key, fixture_manifest("other", 1)[0].key)
        self.assertEqual(json.loads(manifest[2].payload), {"fixture_id": FIXTURE_ID, "sequence": 2})

    def test_manifest_rejects_empty_fixture_and_nonpositive_count(self):
        for fixture_id, count in [(" ", 1), (FIXTURE_ID, 0)]:
            with self.subTest(fixture_id=fixture_id, count=count), self.assertRaises(ValueError):
                fixture_manifest(fixture_id, count)

    def test_pacing_uses_absolute_rounded_deadlines(self):
        clock = FakeClock()
        manifest = fixture_manifest(FIXTURE_ID, 4)
        events = list(pace(manifest, 3, now_ns=clock.now, wait_ns=clock.wait))
        self.assertEqual([e.record for e in events], list(manifest))
        expected = [10, 333_333_344, 666_666_677, 1_000_000_010]
        self.assertEqual([e.scheduled_ns for e in events], expected)
        self.assertEqual([e.observed_ns for e in events], expected)

    def test_late_slot_reports_overrun_without_rebasing(self):
        clock = FakeClock()
        stream = pace(fixture_manifest(FIXTURE_ID, 3), Fraction(1, 2), now_ns=clock.now, wait_ns=clock.wait)
        self.assertEqual(next(stream).observed_ns, 10)
        clock.ns += 2_500_000_000
        late = next(stream)
        self.assertEqual(late.observed_ns - late.scheduled_ns, 500_000_000)
        self.assertEqual(next(stream).observed_ns, 4_000_000_010)
        self.assertEqual(clock.waits, [1_500_000_000])

    def test_pacing_rejects_invalid_rate_and_early_wait(self):
        clock = FakeClock()
        rows = fixture_manifest(FIXTURE_ID, 2)
        for rate in (0, -1, True, 0.5):
            with self.subTest(rate=rate), self.assertRaises(ValueError):
                list(pace(rows, rate, now_ns=clock.now, wait_ns=clock.wait))
        with self.assertRaisesRegex(ValueError, "before the scheduled deadline"):
            list(pace(rows, 1, now_ns=clock.now, wait_ns=lambda _: None))


class ReconciliationTests(TestCase):
    def test_rejects_malformed_reconciliation_inputs(self):
        row = Record("id", "value")
        offer, commit = Offer(row, 1, True), Commit(row, 2)
        for label, offered, observed, cutoff in [
            ("flag", replace(offer, valid="false"), commit, 3),
            ("offer key", replace(offer, record=Record("", "value")), commit, 3),
            ("commit key", offer, replace(commit, record=Record("  ", "value")), 3),
            ("offer time", replace(offer, offered_ns=True), commit, 3),
            ("commit time", offer, replace(commit, committed_ns=float("nan")), 3),
            ("window", offer, commit, float("inf")),
        ]:
            with self.subTest(label=label), self.assertRaises(ValueError):
                reconcile([offer, offered], [observed], start_ns=0, end_ns=3, cutoff_ns=cutoff)

    def test_counts_exact_sets_duplicates_and_payload_disagreement(self):
        a, b, c, extra = fixture_manifest(FIXTURE_ID, 4)
        offers = [Offer(a, 10, True), Offer(a, 11, True), Offer(b, 12, True),
                  Offer(c, 13, True), Offer(extra, 14, False), Offer(extra, 20, True)]
        commits = [Commit(a, 9), Commit(a, 20), Commit(a, 30),
                   Commit(replace(b, payload="wrong"), 29), Commit(extra, 27), Commit(c, 31)]
        result = reconcile(offers, commits, start_ns=10, end_ns=20, cutoff_ns=30)
        self.assertEqual(result.valid_unique_offered, 3)
        self.assertEqual(result.matched_ids, tuple(sorted((a.key, b.key))))
        self.assertEqual(result.missing_ids, (c.key,))
        self.assertEqual(result.extra_ids, (extra.key,))
        self.assertEqual(result.duplicate_offers, {a.key: 1})
        self.assertEqual(result.duplicate_commits, {a.key: 1})
        self.assertEqual(result.payload_mismatch_ids, (b.key,))
        self.assertEqual(result.after_cutoff_ids, (c.key,))
        self.assertEqual(result.invalid_attempts, 1)
        self.assertEqual(result.loss, Fraction(1, 3))

    def test_zero_loss_does_not_hide_payload_mismatch(self):
        message = Record("key", "expected")
        result = reconcile([Offer(message, 0, True)], [Commit(Record("key", "other"), 1)],
                           start_ns=0, end_ns=1, cutoff_ns=1)
        self.assertEqual(result.loss, 0)
        self.assertEqual(result.payload_mismatch_ids, ("key",))

    def test_rejects_undefined_denominator_and_invalid_window(self):
        message = Record("key", "demo")
        with self.assertRaisesRegex(ValueError, "denominator"):
            reconcile([Offer(message, 0, False)], [], start_ns=0, end_ns=1, cutoff_ns=1)
        with self.assertRaisesRegex(ValueError, "start < end <= cutoff"):
            reconcile([], [], start_ns=0, end_ns=3, cutoff_ns=2)

    def test_rejects_conflicting_valid_offers(self):
        offers = [Offer(Record("key", "first"), 0, True), Offer(Record("key", "second"), 1, True)]
        with self.assertRaisesRegex(ValueError, "Conflicting valid offered"):
            reconcile(offers, [], start_ns=0, end_ns=2, cutoff_ns=2)


class EvidenceTests(TestCase):
    def test_write_failure_leaves_no_artifact_and_allows_retry(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "run.json"
            with self.assertRaises(UnicodeEncodeError):
                write_json(path, {"bad": "\ud800"})
            self.assertEqual(list(path.parent.iterdir()), [])
            write_json(path, {"complete": True})
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {"complete": True})

    def test_writes_json_and_preserves_existing_artifact(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "run.json"
            write_json(path, {"fixture_id": FIXTURE_ID, "status": "PASS"})
            initial = sha256_file(path)
            self.assertEqual(len(initial), 64)
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["fixture_id"], FIXTURE_ID)
            with self.assertRaises(FileExistsError):
                write_json(path, {"status": "FAIL"})
            self.assertEqual(sha256_file(path), initial)
