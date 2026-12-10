"""Unit tests for the cloud-side W6 Adaptive Lighting controller.

No broker and no board are required: a fake MQTT client captures the DIM
command so the policy, envelope verification and replay handling can be checked
on the host. Run with:

    python -m unittest tests.test_adaptive_controller -v
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from adaptive.controller import (  # noqa: E402
    AdaptiveController,
    build_dim_command,
    decide_brightness,
    parse_alert_topic,
)
from iot_protocol.headers import build_headers, verify_envelope  # noqa: E402
from iot_protocol.signing import derive_device_key  # noqa: E402

SECRET = "unit-test-master-secret-not-a-real-key"
SITE, TYPE, DEVICE = "SITE_01", "light", "LGT_NODE_001"
TOPIC = f"alerts/v1/{SITE}/{TYPE}/{DEVICE}"


class FakeInfo:
    def __init__(self, published: bool = True) -> None:
        self._published = published

    def wait_for_publish(self, timeout=None):  # noqa: ARG002
        return None

    def is_published(self) -> bool:
        return self._published


class FakeClient:
    def __init__(self, published: bool = True) -> None:
        self.published = published
        self.calls: list[dict] = []

    def publish(self, topic, payload, qos=0, retain=False, properties=None):
        self.calls.append(
            {"topic": topic, "payload": payload, "qos": qos,
             "retain": retain, "properties": properties}
        )
        return FakeInfo(self.published)


def signed_alert(alert_code: str, event_seq: int, occupancy: bool,
                 key: bytes | None = None) -> tuple[bytes, list[tuple[str, str]]]:
    key = key or derive_device_key(SECRET, SITE, TYPE, DEVICE)
    body = {
        "schema_version": "1.0.0",
        "alert_code": alert_code,
        "severity": "INFO",
        "message": "unit test",
        "device_id": DEVICE,
        "ts_ms": 1_700_000_000_000,
        "source_time": 1_700_000_000,
        "event_seq": event_seq,
        "sensors": {"occupancy": occupancy, "positions_mask": 1 if occupancy else 0,
                    "position": 0, "lux": 10.0, "lux_valid": True,
                    "bh1750_ok": True},
    }
    payload = json.dumps(body, separators=(",", ":")).encode("utf-8")
    headers, _, _ = build_headers(key, TOPIC, payload)
    return payload, list(headers.items())


class DecideBrightnessTests(unittest.TestCase):
    def test_vehicle_events_map_to_configured_levels(self):
        self.assertEqual(decide_brightness("VEHICLE_ENTER", 100, 0), 100)
        self.assertEqual(decide_brightness("VEHICLE_EXIT", 100, 0), 0)
        self.assertEqual(decide_brightness("VEHICLE_ENTER", 70, 30), 70)
        self.assertEqual(decide_brightness("VEHICLE_EXIT", 70, 30), 30)

    def test_unrelated_alert_has_no_decision(self):
        self.assertIsNone(decide_brightness("TAMPER", 100, 0))
        self.assertIsNone(decide_brightness("", 100, 0))


class ParseTopicTests(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(parse_alert_topic(TOPIC), (SITE, TYPE, DEVICE))

    def test_rejects_malformed(self):
        for topic in (
            f"telemetry/v1/{SITE}/{TYPE}/{DEVICE}",
            f"alerts/v1/{SITE}/{TYPE}",
            f"alerts/v2/{SITE}/{TYPE}/{DEVICE}",
            "alerts/v1/a/b/c/d",
        ):
            self.assertIsNone(parse_alert_topic(topic), topic)


class BuildDimCommandTests(unittest.TestCase):
    def test_command_is_signed_and_verifiable(self):
        key = derive_device_key(SECRET, SITE, TYPE, DEVICE)
        topic, payload, props, cid = build_dim_command(
            key, SITE, TYPE, DEVICE, 100, now_ms=1_700_000_000_000
        )
        self.assertEqual(topic, f"commands/v1/{SITE}/{TYPE}/{DEVICE}/dim")
        document = json.loads(payload)
        self.assertEqual(document["requested_value"], 100)
        self.assertEqual(document["action"], "DIM")
        self.assertEqual(document["source"], "ADAPTIVE_LIGHTING")
        self.assertEqual(document["command_id"], cid)
        # The cloud signs with the device key; the device can verify it.
        verify_envelope(key, topic, payload, props.UserProperty)

    def test_rejects_out_of_range(self):
        key = derive_device_key(SECRET, SITE, TYPE, DEVICE)
        for bad in (-1, 101):
            with self.assertRaises(ValueError):
                build_dim_command(key, SITE, TYPE, DEVICE, bad)


class AdaptiveControllerTests(unittest.TestCase):
    def make(self, client=None, enter=100, exit_=0):
        return AdaptiveController(
            master_secret=SECRET, enter_brightness=enter,
            exit_brightness=exit_, client=client,
        )

    def test_enter_publishes_signed_command(self):
        client = FakeClient()
        controller = self.make(client)
        payload, props = signed_alert("VEHICLE_ENTER", 1, True)
        decision = controller.handle_message(TOPIC, payload, props)
        self.assertIsNotNone(decision)
        self.assertEqual(decision.brightness, 100)
        self.assertTrue(decision.occupancy)
        self.assertEqual(decision.event_seq, 1)
        self.assertEqual(len(client.calls), 1)
        call = client.calls[0]
        self.assertEqual(call["topic"], f"commands/v1/{SITE}/{TYPE}/{DEVICE}/dim")
        key = derive_device_key(SECRET, SITE, TYPE, DEVICE)
        verify_envelope(key, call["topic"], call["payload"], call["properties"].UserProperty)

    def test_exit_publishes_zero(self):
        client = FakeClient()
        controller = self.make(client)
        payload, props = signed_alert("VEHICLE_EXIT", 2, False)
        decision = controller.handle_message(TOPIC, payload, props)
        self.assertIsNotNone(decision)
        self.assertEqual(decision.brightness, 0)
        self.assertFalse(decision.occupancy)
        self.assertEqual(len(client.calls), 1)

    def test_repeated_state_is_suppressed(self):
        client = FakeClient()
        controller = self.make(client)
        payload, props = signed_alert("VEHICLE_ENTER", 1, True)
        self.assertIsNotNone(controller.handle_message(TOPIC, payload, props))
        # Distinct correlation id/timestamp so the replay guard allows it.
        payload2, props2 = signed_alert("VEHICLE_ENTER", 2, True)
        self.assertIsNone(controller.handle_message(TOPIC, payload2, props2))
        self.assertEqual(len(client.calls), 1)

    def test_bad_signature_is_rejected(self):
        client = FakeClient()
        controller = self.make(client)
        wrong = derive_device_key("different-secret", SITE, TYPE, DEVICE)
        payload, props = signed_alert("VEHICLE_ENTER", 1, True, key=wrong)
        self.assertIsNone(controller.handle_message(TOPIC, payload, props))
        self.assertEqual(controller.rejected, 1)
        self.assertEqual(client.calls, [])

    def test_replay_is_rejected(self):
        client = FakeClient()
        controller = self.make(client)
        payload, props = signed_alert("VEHICLE_ENTER", 1, True)
        self.assertIsNotNone(controller.handle_message(TOPIC, payload, props))
        # Same exact envelope again -> replay guard must reject.
        self.assertIsNone(controller.handle_message(TOPIC, payload, props))
        self.assertEqual(controller.rejected, 1)
        self.assertEqual(len(client.calls), 1)

    def test_non_vehicle_alert_is_ignored(self):
        client = FakeClient()
        controller = self.make(client)
        payload, props = signed_alert("TAMPER", 1, False)
        self.assertIsNone(controller.handle_message(TOPIC, payload, props))
        self.assertEqual(client.calls, [])

    def test_failed_publish_rolls_back_suppression(self):
        client = FakeClient(published=False)
        controller = self.make(client)
        payload, props = signed_alert("VEHICLE_ENTER", 1, True)
        self.assertIsNone(controller.handle_message(TOPIC, payload, props))
        # Next alert must retry because the failed publish was rolled back.
        payload2, props2 = signed_alert("VEHICLE_ENTER", 2, True)
        self.assertIsNone(controller.handle_message(TOPIC, payload2, props2))
        self.assertEqual(len(client.calls), 2)


if __name__ == "__main__":
    unittest.main()
