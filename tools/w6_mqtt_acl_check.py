"""Verify the Staging Mosquitto ACL for a provisioned W6 device.

Connects with the device's own ``esp32-<uuid>`` client certificate and checks:

* allowed  publish on its own ``alerts/v1/{site}/{type}/{id}``   -> success
* denied   publish on another device's telemetry topic           -> not authorized
* read isolation: the device may subscribe to a wildcard, but the broker must
  only deliver messages published to its *own* command topic. An authorised
  service (``svc-adaptive``) publishes to another device's command topic and to
  the device's own topic; the device must receive only the latter.

Mosquitto's built-in ACL grants most SUBACKs but filters delivery per published
topic, so delivery isolation is the meaningful read check.

It never prints secrets or PEM contents.

Example:
    python tools/w6_mqtt_acl_check.py \
        --host 127.0.0.1 \
        --ca .staging/pki/esp32-<uuid>/ca.crt \
        --cert .staging/pki/esp32-<uuid>/client.crt \
        --key .staging/pki/esp32-<uuid>/client.key \
        --secret-file .staging/secrets/signing \
        --pub-ca .staging/pki/svc-adaptive/ca.crt \
        --pub-cert .staging/pki/svc-adaptive/client.crt \
        --pub-key .staging/pki/svc-adaptive/client.key
"""

from __future__ import annotations

import argparse
import json
import ssl
import sys
import threading
from pathlib import Path
from uuid import uuid4

import paho.mqtt.client as mqtt
from paho.mqtt.packettypes import PacketTypes
from paho.mqtt.properties import Properties

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from iot_protocol.headers import build_headers  # noqa: E402
from iot_protocol.signing import derive_device_key  # noqa: E402

NOT_AUTHORIZED = 0x87


def rc_value(reason) -> int:
    value = getattr(reason, "value", reason)
    try:
        return int(value)
    except (TypeError, ValueError):
        return -1


def make_client(prefix: str) -> mqtt.Client:
    return mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,
        client_id=f"{prefix}-{uuid4().hex[:12]}",
        protocol=mqtt.MQTTv5,
    )


class AclProbe:
    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self.device_connected = threading.Event()
        self.pub_connected = threading.Event()
        self.pubacks: dict[int, int] = {}
        self.received: dict[str, int] = {}
        self.lock = threading.Condition()
        self.device_key = derive_device_key(
            Path(args.secret_file).read_text(encoding="utf-8").strip(),
            args.site, args.device_type, args.device_id,
        )

    # ---- device callbacks ----------------------------------------------
    def on_device_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            print(f"CONNECT failed: {reason_code}", file=sys.stderr)
            return
        self.device_connected.set()

    def on_publish_ack(self, client, userdata, mid, reason_code, properties):
        with self.lock:
            self.pubacks[mid] = rc_value(reason_code)
            self.lock.notify_all()

    def on_message(self, client, userdata, message):
        with self.lock:
            self.received[message.topic] = self.received.get(message.topic, 0) + 1
            self.lock.notify_all()

    # ---- helpers -------------------------------------------------------
    def await_puback(self, mid: int, timeout: float = 5.0) -> int:
        with self.lock:
            self.lock.wait_for(lambda: mid in self.pubacks, timeout)
            return self.pubacks.get(mid, -1)

    def wait_for_topic(self, topic: str, timeout: float = 5.0) -> int:
        with self.lock:
            self.lock.wait_for(
                lambda: self.received.get(topic, 0) > 0, timeout
            )
            return self.received.get(topic, 0)

    def run(self) -> int:
        a = self.args
        failures = 0

        device = make_client("w6-acl-dev")
        device.tls_set(
            ca_certs=a.ca, certfile=a.cert, keyfile=a.key,
            cert_reqs=ssl.CERT_REQUIRED,
        )
        device.on_connect = self.on_device_connect
        device.on_publish = self.on_publish_ack
        device.on_message = self.on_message
        device.connect(a.host, a.port, keepalive=15)
        device.loop_start()
        try:
            if not self.device_connected.wait(15):
                print("FAIL: device CONNECT timed out", file=sys.stderr)
                return 2

            # --- write ACL --------------------------------------------
            alert_topic = f"alerts/v1/{a.site}/{a.device_type}/{a.device_id}"
            body = json.dumps(
                {"alert_code": "TAMPER", "event_seq": 0}, separators=(",", ":")
            ).encode("utf-8")
            headers, cid, _ = build_headers(self.device_key, alert_topic, body)
            props = Properties(PacketTypes.PUBLISH)
            props.UserProperty = list(headers.items())
            props.ContentType = "application/json"
            props.CorrelationData = cid.encode("ascii")
            info_allow = device.publish(alert_topic, body, qos=1, properties=props)
            allow_code = self.await_puback(info_allow.mid)

            spoof = f"telemetry/v1/{a.site}/{a.device_type}/OTHER_NODE"
            info_deny = device.publish(spoof, b"{}", qos=1)
            deny_code = self.await_puback(info_deny.mid)

            failures += self._expect("publish own alerts", allow_code, authorized=True)
            failures += self._expect("publish other telemetry", deny_code, authorized=False)

            # --- read isolation --------------------------------------
            if not (a.pub_ca and a.pub_cert and a.pub_key):
                print("SKIP read isolation: --pub-ca/--pub-cert/--pub-key not given")
            else:
                wildcard = f"commands/v1/{a.site}/{a.device_type}/+/dim"
                device.subscribe(wildcard, qos=1)
                own_cmd = (
                    f"commands/v1/{a.site}/{a.device_type}/{a.device_id}/dim"
                )
                other_cmd = f"commands/v1/{a.site}/{a.device_type}/OTHER_NODE/dim"

                publisher = make_client("w6-acl-pub")
                publisher.tls_set(
                    ca_certs=a.pub_ca, certfile=a.pub_cert, keyfile=a.pub_key,
                    cert_reqs=ssl.CERT_REQUIRED,
                )
                publisher.on_connect = lambda *args, **kw: self.pub_connected.set()
                publisher.connect(a.host, a.port, keepalive=15)
                publisher.loop_start()
                try:
                    if not self.pub_connected.wait(15):
                        print("FAIL: publisher CONNECT timed out", file=sys.stderr)
                        return 2
                    publisher.publish(other_cmd, b'{"probe":"other"}', qos=1)
                    publisher.publish(own_cmd, b'{"probe":"own"}', qos=1)
                    got_own = self.wait_for_topic(own_cmd, 5.0)
                    # Give a wrongly-delivered message time to arrive.
                    with self.lock:
                        self.lock.wait(1.0)
                    got_other = self.received.get(other_cmd, 0)
                finally:
                    publisher.loop_stop()
                    publisher.disconnect()

                if got_own > 0 and got_other == 0:
                    print(
                        f"PASS read isolation: own={got_own} other={got_other}"
                    )
                else:
                    print(
                        f"FAIL read isolation: own={got_own} other={got_other}"
                    )
                    failures += 1

            if failures:
                print(f"FAIL: {failures} ACL expectation(s) wrong")
                return 1
            print("PASS W6 device ACL (own topics allowed, other device isolated)")
            return 0
        finally:
            device.loop_stop()
            device.disconnect()

    @staticmethod
    def _expect(label: str, code: int, *, authorized: bool) -> int:
        granted = code != NOT_AUTHORIZED and code != -1
        if granted == authorized:
            state = "granted" if authorized else "denied"
            print(f"PASS {label}: {state} (0x{code:02x})")
            return 0
        expected = "granted" if authorized else "denied (0x87)"
        print(f"FAIL {label}: got 0x{code:02x}, expected {expected}")
        return 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default=_default_host())
    parser.add_argument("--port", type=int, default=8883)
    parser.add_argument("--ca", required=True)
    parser.add_argument("--cert", required=True)
    parser.add_argument("--key", required=True)
    parser.add_argument("--secret-file", required=True)
    parser.add_argument("--pub-ca")
    parser.add_argument("--pub-cert")
    parser.add_argument("--pub-key")
    parser.add_argument("--site", default="SITE_01")
    parser.add_argument("--device-type", default="light")
    parser.add_argument("--device-id", default="LGT_NODE_001")
    args = parser.parse_args()
    if not Path(args.secret_file).is_file():
        parser.error("--secret-file not found (keep it outside the repo)")
    return AclProbe(args).run()


def _default_host() -> str:
    compose_env = ROOT / ".staging" / "compose.env"
    if compose_env.is_file():
        for line in compose_env.read_text(encoding="utf-8").splitlines():
            if line.startswith("STAGING_HOST="):
                return line.split("=", 1)[1].strip()
    return "127.0.0.1"


if __name__ == "__main__":
    raise SystemExit(main())
