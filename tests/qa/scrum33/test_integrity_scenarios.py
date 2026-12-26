"""Independent coverage deltas for the offline integrity harness."""

from dataclasses import asdict
from fractions import Fraction
from unittest import TestCase

from tools.qa.scrum33.harness import Commit, Offer, Record, fixture_manifest, reconcile


class IntegrityScenarios(TestCase):
    observations = []

    def check_scenario(self, fixture_id, offers, commits, expected, **window):
        result = reconcile(offers, commits, **window)
        actual = asdict(result)
        actual["loss"] = str(result.loss)
        actual["below_test_boundary"] = result.loss < Fraction(1, 1000)
        self.observations.append({
            "fixture_id": fixture_id,
            "method_id": self.id(),
            "window": window,
            "offers": [asdict(item) for item in offers],
            "commits": [asdict(item) for item in commits],
            "expected": expected,
            "observed": actual,
        })
        for field, value in expected.items():
            self.assertEqual(actual[field], value, field)

    def test_loss_threshold_comparison_is_exact(self):
        fixture_id = "wp06-loss-arithmetic-v1"
        rows = fixture_manifest(fixture_id, 2000)
        offers = [Offer(row, 1, True) for row in rows]
        for absent, loss, below in [(1, "1/2000", True), (2, "1/1000", False), (3, "3/2000", False)]:
            with self.subTest(absent=absent):
                self.check_scenario(
                    f"{fixture_id}-missing-{absent}", offers,
                    [Commit(row, 3) for row in rows[:-absent]],
                    {"valid_unique_offered": 2000, "loss": loss,
                     "below_test_boundary": below,
                     "missing_ids": tuple(sorted(row.key for row in rows[-absent:]))},
                    start_ns=0, end_ns=2, cutoff_ns=3,
                )

    def test_pre_offer_commit_cannot_prove_delivery(self):
        row = Record("reused", "same")
        result = reconcile([Offer(row, 1, False), Offer(row, 5, True)], [Commit(row, 4)],
                           start_ns=0, end_ns=10, cutoff_ns=12)
        self.assertEqual(result.missing_ids, (row.key,))
        self.assertEqual(result.matched_ids, ())
        self.assertEqual(result.pre_offer_ids, (row.key,))
        self.assertEqual(result.loss, 1)

    def test_first_valid_offer_is_inclusive_and_independent_of_input_order(self):
        row = Record("retry", "current")
        result = reconcile([Offer(row, 8, True), Offer(row, 5, True)],
                           [Commit(row, 5), Commit(Record(row.key, "old"), 4)],
                           start_ns=0, end_ns=10, cutoff_ns=12)
        self.assertEqual(result.matched_ids, (row.key,))
        self.assertEqual(result.duplicate_commits, {})
        self.assertEqual(result.payload_mismatch_ids, ())
        self.assertEqual(result.pre_offer_ids, (row.key,))

    def test_previous_window_commit_does_not_match_reused_id(self):
        row = Record("stable-key", "same-payload")
        self.check_scenario(
            "wp06-previous-window-v1", [Offer(row, 20, True)],
            [Commit(row, 9), Commit(row, 31)],
            {"matched_ids": (), "missing_ids": (row.key,), "after_cutoff_ids": (row.key,),
             "duplicate_commits": {}, "loss": "1"},
            start_ns=10, end_ns=25, cutoff_ns=30,
        )

    def test_late_duplicate_cannot_change_cutoff_duplicates_or_payload_verdict(self):
        stable = Record("expected", "correct")
        extra = Record("extra", "extra-payload")
        self.check_scenario(
            "wp06-late-isolation-v1", [Offer(stable, 11, True)],
            [Commit(stable, 15), Commit(Record(stable.key, "changed"), 21),
             Commit(extra, 17), Commit(extra, 18)],
            {"matched_ids": (stable.key,), "missing_ids": (), "extra_ids": (extra.key,),
             "after_cutoff_ids": (stable.key,), "payload_mismatch_ids": (),
             "duplicate_commits": {extra.key: 1}, "loss": "0"},
            start_ns=10, end_ns=14, cutoff_ns=20,
        )

    def test_invalid_same_key_offer_does_not_define_payload_or_duplicate_count(self):
        accepted = Record("key-a", "matching-content")
        absent = Record("key-b", "matching-content")
        self.check_scenario(
            "wp06-identity-validity-v1",
            [Offer(Record(accepted.key, "invalid-content"), 1, False),
             Offer(accepted, 2, True), Offer(absent, 2, True)],
            [Commit(accepted, 3)],
            {"matched_ids": (accepted.key,), "missing_ids": (absent.key,),
             "valid_unique_offered": 2, "invalid_attempts": 1, "duplicate_offers": {},
             "payload_mismatch_ids": (), "loss": "1/2"},
            start_ns=0, end_ns=3, cutoff_ns=4,
        )

    def test_wrong_in_window_duplicate_remains_a_payload_finding(self):
        row = Record("same-id", "expected")
        self.check_scenario(
            "wp06-duplicate-content-v1", [Offer(row, 1, True)],
            [Commit(row, 2), Commit(Record(row.key, "different"), 3), Commit(row, 4)],
            {"loss": "0", "matched_ids": (row.key,), "missing_ids": (),
             "duplicate_commits": {row.key: 2}, "payload_mismatch_ids": (row.key,)},
            start_ns=0, end_ns=2, cutoff_ns=4,
        )
