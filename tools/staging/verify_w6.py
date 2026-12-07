"""Run the signed MQTT to authenticated Backend demo against isolated assets."""

import argparse
import json
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.request import Request, urlopen
from uuid import uuid4

import paho.mqtt.client as mqtt
from ingestion.publish_demo import encode, packet
from iot_protocol.headers import build_headers, verify_envelope
from iot_protocol.mqtt5 import make_publish_properties
from iot_protocol.signing import derive_device_key


def wait_for(probe, message, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = probe()
        if result:
            return result
        time.sleep(0.25)
    raise TimeoutError(message)


def run(quick=False):
    if os.getenv("STAGING_DEMO") != "1":
        raise RuntimeError("The synthetic test requires an isolated Staging demo runtime")
    runtime = Path(os.getenv("STAGING_SECRET_DIR", "/run/secrets"))
    registry = json.loads(Path(os.getenv("STAGING_REGISTRY_FILE", "/run/config/registry.json")).read_text())
    assets = {asset["device_code"]: asset for asset in registry["assets"]}
    if not all(asset.get("is_demo") and asset["field_site"] == "W5_DEMO" for asset in assets.values()):
        raise RuntimeError("The synthetic test requires the built-in demo registry")
    signing = (runtime / "signing").read_text().strip()
    base = os.getenv("API_BASE_URL", "http://api:8000/api/v1")
    adapter_health = os.getenv("AI_ADAPTER_HEALTH_URL", "http://ai-telemetry-adapter:8081/healthz")

    def request(path, body=None, token=None):
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        if body is not None:
            headers["Idempotency-Key"] = str(uuid4())
        req = Request(base + path, headers=headers, data=json.dumps(body).encode() if body is not None else None)
        with urlopen(req, timeout=15) as response:
            return json.load(response)

    def readiness():
        try:
            with urlopen(adapter_health, timeout=2) as response:
                return json.load(response)["status"] == "ok"
        except OSError:
            return False

    wait_for(readiness, "AI adapter did not subscribe to MQTT", timeout=45)
    token = request("/auth/login", {
        "username": "staging-operator",
        "password": (runtime / "operator_password").read_text().strip(),
    })["access_token"]
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="w6-demo-" + uuid4().hex, protocol=mqtt.MQTTv5)
    client.tls_set(os.environ["MQTT_CA_FILE"], os.environ["MQTT_CERT_FILE"], os.environ["MQTT_KEY_FILE"])
    subscribed = threading.Event()
    callback_errors = []

    def properties(topic, payload, correlation_id=None):
        _, _, site, device_type, device, *_ = topic.split("/")
        secret = derive_device_key(signing, site, device_type, device)
        headers, cid, _ = build_headers(secret, topic, payload, correlation_id=correlation_id)
        return make_publish_properties(headers, correlation_data=cid.encode())

    def on_command(c, userdata, message):
        try:
            _, _, site, dtype, device, _ = message.topic.split("/")
            secret = derive_device_key(signing, site, dtype, device)
            cid, _, _ = verify_envelope(secret, message.topic, message.payload, message.properties.UserProperty)
            body = json.loads(message.payload)
            if body["command_id"] != cid:
                raise ValueError("Demo command correlation mismatch")
            topic = message.topic + "/result"
            payload = encode({"command_id": cid, "status": "EXECUTED"})
            c.publish(topic, payload, qos=1, properties=properties(topic, payload, cid))
        except Exception as exc:
            callback_errors.append(str(exc))

    def on_connect(c, userdata, flags, reason, props):
        if not reason.is_failure:
            c.subscribe("commands/v1/W5_DEMO/+/+/dim", qos=1)

    def on_subscribe(c, userdata, mid, reasons, props):
        if all(not reason.is_failure for reason in reasons):
            subscribed.set()

    client.on_connect = on_connect
    client.on_subscribe = on_subscribe
    client.on_message = on_command
    client.connect(os.getenv("MQTT_HOST", "mosquitto"), int(os.getenv("MQTT_PORT", "8883")))
    client.loop_start()

    def send(asset, *, timestamp=None, brightness=20, temperature=45, voltage=220, legacy=False):
        timestamp = timestamp or datetime.now(timezone.utc)
        kind = asset["kind"]
        dtype = "light" if kind == "lighting" else "led_display"
        topic = f"telemetry/v1/{asset['field_site']}/{dtype}/{asset['device_code']}"
        message_id = str(uuid4())
        sequence = time.time_ns() // 1000
        if legacy:
            raw = {
                "schema_version": "1.0.0", "message_id": message_id, "asset_id": asset["device_code"],
                "sequence": sequence, "source_time": timestamp.timestamp(),
                "metrics": {"voltage_v": voltage, "current_a": 0.22, "temperature_c": temperature},
                "brightness_pct": brightness, "relay_state": True, "quality": "GOOD",
            }
        else:
            raw = packet(kind, message_id, sequence, timestamp, .01, 5)
            raw.update(asset_id=asset["asset_id"], device_id=asset["device_id"])
            observed = "dimming_pct" if kind == "lighting" else "brightness_pct"
            raw["metrics"].update({
                observed: {"value": brightness, "unit": "%", "quality": "measured"},
                "temperature_c": {"value": temperature, "unit": "°C", "quality": "measured"},
                "voltage_v": {"value": voltage, "unit": "V", "quality": "measured"},
            })
            if kind == "lighting":
                raw["metrics"]["is_on"] = {"value": True, "unit": "1", "quality": "measured"}
        payload = encode(raw)
        result = client.publish(topic, payload, qos=1, properties=properties(topic, payload))
        result.wait_for_publish(timeout=10)
        if not result.is_published():
            raise RuntimeError(f"MQTT did not acknowledge demo telemetry for {asset['device_code']}")
        return message_id

    def alerts():
        return request("/console/ai-alerts?limit=200", token=token)["items"]

    def event_seen(code, ids):
        for item in alerts():
            if item["fault_code"] == code and item["taxonomy"] == "at06-v1" and item["source_message_id"] in ids:
                return item["source_message_id"]
        return None

    receipts = {}
    try:
        if not subscribed.wait(10):
            raise RuntimeError("Demo publisher could not subscribe to the command topic")
        light1, light2, led = (assets[key] for key in ("W5_LIGHT_001", "W5_LIGHT_002", "W5_LED_001"))
        dim = request("/console/dimming", {
            "asset_ids": [light1["asset_id"], light2["asset_id"]], "brightness": 60,
        }, token=token)
        def commands_acknowledged():
            commands = request("/console/commands/" + dim["batch_id"], token=token)["commands"]
            return len(commands) == 2 and all(row["state"] == "executed" for row in commands)
        wait_for(commands_acknowledged, "Demo dimming commands were not acknowledged")
        if callback_errors:
            raise RuntimeError(str(callback_errors))

        outage = send(light1, voltage=0, legacy=True)
        send(light2)
        time.sleep(max(5, light2["heartbeat_s"]) + 0.5)
        stuck = send(light2)

        # Replay a continuous, clock-synced run of existing hot telemetry into the demo.
        # MQTT signing timestamps are current. Source timestamps retain their original spacing.
        overheat_samples = []
        end = datetime.now(timezone.utc)
        for seconds_before in range(305, -1, -5):
            overheat_samples.append(send(led, timestamp=end - timedelta(seconds=seconds_before), temperature=82))

        for code, source_ids in (("F01", [outage]), ("F02", [stuck]), ("F03", overheat_samples)):
            receipts[code] = wait_for(lambda: event_seen(code, source_ids), f"{code} did not reach authenticated Backend API")
            print(f"{code} PASS source_message_id={receipts[code]}", flush=True)
        if not quick:
            last_contact = send(led)
            print("F04: waiting for the configured 180 seconds of telemetry silence.", flush=True)
            receipts["F04"] = wait_for(lambda: event_seen("F04", [last_contact]), "F04 did not reach Backend", timeout=220)
            print(f"F04 PASS source_message_id={receipts['F04']}", flush=True)

        print(json.dumps({
            "environment": "isolated-demo",
            "checks": receipts,
            "verified_transport": ["mqtt-mtls", "signed-telemetry", "http-inference", "signed-alert", "authenticated-backend"],
            "f04_executed": not quick,
        }, indent=2), flush=True)
    finally:
        client.disconnect()
        client.loop_stop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--quick", action="store_true", help="Skip the real 180-second communication timeout")
    run(quick=parser.parse_args().quick)
