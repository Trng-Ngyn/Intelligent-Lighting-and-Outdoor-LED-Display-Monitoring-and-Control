"""SCRUM-53 • DSP 08 and OpenAPI EmergencyBroadcastPayload."""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import UUID

from pydantic import ValidationError

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1] / "src"), *sys.path]):
    from staging_api.domain import EmergencyBroadcastPayload


class EmergencyPayloadTests(unittest.TestCase):
    def setUp(self):
        self.data = dict(title="Demo", message="Test", authorityName="QA",
                         reason="Drill", targetIds=[UUID(int=1)], ttlSeconds=60)

    def test_em06_ttl_includes_both_contract_limits(self):
        for seconds in (5, 86400):
            with self.subTest(seconds=seconds):
                payload = EmergencyBroadcastPayload(**(self.data | {"ttlSeconds": seconds}))
                self.assertEqual(payload.ttlSeconds, seconds)

    def test_em07_whitespace_only_authority_or_reason_is_rejected(self):
        for field in ("authorityName", "reason"):
            with self.subTest(field=field):
                with self.assertRaises(ValidationError) as caught:
                    EmergencyBroadcastPayload(**(self.data | {field: "      "}))
                self.assertEqual([e["loc"] for e in caught.exception.errors()], [(field,)])
