#!/usr/bin/env python3
"""Route signed, registered telemetry through AT 06 and the optional W5 models."""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import math
import os
import queue
import ssl
import threading
import time
import uuid
from collections import OrderedDict
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

if __package__:
    from .telemetry_history import DeviceHistory, OFFLINE_SECONDS
else:
    from telemetry_history import DeviceHistory, OFFLINE_SECONDS

LOG = logging.getLogger("w6.ai_telemetry_adapter")
FAULTS = {"F01", "F02", "F03", "F04"}
SEVERITY = {"F01": "CRITICAL", "F02": "WARNING", "F03": "HIGH", "F04": "HIGH"}
TAXONOMY = "at06-v1"
REQUIRED_FEATURES = (
    "ambient_temp_c", "driver_temp_c", "led_temp_c", "voltage_v", "current_a",
    "power_w", "lumen_pct", "display_sync_ok", "sync_error_count",
)


class FeatureContractError(ValueError):
    pass


def parse_telemetry_topic(topic: str) -> tuple[str, str, str]:
    parts = topic.split("/")
    if len(parts) != 5 or parts[:2] != ["telemetry", "v1"]:
        raise FeatureContractError("Only telemetry/v1/{site}/{device_type}/{device_id} is supported")
    site_id, device_type, device_id = parts[2:]
    if not all(x and len(x) <= 64 and all(c.isalnum() or c in "_-" for c in x) for x in (site_id, device_type, device_id)):
        raise FeatureContractError("Invalid telemetry topic identity")
    if device_type not in {"light", "led_display"}:
        raise FeatureContractError("Unsupported device_type")
    return site_id, device_type, device_id


def build_registry_map(registry: dict[str, Any]) -> dict[tuple[str, str, str], dict[str, str]]:
    """Map MQTT topic aliases to the UUID identities in the staging registry.

    Topic segments deliberately use field_site/device_code (e.g. SITE_01 and
    LGT_NODE_001), while the canonical telemetry envelope uses UUID site_id,
    asset_id and device_id. These identifiers must be reconciled via registry,
    never compared as if they were the same value.
    """
    assets = registry.get("assets")
    if not isinstance(assets, list) or not assets:
        raise FeatureContractError("Staging registry must contain a non-empty assets list")
    result: dict[tuple[str, str, str], dict[str, str]] = {}
    for asset in assets:
        kind = asset.get("kind")
        device_type = "light" if kind == "lighting" else "led_display" if kind == "led" else None
        if device_type is None:
            raise FeatureContractError(f"Unsupported registry asset kind: {kind!r}")
        key = (str(asset.get("field_site", "")), device_type, str(asset.get("device_code", "")))
        values = {name: str(asset.get(name, "")) for name in ("tenant_id", "site_id", "asset_id", "device_id")}
        if not all(key) or not all(values.values()):
            raise FeatureContractError(f"Incomplete registry identity for asset: {asset.get('device_code')!r}")
        if key in result:
            raise FeatureContractError(f"Duplicate MQTT topic identity in registry: {key}")
        result[key] = values
    return result


def extract_ai_sample(
    topic: str,
    envelope: dict[str, Any],
    registry_map: dict[tuple[str, str, str], dict[str, str]] | None = None,
) -> tuple[dict[str, Any], dict[str, str]] | None:
    site_alias, device_type, device_alias = parse_telemetry_topic(topic)
    expected_type = "telemetry.lighting" if device_type == "light" else "telemetry.led"
    if envelope.get("schema_version") != 1 or envelope.get("message_type") != expected_type:
        raise FeatureContractError(f"Expected schema_version=1 and message_type={expected_type}")
    if registry_map is None:
        # Test-only strict mode. Production always supplies the staging registry.
        if envelope.get("site_id") != site_alias or envelope.get("device_id") != device_alias:
            raise FeatureContractError("Topic identity does not match telemetry envelope")
    else:
        registry_identity = registry_map.get((site_alias, device_type, device_alias))
        if registry_identity is None:
            raise FeatureContractError("Topic identity is not registered in Staging registry")
        for field in ("tenant_id", "site_id", "asset_id", "device_id"):
            if str(envelope.get(field, "")) != registry_identity[field]:
                raise FeatureContractError(f"Telemetry {field} does not match Staging registry")
    metrics = envelope.get("metrics")
    if not isinstance(metrics, dict):
        raise FeatureContractError("metrics must be an object")
    features = metrics.get("ai_features_v1")
    if features is None:
        return None
    if not isinstance(features, dict) or features.get("contract_version") != "1.0.0":
        raise FeatureContractError("metrics.ai_features_v1 must use contract_version 1.0.0")
    missing = [name for name in REQUIRED_FEATURES if name not in features]
    if missing:
        raise FeatureContractError("Missing explicit AI fields: " + ", ".join(missing))
    if not isinstance(features["display_sync_ok"], bool):
        raise FeatureContractError("display_sync_ok must be boolean")
    sec = features["sync_error_count"]
    if isinstance(sec, bool) or not isinstance(sec, int) or sec < 0:
        raise FeatureContractError("sync_error_count must be a non-negative integer")
    sample: dict[str, Any] = {name: features[name] for name in REQUIRED_FEATURES}
    for name in REQUIRED_FEATURES:
        if name != "display_sync_ok" and name != "sync_error_count":
            value = sample[name]
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise FeatureContractError(f"{name} must be numeric")
    for name in ("current_baseline_a", "power_baseline_w"):
        if name in features:
            value = features[name]
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
                raise FeatureContractError(f"{name} must be a positive number")
            sample[name] = value
    sample["device_id"] = device_alias
    identity = {"site_id": site_alias, "device_type": device_type, "device_id": device_alias}
    return sample, identity


def derive_device_key(master: str, site_id: str, device_type: str, device_id: str) -> bytes:
    if not master:
        raise ValueError("SIGNING_SECRET_FILE is empty")
    identity = f"{site_id}/{device_type}/{device_id}".encode("utf-8")
    return hmac.new(master.encode("utf-8"), identity, hashlib.sha256).digest()


def verify_mqtt_message(secret: bytes, topic: str, payload: bytes, user_properties: list[tuple[str, str]]) -> str:
    props: dict[str, str] = {}
    for key, value in user_properties or []:
        if key in {"correlation_id", "ts_ms", "signature"}:
            if key in props:
                raise ValueError(f"Duplicate MQTT user property: {key}")
            props[key] = value
    if set(props) != {"correlation_id", "ts_ms", "signature"}:
        raise ValueError("Missing MQTT signing user properties")
    try:
        ts = int(props["ts_ms"])
    except ValueError as exc:
        raise ValueError("Invalid ts_ms") from exc
    now = int(time.time() * 1000)
    if abs(now - ts) > 60_000:
        raise ValueError("Telemetry timestamp is outside the 60-second replay window")
    canonical = b"\n".join([b"v1", topic.encode(), props["correlation_id"].encode(), str(ts).encode(), payload])
    expected = hmac.new(secret, canonical, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, props["signature"]):
        raise ValueError("Invalid telemetry HMAC signature")
    return props["correlation_id"]


def publish_properties(correlation_id: str, ts_ms: int, signature: str):
    from paho.mqtt.packettypes import PacketTypes
    from paho.mqtt.properties import Properties
    props = Properties(PacketTypes.PUBLISH)
    props.UserProperty = [
        ("correlation_id", correlation_id), ("ts_ms", str(ts_ms)), ("signature", signature)
    ]
    props.ContentType = "application/json"
    props.CorrelationData = correlation_id.encode("utf-8")
    return props


class AdapterState:
    def __init__(self):
        self.lock = threading.Lock()
        self.connected = False
        self.received = 0
        self.inferred = 0
        self.model_calls = 0
        self.historical = 0
        self.published = 0
        self.skipped_missing_features = 0
        self.rejected = 0
        self.errors = 0
        self.last_event = None
        self.last_error = None

    def update(self, **values):
        with self.lock:
            for key, value in values.items():
                setattr(self, key, value)

    def snapshot(self):
        with self.lock:
            return {"status": "ok" if self.connected else "degraded", "mqtt_connected": self.connected,
                    "messages_received": self.received, "inference_calls": self.inferred, "model_calls": self.model_calls,
                    "historical_samples": self.historical,
                    "alerts_published": self.published, "skipped_missing_features": self.skipped_missing_features,
                    "rejected_messages": self.rejected, "errors": self.errors,
                    "last_event": self.last_event, "last_error": self.last_error}


class HealthHandler(BaseHTTPRequestHandler):
    state: AdapterState | None = None
    def do_GET(self):
        if self.path != "/healthz":
            self.send_error(404)
            return
        data = self.state.snapshot() if self.state else {"status": "degraded"}
        body = json.dumps(data).encode()
        self.send_response(200 if data.get("status") == "ok" else 503)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, fmt, *args):
        LOG.info("health %s", fmt % args)


class TelemetryAdapter:
    def __init__(self):
        self.api_url = os.getenv("AI_API_URL", "http://ai-inference:8000/api/v1/ai/predict-anomaly")
        self.mqtt_host = os.getenv("MQTT_HOST", "mosquitto")
        self.mqtt_port = int(os.getenv("MQTT_PORT", "8883"))
        self.ca_file = os.getenv("MQTT_CA_FILE", "/run/pki/ca.crt")
        self.cert_file = os.getenv("MQTT_CERT_FILE", "/run/pki/client.crt")
        self.key_file = os.getenv("MQTT_KEY_FILE", "/run/pki/client.key")
        secret_path = Path(os.getenv("SIGNING_SECRET_FILE", "/run/secrets/signing"))
        self.master_secret = secret_path.read_text(encoding="utf-8").strip()
        registry_path = Path(os.getenv("STAGING_REGISTRY_FILE", "/run/config/registry.json"))
        registry_doc = json.loads(registry_path.read_text(encoding="utf-8"))
        self.registry_map = build_registry_map(registry_doc)
        from ingestion.adapters import TopicAdapter

        routes = [
            dict(asset, device_type="light" if asset["kind"] == "lighting" else "led_display")
            for asset in registry_doc["assets"]
        ]
        self.normalizer = TopicAdapter(routes, enforce=True)
        self.heartbeat_by_device = {
            (route["field_site"], route["device_type"], route["device_code"]): route.get("heartbeat_s", 10)
            for route in routes
        }
        self.history = {identity: DeviceHistory() for identity in self.registry_map}
        self.connected_since = None
        self.command_cache = {}
        self.publish_condition = threading.Condition()
        self.publish_results = {}
        self.queue_saturated = threading.Event()
        self.state = AdapterState()
        self.queue: queue.Queue = queue.Queue(maxsize=int(os.getenv("ADAPTER_QUEUE_SIZE", "1000")))
        self.seen = OrderedDict()
        self.client = None
        self._halt = threading.Event()

    def start(self):
        import paho.mqtt.client as mqtt
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="pccom-ai-telemetry-adapter", protocol=mqtt.MQTTv5, manual_ack=True)
        self.client.tls_set(ca_certs=self.ca_file, certfile=self.cert_file, keyfile=self.key_file, tls_version=ssl.PROTOCOL_TLS_CLIENT)
        self.client.on_connect = self.on_connect
        self.client.on_disconnect = self.on_disconnect
        self.client.on_message = self.on_message
        self.client.on_subscribe = self.on_subscribe
        self.client.on_publish = self.on_publish
        self.client.reconnect_delay_set(1, 30)
        from paho.mqtt.packettypes import PacketTypes
        from paho.mqtt.properties import Properties
        connect_properties = Properties(PacketTypes.CONNECT)
        connect_properties.SessionExpiryInterval = 86400
        connect_properties.ReceiveMaximum = min(self.queue.maxsize, 65535)
        self.client.connect_async(self.mqtt_host, self.mqtt_port, keepalive=45,
                                  clean_start=False, properties=connect_properties)
        self.client.loop_start()
        self._start_health_server()
        try:
            self._consume()
        finally:
            self._halt.set()
            self.client.disconnect()
            self.client.loop_stop()

    def _start_health_server(self):
        HealthHandler.state = self.state
        port = int(os.getenv("ADAPTER_HEALTH_PORT", "8081"))
        server = ThreadingHTTPServer(("0.0.0.0", port), HealthHandler)
        threading.Thread(target=server.serve_forever, name="adapter-health", daemon=True).start()

    def on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            self.state.update(connected=False, last_error=f"MQTT connect failed: {reason_code}")
            return
        client.subscribe("telemetry/v1/+/+/+", qos=1)

    def on_subscribe(self, client, userdata, mid, reason_codes, properties):
        if any(code.is_failure for code in reason_codes):
            self.state.update(connected=False, last_error="MQTT telemetry subscription was rejected")
            return
        self.connected_since = time.monotonic()
        self.state.update(connected=True, last_error=None)
        LOG.info("Subscribed telemetry/v1/+/+/+ on %s:%s", self.mqtt_host, self.mqtt_port)

    def on_publish(self, client, userdata, mid, reason_code, properties):
        with self.publish_condition:
            self.publish_results[mid] = reason_code
            self.publish_condition.notify_all()

    def on_disconnect(self, client, userdata, disconnect_flags, reason_code, properties):
        self.connected_since = None
        self.state.update(connected=False, last_error=f"MQTT disconnected: {reason_code}")

    def on_message(self, client, userdata, message):
        if message.retain:
            client.ack(message.mid, message.qos)
            return
        try:
            self.queue.put_nowait(message)
        except queue.Full:
            self.state.update(errors=self.state.errors + 1, last_error="Adapter queue full; source message left unacknowledged")
            LOG.error("Adapter queue full; message not acknowledged topic=%s", message.topic)
            self.queue_saturated.set()

    def _post_prediction(self, sample):
        request = Request(self.api_url, data=json.dumps({"batch": [sample]}, allow_nan=False).encode(),
                          headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urlopen(request, timeout=20) as response:
                data = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            if exc.code == 422:
                raise FeatureContractError(f"AI rejected input: {detail}") from exc
            raise RuntimeError(f"AI API HTTP {exc.code}: {detail}") from exc
        except URLError as exc:
            raise RuntimeError(f"AI API unavailable: {exc}") from exc
        if not data.get("success") or data.get("total_samples") != 1 or len(data.get("results", [])) != 1:
            raise RuntimeError("AI API returned an invalid response envelope")
        result = data["results"][0]
        if result.get("taxonomy") != TAXONOMY or result.get("device_id") != sample["device_id"]:
            raise RuntimeError("AI API returned an unexpected taxonomy or device")
        return result

    def _command_for(self, key):
        from staging_api.db import connection

        cached = self.command_cache.get(key)
        now = time.monotonic()
        if cached and now - cached[0] < 1:
            return cached[1]
        asset = self.registry_map[key]
        identifiers = (asset["tenant_id"], asset["site_id"], asset["asset_id"])
        with connection(dicts=True) as conn:
            command = conn.execute("""
                SELECT command_id,brightness,state,ack_at,expires_at
                FROM lighting.ai_command_context
                WHERE tenant_id=%s AND site_id=%s AND asset_id=%s
                ORDER BY created_at DESC, command_id DESC LIMIT 1
            """, identifiers).fetchone()
        self.command_cache[key] = (now, command)
        return command

    def _predict_and_alert(self, key, history, sample, event):
        result = self._post_prediction(sample)
        self.state.update(inferred=self.state.inferred + 1,
                          model_calls=self.state.model_calls + int(result.get("model_features_used", False)))
        code = result.get("fault_code")
        if code not in FAULTS:
            history.active_fault = None
            return
        if code != history.active_fault:
            identity = dict(zip(("site_id", "device_type", "device_id"), key))
            self._publish_alert(identity, result, event)
            history.active_fault = code

    def _publish_alert(self, identity, result, source_envelope):
        import paho.mqtt.client as mqtt
        from paho.mqtt.packettypes import PacketTypes
        from paho.mqtt.properties import Properties
        code = result.get("fault_code")
        if code not in FAULTS:
            return False
        site, dtype, device = identity["site_id"], identity["device_type"], identity["device_id"]
        topic = f"alerts/v1/{site}/{dtype}/{device}"
        ts_ms = int(time.time() * 1000)
        source_id = str(source_envelope.get("message_id", ""))
        # Stable correlation ID means QoS-1 duplicate deliveries cannot create duplicate DB rows.
        cid = str(uuid.uuid5(uuid.NAMESPACE_URL, f"pccom-ai:{source_id}:{code}"))
        message = "; ".join(result.get("reasons") or [result.get("fault_name", code)])
        payload_obj = {
            "schema_version": "1.0.0", "taxonomy": TAXONOMY,
            "alert_code": code, "severity": SEVERITY[code],
            "message": message[:500], "device_id": device, "ts_ms": ts_ms,
            "source_message_id": source_id, "source_time": source_envelope.get("source_time"),
            "fault_name": result.get("fault_name"), "anomaly_score": result.get("anomaly_score"),
            "reasons": result.get("reasons") or [], "source": "ai-inference-w6"
        }
        payload = json.dumps(payload_obj, ensure_ascii=False, separators=(",", ":"))
        key = derive_device_key(self.master_secret, site, dtype, device)
        canonical = b"\n".join([b"v1", topic.encode(), cid.encode(), str(ts_ms).encode(), payload.encode()])
        signature = hmac.new(key, canonical, hashlib.sha256).hexdigest()
        props = Properties(PacketTypes.PUBLISH)
        props.UserProperty = [("correlation_id", cid), ("ts_ms", str(ts_ms)), ("signature", signature)]
        props.ContentType = "application/json"
        props.CorrelationData = cid.encode()
        with self.publish_condition:
            info = self.client.publish(topic, payload, qos=1, retain=False, properties=props)
            if info.rc != mqtt.MQTT_ERR_SUCCESS:
                raise RuntimeError(f"AI alert could not be queued: {topic}")
            arrived = self.publish_condition.wait_for(lambda: info.mid in self.publish_results, timeout=8)
            if not arrived or self.publish_results.pop(info.mid).is_failure:
                raise RuntimeError(f"Broker did not accept AI alert: {topic}")
        self.state.update(published=self.state.published + 1)
        LOG.warning("AI_ALERT_TX code=%s device=%s topic=%s source_message_id=%s", code, device, topic, source_id)
        return True

    def _process(self, message):
        from ingestion.adapters import iso_time

        received = datetime.now(timezone.utc)
        self.state.update(received=self.state.received + 1, last_event=received.isoformat())
        try:
            key = parse_telemetry_topic(message.topic)
            if key not in self.registry_map:
                raise FeatureContractError("Telemetry topic is not registered")
            raw = bytes(message.payload)
            user_props = getattr(message.properties, "UserProperty", []) or []
            cid = verify_mqtt_message(derive_device_key(self.master_secret, *key), message.topic, raw, user_props)
            dedup_key = (*key, cid)
            if dedup_key not in self.seen:
                envelope = json.loads(raw.decode("utf-8"))
                normalized, _ = self.normalizer.normalize(message.topic, envelope, received)
                if type(normalized.get("schema_version")) is not int or normalized["schema_version"] != 1:
                    raise FeatureContractError("Expected canonical telemetry schema_version=1")
                if not isinstance(normalized.get("metrics"), dict) or not normalized.get("message_id"):
                    raise FeatureContractError("Missing telemetry metrics or message_id")
                if not isinstance(normalized.get("source_time"), str):
                    raise FeatureContractError("Missing canonical source_time")
                uuid.UUID(str(normalized["message_id"]))
                timestamp = iso_time(normalized["source_time"])
                age = (received - timestamp).total_seconds()
                if age < -5:
                    raise FeatureContractError("Telemetry source_time is in the future")
                history = self.history[key]
                if history.source_time is None or timestamp > history.source_time:
                    live = age <= 60
                    command = self._command_for(key) if live else None
                    features = None
                    if live:
                        try:
                            features = extract_ai_sample(message.topic, normalized, self.registry_map)
                        except FeatureContractError as exc:
                            LOG.warning("Optional model vector skipped topic=%s reason=%s", message.topic, exc)
                    observation = history.observe(
                        timestamp=timestamp, metrics=normalized["metrics"], kind=key[1],
                        heartbeat_s=self.heartbeat_by_device[key], command=command)
                    if live:
                        history.last_contact = time.monotonic()
                        history.last_message_id = str(normalized["message_id"])
                        sample = dict(taxonomy=TAXONOMY, device_id=key[2], **observation)
                        if features:
                            sample["model_features"] = features[0]
                        else:
                            self.state.update(skipped_missing_features=self.state.skipped_missing_features + 1)
                        self._predict_and_alert(key, history, sample, normalized)
                    else:
                        self.state.update(historical=self.state.historical + 1)
                self.seen[dedup_key] = time.monotonic()
                while len(self.seen) > 20000:
                    self.seen.popitem(last=False)
            self.client.ack(message.mid, message.qos)
        except (ValueError, OverflowError) as exc:
            self.state.update(rejected=self.state.rejected + 1, last_error=str(exc))
            LOG.warning("AI telemetry rejected topic=%s reason=%s", message.topic, exc)
            self.client.ack(message.mid, message.qos)
        except Exception as exc:
            self.state.update(errors=self.state.errors + 1, last_error=str(exc))
            LOG.exception("AI telemetry processing failed topic=%s; leaving delivery unacknowledged", message.topic)
            raise

    def _check_silence(self, now):
        connected_since = self.connected_since
        if connected_since is None:
            return
        for key, history in self.history.items():
            silence = history.silence(now, connected_since)
            if history.active_fault == "F04" or silence <= OFFLINE_SECONDS:
                continue
            event = {"message_id": history.last_message_id, "source_time": datetime.now(timezone.utc).isoformat()}
            sample = {"taxonomy": TAXONOMY, "device_id": key[2], "telemetry_silence_seconds": silence}
            self._predict_and_alert(key, history, sample, event)

    def _consume(self):
        next_watchdog = 0.0
        while not self._halt.is_set():
            if self.queue_saturated.is_set():
                raise RuntimeError("Restarting MQTT session to recover unacknowledged telemetry")
            now = time.monotonic()
            if now >= next_watchdog:
                self._check_silence(now)
                next_watchdog = now + 1
            try:
                message = self.queue.get(timeout=1)
            except queue.Empty:
                continue
            try:
                self._process(message)
            finally:
                self.queue.task_done()


def main():
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s %(message)s")
    TelemetryAdapter().start()


if __name__ == "__main__":
    main()
