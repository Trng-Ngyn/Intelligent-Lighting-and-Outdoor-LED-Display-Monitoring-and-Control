"""Capture real firmware alerts (payload + MQTT 5 User Properties) for W6.

Run this on the host while the board publishes. It subscribes to the alert
topic with a Staging identity that is allowed to read alerts (``svc-adaptive``
or ``svc-web-gateway``), then writes each message to two files outside the
repository:

    <prefix>-<n>-payload.json   exact bytes published by the firmware
    <prefix>-<n>-props.json     the UserProperty list as JSON

Those two files feed ``tools/verify_firmware_alert.py``. The tool prints only
safe metadata (topic, byte counts, correlation id, ts_ms) — never the payload or
secret.

Example:
    python tools/w6_capture.py \
        --ca .staging/pki/svc-adaptive/ca.crt \
        --cert .staging/pki/svc-adaptive/client.crt \
        --key .staging/pki/svc-adaptive/client.key \
        --topic alerts/v1/SITE_01/light/LGT_NODE_001 \
        --out-dir C:/secure/w6-capture --count 2 --timeout 120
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

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default=_default_host())
    parser.add_argument("--port", type=int, default=8883)
    parser.add_argument("--ca", required=True)
    parser.add_argument("--cert", required=True)
    parser.add_argument("--key", required=True)
    parser.add_argument("--topic", default="alerts/v1/SITE_01/light/LGT_NODE_001")
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--prefix", default="alert")
    parser.add_argument("--count", type=int, default=2)
    parser.add_argument("--timeout", type=float, default=120.0)
    args = parser.parse_args()

    out = Path(args.out_dir).resolve()
    if ROOT.resolve() in out.parents or out == ROOT.resolve():
        parser.error("--out-dir must be outside the repository")
    out.mkdir(parents=True, exist_ok=True)

    captured = 0
    done = threading.Event()

    def on_connect(client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            print(f"CONNECT failed: {reason_code}", file=sys.stderr)
            done.set()
            return
        client.subscribe(args.topic, qos=1)
        print(f"subscribed {args.topic}")

    def on_message(client, userdata, message):
        nonlocal captured
        props = list(getattr(message.properties, "UserProperty", None) or [])
        n = captured + 1
        payload_path = out / f"{args.prefix}-{n}-payload.json"
        props_path = out / f"{args.prefix}-{n}-props.json"
        payload_path.write_bytes(message.payload)
        props_path.write_text(
            json.dumps([list(item) for item in props], indent=2) + "\n",
            encoding="utf-8",
        )
        header = dict(props)
        print(
            f"captured #{n} topic={message.topic} bytes={len(message.payload)} "
            f"correlation_id={header.get('correlation_id', '?')} "
            f"ts_ms={header.get('ts_ms', '?')}"
        )
        captured += 1
        if captured >= args.count:
            done.set()

    client = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,
        client_id=f"w6-capture-{uuid4().hex[:12]}",
        protocol=mqtt.MQTTv5,
    )
    client.tls_set(
        ca_certs=args.ca, certfile=args.cert, keyfile=args.key,
        cert_reqs=ssl.CERT_REQUIRED,
    )
    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(args.host, args.port, keepalive=15)
    client.loop_start()
    try:
        if not done.wait(args.timeout):
            print(
                f"FAIL: captured {captured}/{args.count} within {args.timeout}s",
                file=sys.stderr,
            )
            return 2
        if captured < args.count:
            return 2
        print(f"PASS captured {captured} alert(s) into {out}")
        return 0
    finally:
        client.loop_stop()
        client.disconnect()


def _default_host() -> str:
    compose_env = ROOT / ".staging" / "compose.env"
    if compose_env.is_file():
        for line in compose_env.read_text(encoding="utf-8").splitlines():
            if line.startswith("STAGING_HOST="):
                return line.split("=", 1)[1].strip()
    return "127.0.0.1"


if __name__ == "__main__":
    raise SystemExit(main())
