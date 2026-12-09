"""Host-side W6 vehicle simulator and Adaptive Lighting verifier.

This tool stands in for the physical ESP32 until the board arrives. It uses the
*same* provisioning identity the firmware would use (the ``esp32-<uuid>`` client
certificate), derives the per-device HMAC key on the host, and publishes
firmware-identical signed messages over the Staging Mosquitto TLS listener:

    1. one telemetry frame on ``telemetry/v1/{site}/{type}/{id}``
    2. ``VEHICLE_ENTER`` on ``alerts/v1/{site}/{type}/{id}``
    3. ``VEHICLE_EXIT``  on ``alerts/v1/{site}/{type}/{id}``

Between 2 and 3 it listens on ``commands/v1/{site}/{type}/{id}/dim`` and verifies
that the Adaptive Lighting controller published a correctly signed DIM command
with the configured brightness. Every received command signature is verified
with the same device key, so this doubles as an end-to-end HMAC check.

It never prints the master secret, device key, PEM contents or passwords.

Example:
    python tools/w6_vehicle_sim.py \
        --ca .staging/pki/esp32-<uuid>/ca.crt \
        --cert .staging/pki/esp32-<uuid>/client.crt \
        --key .staging/pki/esp32-<uuid>/client.key \
        --secret-file .staging/secrets/signing \
        --site SITE_01 --device-type light --device-id LGT_NODE_001
"""

from __future__ import annotations

import argparse
import json
import ssl
import sys
import threading
import time
from pathlib import Path
from typing import Optional
from uuid import uuid4

import paho.mqtt.client as mqtt
from paho.mqtt.packettypes import PacketTypes
from paho.mqtt.properties import Properties

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from iot_protocol.headers import build_headers, verify_envelope  # noqa: E402
from iot_protocol.signing import derive_device_key  # noqa: E402

CONTENT_TYPE = "application/json"


def epoch_ms() -> int:
    return int(time.time() * 1000)


def telemetry_payload(
    device_id: str, sequence: int, occupancy: bool, position: int, lux: float
) -> dict:
    """Mirror pccom_render_telemetry_json field-for-field."""
    return {
        "schema_version": "1.0.0",
        "message_id": str(uuid4()),
        "asset_id": device_id,
        "sequence": sequence,
        "source_time": int(time.time()),
        "metrics": {
            "power_w": 48.0,
            "energy_wh": 125.40 + sequence * 0.01,
            "voltage_v": 220.0,
            "current_a": round(48.0 / 220.0, 3),
            "power_factor": 0.95,
            "temperature_c": 47.0,
            "ambient_lux": round(lux, 1),
        },
        "sensors": {
            "occupancy": occupancy,
            "positions_mask": 1 if occupancy else 0,
            "position": position,
            "lux": round(lux, 1),
            "lux_valid": True,
            "bh1750_ok": True,
        },
        "brightness_pct": 50,
        "relay_state": True,
        "quality": "GOOD",
    }


def alert_payload(
    device_id: str,
    event_name: str,
    event_seq: int,
    occupancy: bool,
    position: int,
    lux: float,
) -> dict:
    """Mirror pccom_render_vehicle_alert_json field-for-field."""
    message = (
        "Vehicle entered parking position"
        if event_name == "VEHICLE_ENTER"
        else "Vehicle exited parking position"
    )
    return {
        "schema_version": "1.0.0",
        "alert_code": event_name,
        "severity": "INFO",
        "message": message,
        "device_id": device_id,
        "ts_ms": epoch_ms(),
        "source_time": int(time.time()),
        "event_seq": event_seq,
        "sensors": {
            "occupancy": occupancy,
            "positions_mask": 1 if occupancy else 0,
            "position": position,
            "lux": round(lux, 1),
            "lux_valid": True,
            "bh1750_ok": True,
        },
    }


def publish_properties(headers: dict[str, str], cid: str) -> Properties:
    props = Properties(PacketTypes.PUBLISH)
    props.UserProperty = list(headers.items())
    props.ContentType = CONTENT_TYPE
    props.CorrelationData = cid.encode("ascii")
    return props


class Simulator:
    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self.secret = Path(args.secret_file).read_text(encoding="utf-8").strip()
        self.device_key = derive_device_key(
            self.secret, args.site, args.device_type, args.device_id
        )
        self.connected = threading.Event()
        self.commands: list[dict] = []
        self.received = threading.Condition()
        self.client: Optional[mqtt.Client] = None

    # ---- MQTT callbacks -------------------------------------------------
    def on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            print(f"CONNECT failed: {reason_code}", file=sys.stderr)
            return
        client.subscribe(self.command_topic(), qos=1)
        self.connected.set()

    def on_message(self, client, userdata, message):
        props = getattr(message.properties, "UserProperty", None) or []
        try:
            verify_envelope(
                self.device_key, message.topic, message.payload, props
            )
            document = json.loads(message.payload.decode("utf-8"))
        except Exception as exc:  # noqa: BLE001
            print(f"REJECT command: {type(exc).__name__}", file=sys.stderr)
            return
        with self.received:
            self.commands.append(document)
            self.received.notify_all()

    # ---- Helpers --------------------------------------------------------
    def command_topic(self) -> str:
        return "commands/v1/{}/{}/{}/dim".format(
            self.args.site, self.args.device_type, self.args.device_id
        )

    def data_topic(self, category: str) -> str:
        return "{}/v1/{}/{}/{}".format(
            category, self.args.site, self.args.device_type, self.args.device_id
        )

    def publish_signed(self, topic: str, payload: dict) -> str:
        body = json.dumps(
            payload, separators=(",", ":"), ensure_ascii=False
        ).encode("utf-8")
        headers, cid, _ = build_headers(self.device_key, topic, body)
        info = self.client.publish(
            topic, body, qos=1, retain=False,
            properties=publish_properties(headers, cid),
        )
        info.wait_for_publish(timeout=10)
        if not info.is_published():
            raise RuntimeError(f"publish not acknowledged for {topic}")
        return cid

    def wait_for_brightness(self, expected: int, timeout: float) -> Optional[dict]:
        deadline = time.monotonic() + timeout
        with self.received:
            while True:
                for doc in self.commands:
                    if doc.get("requested_value") == expected:
                        return doc
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return None
                self.received.wait(remaining)

    def wait_connected(self, timeout: float) -> None:
        if not self.connected.wait(timeout):
            raise TimeoutError("MQTT CONNECT did not complete")

    # ---- Scenario -------------------------------------------------------
    def run(self) -> int:
        a = self.args
        client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id=f"w6-sim-{uuid4().hex[:12]}",
            protocol=mqtt.MQTTv5,
        )
        client.tls_set(
            ca_certs=a.ca, certfile=a.cert, keyfile=a.key,
            cert_reqs=ssl.CERT_REQUIRED,
        )
        client.on_connect = self.on_connect
        client.on_message = self.on_message
        client.reconnect_delay_set(1, 10)
        self.client = client

        print(f"connecting {a.host}:{a.port} as {a.device_type}/{a.device_id}")
        client.connect(a.host, a.port, keepalive=15)
        client.loop_start()
        try:
            self.wait_connected(15)
            print(f"subscribed {self.command_topic()}")

            seq = 1
            self.publish_signed(
                self.data_topic("telemetry"),
                telemetry_payload(a.device_id, seq, False, 0, 12.5),
            )
            print(f"published telemetry seq={seq}")

            enter_seq = 1
            self.publish_signed(
                self.data_topic("alerts"),
                alert_payload(a.device_id, "VEHICLE_ENTER", enter_seq, True, 0, 12.5),
            )
            print(f"published VEHICLE_ENTER event_seq={enter_seq}")
            enter_cmd = self.wait_for_brightness(a.enter_brightness, a.timeout)
            if enter_cmd is None:
                print("FAIL: no DIM command for VEHICLE_ENTER", file=sys.stderr)
                return 2
            print(
                "PASS VEHICLE_ENTER -> DIM {}% (command_id={})".format(
                    enter_cmd.get("requested_value"), enter_cmd.get("command_id")
                )
            )

            exit_seq = 2
            self.publish_signed(
                self.data_topic("alerts"),
                alert_payload(a.device_id, "VEHICLE_EXIT", exit_seq, False, 0, 12.5),
            )
            print(f"published VEHICLE_EXIT event_seq={exit_seq}")
            exit_cmd = self.wait_for_brightness(a.exit_brightness, a.timeout)
            if exit_cmd is None:
                print("FAIL: no DIM command for VEHICLE_EXIT", file=sys.stderr)
                return 3
            print(
                "PASS VEHICLE_EXIT  -> DIM {}% (command_id={})".format(
                    exit_cmd.get("requested_value"), exit_cmd.get("command_id")
                )
            )
            print("PASS W6 adaptive lighting end-to-end (MQTT 5 + mTLS + HMAC)")
            return 0
        finally:
            client.loop_stop()
            client.disconnect()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default=_default_host())
    parser.add_argument("--port", type=int, default=8883)
    parser.add_argument("--ca", required=True)
    parser.add_argument("--cert", required=True)
    parser.add_argument("--key", required=True)
    parser.add_argument("--secret-file", required=True)
    parser.add_argument("--site", default="SITE_01")
    parser.add_argument("--device-type", default="light")
    parser.add_argument("--device-id", default="LGT_NODE_001")
    parser.add_argument("--enter-brightness", type=int, default=100)
    parser.add_argument("--exit-brightness", type=int, default=0)
    parser.add_argument("--timeout", type=float, default=20.0)
    args = parser.parse_args()
    if not Path(args.secret_file).is_file():
        parser.error("--secret-file not found (keep it outside the repo)")
    return Simulator(args).run()


def _default_host() -> str:
    compose_env = ROOT / ".staging" / "compose.env"
    if compose_env.is_file():
        for line in compose_env.read_text(encoding="utf-8").splitlines():
            if line.startswith("STAGING_HOST="):
                return line.split("=", 1)[1].strip()
    return "127.0.0.1"


if __name__ == "__main__":
    raise SystemExit(main())
