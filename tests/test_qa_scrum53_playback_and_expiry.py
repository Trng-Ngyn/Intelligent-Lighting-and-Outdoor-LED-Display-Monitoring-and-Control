"""SCRUM-53 matrix • DSP 07/08, CTL 03 and PUB 02 at exact UTC boundaries."""

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1] / "src"), *sys.path]):
    from staging_api.domain import resolve_playback_precedence


T = datetime(2026, 12, 20, 10, tzinfo=timezone.utc)
TICK = timedelta(microseconds=1)


class PlaybackBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.emergency = dict(broadcast_id="E", status="active", expires_at=T)
        self.playlist = dict(content_id="P", requested_start_at=T - timedelta(minutes=1),
                             expires_at=T + timedelta(hours=1))

    def check_at(self, now, mode):
        with self.subTest(now=now, expected=mode):
            state = resolve_playback_precedence(
                active_emergency=self.emergency, normal_playlist=self.playlist, now=now
            )
            self.assertEqual(state["mode"], mode)
            override = mode == "emergency_override"
            self.assertIs(state["overrideActive"], override)
            self.assertEqual(state["activeEmergency"], self.emergency if override else None)
            expected = self.playlist if mode in ("active_playlist", "scheduled_playlist") else None
            self.assertEqual(state["activePlaylist"], expected)
            if not override:
                self.assertEqual(state["remainingTtlSeconds"], 0)

    def test_em01_override_expires_at_deadline(self):
        self.check_at(T - TICK, "emergency_override")
        self.check_at(T, "active_playlist")
        self.check_at(T + TICK, "active_playlist")

    def test_em02_simultaneous_expiry_selects_fallback(self):
        self.playlist["expires_at"] = T
        self.check_at(T - TICK, "emergency_override")
        self.check_at(T, "fallback")
        self.check_at(T + TICK, "fallback")

    def test_em03_future_playlist_stays_scheduled_after_override(self):
        start = T + timedelta(seconds=10)
        self.playlist["requested_start_at"] = start
        self.check_at(T, "scheduled_playlist")
        self.check_at(start - TICK, "scheduled_playlist")
        self.check_at(start, "active_playlist")

    def test_wf04_playlist_interval_includes_start_excludes_end(self):
        self.emergency = None
        end = T + timedelta(seconds=60)
        self.playlist.update(requested_start_at=T, expires_at=end)
        self.check_at(T - TICK, "scheduled_playlist")
        self.check_at(T, "active_playlist")
        self.check_at(end - TICK, "active_playlist")
        self.check_at(end, "fallback")
