"""Kiểm chứng một alert đã ký từ firmware ESP-IDF (W6 vehicle events).

Tool chạy trên host, không cần bo hay broker. Đầu vào là payload JSON nguyên
văn đã publish và User Properties MQTT 5 dạng JSON. Với alert VEHICLE_ENTER /
VEHICLE_EXIT, tool còn kiểm tra ``event_seq`` và object ``sensors``.

Không in payload, PEM hay master secret ra stdout/stderr — chỉ in metadata an
toàn.

Ví dụ:

    python tools/verify_firmware_alert.py \\
        --payload-file captured-alert.json --props-file props.json \\
        --topic alerts/v1/SITE_01/light/LGT_NODE_001 \\
        --site SITE_01 --device-type light --device-id LGT_NODE_001 \\
        --secret-file C:/secure/master.secret --last-event-seq 2
"""

from __future__ import annotations

import argparse
import getpass
import hashlib
import hmac
import json
import os
import re
import sys
from pathlib import Path
from typing import Optional

SRC_ROOT = Path(__file__).resolve().parents[1] / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from iot_protocol.signing import derive_device_key  # noqa: E402

SCHEMA_VERSION = "1.0.0"
VEHICLE_ALERT_CODES = frozenset({"VEHICLE_ENTER", "VEHICLE_EXIT"})


class AlertError(Exception):
    """Alert không hợp lệ; message an toàn để in ra log."""


def _configure_utf8_streams() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")


def _require_headers(user_properties: dict[str, str]) -> tuple[str, str, str]:
    for name in ("correlation_id", "ts_ms", "signature"):
        if name not in user_properties:
            raise AlertError(f"thiếu user property {name}")
    correlation_id = user_properties["correlation_id"]
    ts_ms = user_properties["ts_ms"]
    signature = user_properties["signature"]
    if not re.fullmatch(r"[0-9a-fA-F-]{36}", correlation_id):
        raise AlertError("correlation_id không đúng định dạng UUID")
    if not ts_ms.isdigit():
        raise AlertError("ts_ms không phải số nguyên")
    if not re.fullmatch(r"[0-9a-fA-F]{64}", signature):
        raise AlertError("signature không phải HMAC-SHA256 hex")
    return correlation_id, ts_ms, signature


def verify_record(
    payload_text: str,
    *,
    topic: str,
    user_properties: dict[str, str],
    master_secret: str,
    site: str,
    device_type: str,
    device_id: str,
    last_event_seq: Optional[int] = None,
) -> dict:
    """Kiểm chứng một alert; trả metadata an toàn hoặc nêu AlertError."""
    expected_topic = f"alerts/v1/{site}/{device_type}/{device_id}"
    if topic != expected_topic:
        raise AlertError(f"topic {topic!r} không đúng {expected_topic!r}")

    correlation_id, ts_ms, signature = _require_headers(user_properties)

    try:
        payload = json.loads(payload_text)
    except (json.JSONDecodeError, TypeError) as exc:
        raise AlertError("payload không phải JSON hợp lệ") from exc
    if not isinstance(payload, dict):
        raise AlertError("payload không phải object JSON")
    if payload.get("schema_version") != SCHEMA_VERSION:
        raise AlertError("schema_version không đúng 1.0.0")
    if payload.get("device_id") != device_id:
        raise AlertError(f"device_id khác {device_id}")
    if payload.get("ts_ms") != int(ts_ms):
        raise AlertError("ts_ms trong payload khác user property")

    alert_code = payload.get("alert_code")
    if not isinstance(alert_code, str) or not alert_code:
        raise AlertError("thiếu alert_code")
    severity = payload.get("severity")
    if not isinstance(severity, str) or not severity:
        raise AlertError("thiếu severity")

    event_seq = payload.get("event_seq")
    if alert_code in VEHICLE_ALERT_CODES:
        if not isinstance(event_seq, int) or isinstance(event_seq, bool) or event_seq <= 0:
            raise AlertError("event_seq không phải số nguyên dương")
        sensors = payload.get("sensors")
        if not isinstance(sensors, dict):
            raise AlertError("thiếu object sensors")
        if not isinstance(sensors.get("occupancy"), bool):
            raise AlertError("sensors.occupancy không phải boolean")
        for field in ("positions_mask", "position"):
            value = sensors.get(field)
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise AlertError(f"sensors.{field} không phải số nguyên không âm")
        if not isinstance(sensors.get("lux"), (int, float)) or isinstance(
            sensors.get("lux"), bool
        ):
            raise AlertError("sensors.lux không phải số")
        if not isinstance(sensors.get("lux_valid"), bool):
            raise AlertError("sensors.lux_valid không phải boolean")

    canonical = f"v1\n{topic}\n{correlation_id}\n{ts_ms}\n{payload_text}"
    key = derive_device_key(master_secret, site, device_type, device_id)
    expected = hmac.new(key, canonical.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature.lower()):
        raise AlertError("signature không khớp canonical payload")

    if last_event_seq is not None and alert_code in VEHICLE_ALERT_CODES:
        if event_seq != last_event_seq + 1:
            raise AlertError(
                f"event_seq {event_seq} không nối tiếp sau {last_event_seq}"
            )

    return {
        "alert_code": alert_code,
        "severity": severity,
        "event_seq": event_seq,
        "message_id": correlation_id,
        "ts_ms": ts_ms,
    }


def _read_text(path: str, name: str) -> str:
    try:
        return Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        raise AlertError(f"không đọc được {name}: {path}") from exc


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Kiểm chứng alert firmware đã ký (chỉ đọc, không sửa gì).",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--payload-file", required=True, help="file chứa payload JSON nguyên văn")
    parser.add_argument("--props-file", required=True, help="file JSON của User Properties MQTT 5")
    parser.add_argument("--topic", required=True)
    parser.add_argument("--site", default="SITE_01")
    parser.add_argument("--device-type", default="light")
    parser.add_argument("--device-id", required=True)
    parser.add_argument("--secret-file", help="file chứa HMAC master secret")
    parser.add_argument("--last-event-seq", type=int, help="event_seq bản tin trước đó")
    args = parser.parse_args(argv)
    if not args.secret_file and "PCCOM_SIGNING_SECRET" not in os.environ:
        args.secret = getpass.getpass("HMAC master secret (ẩn, không echo): ")
    elif args.secret_file:
        args.secret = _read_text(args.secret_file, "secret file").rstrip("\r\n")
    else:
        args.secret = os.environ["PCCOM_SIGNING_SECRET"]
    if not args.secret:
        raise AlertError("HMAC master secret rỗng")
    return args


def main(argv: Optional[list[str]] = None) -> int:
    _configure_utf8_streams()
    try:
        args = parse_args(argv)
        props = json.loads(_read_text(args.props_file, "props file"))
        if not isinstance(props, dict):
            raise AlertError("props file phải là object JSON")
        result = verify_record(
            _read_text(args.payload_file, "payload file"),
            topic=args.topic,
            user_properties=props,
            master_secret=args.secret,
            site=args.site,
            device_type=args.device_type,
            device_id=args.device_id,
            last_event_seq=args.last_event_seq,
        )
    except AlertError as exc:
        print(f"Lỗi alert: {exc}", file=sys.stderr)
        return 2
    except (json.JSONDecodeError, ValueError) as exc:
        print(f"Lỗi alert: props file không đúng JSON: {exc}", file=sys.stderr)
        return 2
    print(
        f"OK code={result['alert_code']} event_seq={result['event_seq']} "
        f"message_id={result['message_id']} ts_ms={result['ts_ms']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
