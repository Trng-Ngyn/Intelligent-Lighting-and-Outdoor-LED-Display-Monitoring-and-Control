"""Firmware telemetry: commanded DIM values must not become 'measured'.

The W6 firmware reports the last *commanded* actuator state in
``metrics.dimming_pct`` / ``metrics.is_on`` and also keeps the legacy top-level
``brightness_pct`` / ``relay_state``. The ingestion adapter must prefer the
explicit metric entry (quality=estimated) instead of rewriting it from the
top-level shortcut, or the dispatcher would mark a DIM command ``verified``
without any physical light measurement.

Run: python -m unittest tests.test_dim_telemetry_quality -v
"""

from __future__ import annotations

from datetime import datetime, timezone
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from ingestion.adapters import TopicAdapter  # noqa: E402

TOPIC = "telemetry/v1/SITE_01/light/LGT_NODE_001"
ROUTE = {
    "tenant_id": "11111111-1111-4111-8111-111111111111",
    "site_id": "22222222-2222-4222-8222-222222222222",
    "asset_id": "44444444-4444-4444-8444-444444444444",
    "device_id": "66666666-6666-4666-8666-666666666666",
    "tenant_code": "t1",
    "cloud_site": "s01",
    "gateway_code": "gw-001",
    "field_site": "SITE_01",
    "device_type": "light",
    "device_code": "LGT_NODE_001",
    "kind": "lighting",
    "firmware": "1.0.0",
}

BASE_METRICS = {
    "power_w": 48.1,
    "energy_wh": 125.47,
    "voltage_v": 220.1,
    "current_a": 0.218,
    "power_factor": 0.95,
    "temperature_c": 47.0,
    "ambient_lux": 123.4,
}


def firmware_payload() -> dict:
    return {
        "schema_version": "1.0.0",
        "message_id": "11111111-1111-4111-8111-111111111111",
        "asset_id": "LGT_NODE_001",
        "sequence": 7,
        "source_time": 1794660440,
        "quality": "GOOD",
        "metrics": {
            **BASE_METRICS,
            "dimming_pct": {
                "value": 65,
                "unit": "%",
                "quality": "estimated",
                "evidence": "commanded",
            },
            "is_on": {
                "value": True,
                "unit": "1",
                "quality": "estimated",
                "evidence": "commanded",
            },
        },
        "sensors": {
            "occupancy": True,
            "positions_mask": 1,
            "position": 1,
            "lux": 123.4,
            "lux_valid": True,
            "bh1750_ok": True,
        },
        # Legacy top-level fields stay for older consumers.
        "brightness_pct": 65,
        "relay_state": True,
        "state_source": "commanded",
    }


class DimTelemetryQualityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.adapter = TopicAdapter(routes=[ROUTE], enforce=True)
        self.received = datetime.now(timezone.utc)

    def test_commanded_metric_stays_estimated(self) -> None:
        normalized, _ = self.adapter.normalize(
            TOPIC, firmware_payload(), self.received
        )
        dimming = normalized["metrics"]["dimming_pct"]
        self.assertEqual(dimming["value"], 65)
        self.assertEqual(dimming["quality"], "estimated")
        self.assertEqual(normalized["metrics"]["is_on"]["quality"], "estimated")

    def test_legacy_top_level_brightness_is_still_accepted(self) -> None:
        raw = {
            "schema_version": "1.0.0",
            "message_id": "22222222-2222-4222-8222-222222222222",
            "asset_id": "LGT_NODE_001",
            "sequence": 8,
            "source_time": 1794660450,
            "quality": "GOOD",
            "metrics": dict(BASE_METRICS),
            "brightness_pct": 45,
        }
        normalized, _ = self.adapter.normalize(TOPIC, raw, self.received)
        self.assertEqual(normalized["metrics"]["dimming_pct"]["value"], 45)
        self.assertEqual(normalized["metrics"]["dimming_pct"]["quality"], "measured")


if __name__ == "__main__":
    unittest.main()
