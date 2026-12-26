"""Offline synthetic evidence primitives, independent of product transports."""

from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from fractions import Fraction
import json
from math import ceil
from uuid import NAMESPACE_URL, uuid5


@dataclass(frozen=True)
class Record:
    key: str
    payload: str


def fixture_manifest(fixture_id: str, count: int) -> tuple[Record, ...]:
    """Return stable IDs and payloads for a QA fixture, without a product schema."""
    if not fixture_id.strip() or count < 1:
        raise ValueError("A fixture ID and a positive record count are required")
    return tuple(
        Record(
            str(uuid5(NAMESPACE_URL, f"pccom:scrum33:{fixture_id}/{seq}")),
            json.dumps({"fixture_id": fixture_id, "sequence": seq}, sort_keys=True),
        )
        for seq in range(count)
    )


@dataclass(frozen=True)
class PacedRecord:
    record: Record
    scheduled_ns: int
    observed_ns: int


def pace(
    records: Iterable[Record],
    rate_per_second: int | Fraction,
    *,
    now_ns: Callable[[], int],
    wait_ns: Callable[[int], None],
) -> Iterator[PacedRecord]:
    """Yield records on absolute deadlines and report overruns without rebasing."""
    if (
        isinstance(rate_per_second, bool)
        or not isinstance(rate_per_second, (int, Fraction))
        or rate_per_second <= 0
    ):
        raise ValueError("Rate must be a positive integer or Fraction")
    interval = Fraction(1_000_000_000) / rate_per_second
    start = previous = now_ns()
    for index, record in enumerate(records):
        scheduled = start + ceil(index * interval)
        observed = now_ns()
        if observed < previous:
            raise ValueError("Clock moved backwards")
        if observed < scheduled:
            wait_ns(scheduled - observed)
            observed = now_ns()
            if observed < scheduled:
                raise ValueError("Injected wait returned before the scheduled deadline")
        yield PacedRecord(record, scheduled, observed)
        previous = observed


@dataclass(frozen=True)
class Offer:
    record: Record
    offered_ns: int
    valid: bool


@dataclass(frozen=True)
class Commit:
    record: Record
    committed_ns: int


@dataclass(frozen=True)
class Reconciliation:
    start_ns: int
    end_ns: int
    cutoff_ns: int
    valid_unique_offered: int
    matched_ids: tuple[str, ...]
    missing_ids: tuple[str, ...]
    extra_ids: tuple[str, ...]
    duplicate_offers: dict[str, int]
    duplicate_commits: dict[str, int]
    payload_mismatch_ids: tuple[str, ...]
    after_cutoff_ids: tuple[str, ...]
    invalid_attempts: int
    pre_offer_ids: tuple[str, ...] = ()

    @property
    def loss(self) -> Fraction:
        """Absent expected IDs as a fraction, separate from payload corruption."""
        return Fraction(len(self.missing_ids), self.valid_unique_offered)


def _validate_observation(record: Record, timestamp_ns: int) -> None:
    if not isinstance(record.key, str) or not record.key.strip():
        raise ValueError("Require a nonblank string key")
    if type(timestamp_ns) is not int:
        raise ValueError("Require integer nanoseconds")


def reconcile(
    offers: Iterable[Offer], commits: Iterable[Commit], *, start_ns: int, end_ns: int, cutoff_ns: int
) -> Reconciliation:
    """Compare offers in [start, end) to commits in [start, cutoff].

    Caller supplies valid labels, comparison keys, and comparable payloads.
    For each expected key, commits before the earliest valid in-window offer
    are reported separately and excluded from delivery and duplicate counts.
    Duplicate maps count repeats beyond the first occurrence. Mismatched payloads
    on present IDs are integrity findings, tracked separately from ID loss.
    """
    if any(type(t) is not int for t in (start_ns, end_ns, cutoff_ns)):
        raise ValueError("Require integer window boundaries in nanoseconds")
    if not start_ns < end_ns <= cutoff_ns:
        raise ValueError("Require start < end <= cutoff")
    expected = {}
    first_offer = {}
    offers_by_id = Counter()
    invalid = 0
    for offer in offers:
        _validate_observation(offer.record, offer.offered_ns)
        if type(offer.valid) is not bool:
            raise ValueError("Require a boolean offer validity flag")
        if not start_ns <= offer.offered_ns < end_ns:
            continue
        if not offer.valid:
            invalid += 1
            continue
        key, payload = offer.record.key, offer.record.payload
        if expected.setdefault(key, payload) != payload:
            raise ValueError(f"Conflicting valid offered payloads for key {key}")
        offers_by_id[key] += 1
        first_offer[key] = min(first_offer.get(key, offer.offered_ns), offer.offered_ns)
    if not expected:
        raise ValueError("Loss denominator is undefined: no valid unique offers in window")

    commits_by_id = Counter()
    mismatch, late = set(), set()
    pre_offer = set()
    for commit in commits:
        _validate_observation(commit.record, commit.committed_ns)
        key = commit.record.key
        if commit.committed_ns < start_ns:
            continue
        if commit.committed_ns > cutoff_ns:
            late.add(key)
            continue
        if key in first_offer and commit.committed_ns < first_offer[key]:
            pre_offer.add(key)
            continue
        commits_by_id[key] += 1
        if key in expected and commit.record.payload != expected[key]:
            mismatch.add(key)

    present = expected.keys() & commits_by_id.keys()
    return Reconciliation(
        start_ns, end_ns, cutoff_ns, len(expected),
        tuple(sorted(present)), tuple(sorted(expected.keys() - present)),
        tuple(sorted(commits_by_id.keys() - expected.keys())),
        {key: count - 1 for key, count in sorted(offers_by_id.items()) if count > 1},
        {key: count - 1 for key, count in sorted(commits_by_id.items()) if count > 1},
        tuple(sorted(mismatch)), tuple(sorted(late)), invalid,
        tuple(sorted(pre_offer)),
    )
