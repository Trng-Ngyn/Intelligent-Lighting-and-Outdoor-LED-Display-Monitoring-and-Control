"""Durable command outbox with mTLS and telemetry readback confirmation."""

import json
import logging
import os
import queue
import threading
from datetime import datetime, timezone
import time
from uuid import UUID

from psycopg.types.json import Jsonb

import paho.mqtt.client as mqtt
from paho.mqtt.packettypes import PacketTypes
from paho.mqtt.properties import Properties
from iot_protocol.headers import build_headers, verify_envelope
from iot_protocol.mqtt5 import make_publish_properties
from iot_protocol.northbound_payload import build_envelope, derive_gateway_key
from iot_protocol.signing import derive_device_key
from iot_protocol.topics import parse_topic

from .db import connection, secret

LOG = logging.getLogger(__name__)


def command_packet(row, signing_secret):
    cid = str(row["command_id"])
    payload = {"command_id": cid, "actor": str(row["user_id"]), "action": "DIM",
               "requested_value": row["brightness"], "expires_at": int(row["expires_at"].timestamp())}
    field, dtype, code = row["field_site"], row["device_type"], row["device_code"]
    mode = row["command_mode"]
    if mode == "legacy":
        topic = "pccom/lighting/" + field + "/" + code + "/command"
        key = derive_device_key(signing_secret, field, dtype, code)
    elif mode == "northbound":
        topic = "pccom/v1/" + row["tenant_code"] + "/" + row["cloud_site"] + "/" + row["gateway_code"] + "/command"
        payload = build_envelope(
            tenant_id=row["tenant_code"], site_id=row["cloud_site"], gateway_id=row["gateway_code"],
            source_site_id=field, device_type=dtype, device_id=code, category="command", data=payload,
        )
        payload["correlation_id"] = cid
        key = derive_gateway_key(signing_secret, row["tenant_code"], row["cloud_site"], row["gateway_code"])
    else:
        topic = "commands/v1/" + field + "/" + dtype + "/" + code + "/dim"
        key = derive_device_key(signing_secret, field, dtype, code)
    encoded = json.dumps(payload, separators=(",", ":"))
    headers, _, _ = build_headers(key, topic, encoded, correlation_id=cid)
    props = make_publish_properties(headers, message_expiry_interval=max(
        1, int((row["expires_at"] - datetime.now(timezone.utc)).total_seconds())),
        correlation_data=cid.encode())
    return topic, encoded, props


class Dispatcher:
    def __init__(self):
        self.connected = threading.Event()
        self.halt = threading.Event()
        self.client = None
        self.thread = None
        self.results = queue.Queue(maxsize=1000)
        self.ai_alerts = queue.Queue(maxsize=1000)

    def start(self):
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="pccom-web-gateway", protocol=mqtt.MQTTv5, manual_ack=True)
        self.client.tls_set(ca_certs=os.environ["MQTT_CA"], certfile=os.environ["MQTT_CERT"], keyfile=os.environ["MQTT_KEY"])
        self.client.on_connect = self.on_connect
        self.client.on_disconnect = lambda *args: self.connected.clear()
        self.client.on_message = self.on_message
        self.client.reconnect_delay_set(1, 30)
        connect_properties = Properties(PacketTypes.CONNECT)
        connect_properties.SessionExpiryInterval = 86400
        connect_properties.ReceiveMaximum = 1000
        self.client.connect_async(os.getenv("MQTT_HOST", "mosquitto"),
                                  int(os.getenv("MQTT_PORT", "8883")),
                                  clean_start=False, properties=connect_properties)
        self.client.loop_start()
        self.thread = threading.Thread(target=self.run, name="command-outbox", daemon=True)
        self.thread.start()

    def stop(self):
        self.halt.set()
        if self.thread:
            self.thread.join(timeout=10)
        if self.client:
            self.client.disconnect()
            self.client.loop_stop()

    def on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            return
        client.subscribe([("commands/v1/+/+/+/dim/result", 1), ("pccom/v1/+/+/+/ack", 1),
                          ("pccom/lighting/+/+/result", 1), ("alerts/v1/+/+/+", 1)])
        self.connected.set()

    def on_message(self, client, userdata, message):
        # The MQTT network thread must keep consuming PUBACKs while a batch of
        # commands is being published. A database UPDATE here can wait on the
        # outbox transaction and deadlock that same transaction's next PUBACK.
        if message.retain or len(message.payload) > 16384:
            if message.qos > 0:
                client.ack(message.mid, message.qos)
            return
        target = self.ai_alerts if message.topic.startswith("alerts/v1/") else self.results
        try:
            target.put_nowait(message)
        except queue.Full:
            LOG.warning("MQTT inbound queue full; topic=%s", message.topic)

    def apply_result(self, message):
        """Return True when an inbound result was safely handled or discarded."""
        try:
            raw = json.loads(message.payload)
            data = raw.get("data", raw)
            cid = data.get("command_id", raw.get("correlation_id"))
            with connection(dicts=True) as conn:
                row = conn.execute("""
                    SELECT c.*,b.field_site,b.device_type,b.device_code,b.command_mode,
                           b.tenant_code,b.cloud_site,b.gateway_code
                    FROM lighting.staging_commands c JOIN lighting.ingestion_bindings b
                    USING (tenant_id,site_id,asset_id) WHERE command_id=%s
                """, (cid,)).fetchone()
                if not row or row["state"] in ("verified", "rejected", "expired", "failed"):
                    return True
                mode = row["command_mode"]
                expected = ("commands/v1/" + row["field_site"] + "/" + row["device_type"] + "/" + row["device_code"] + "/dim/result")
                key = derive_device_key(secret("SIGNING_SECRET"), row["field_site"], row["device_type"], row["device_code"])
                if mode == "legacy":
                    expected = "pccom/lighting/" + row["field_site"] + "/" + row["device_code"] + "/result"
                elif mode == "northbound":
                    expected = "pccom/v1/" + row["tenant_code"] + "/" + row["cloud_site"] + "/" + row["gateway_code"] + "/ack"
                    key = derive_gateway_key(secret("SIGNING_SECRET"), row["tenant_code"], row["cloud_site"], row["gateway_code"])
                if message.topic != expected:
                    return True
                if mode != "legacy":
                    header_cid, _, _ = verify_envelope(key, message.topic, message.payload, getattr(message.properties, "UserProperty", []))
                    if header_cid != str(row["command_id"]):
                        return True
                state = str(data.get("status", "")).lower()
                if state not in ("executed", "rejected", "expired", "failed", "acknowledged"):
                    return True
                conn.execute("""
                    UPDATE lighting.staging_commands SET state=%s,ack_at=clock_timestamp(),
                      result=%s,reason=%s,updated_at=clock_timestamp()
                    WHERE command_id=%s AND state IN ('queued','sent','acknowledged','executed')
                """, (state, json.dumps(data), str(data.get("reason", ""))[:500], cid))
            return True
        except ValueError:
            LOG.warning("Invalid command result dropped topic=%s", getattr(message, "topic", "?"))
            return True
        except Exception:
            LOG.exception("Command result storage failed; will retry topic=%s", getattr(message, "topic", "?"))
            return False

    def apply_ai_alert(self, message):
        """Verify signed F01-F04 alerts; return True only after safe handling."""
        try:
            parsed = parse_topic(message.topic)
            if parsed.category != "alerts":
                return True
            key_id = (parsed.site_id, parsed.device_type, parsed.device_id)
            device_key = derive_device_key(secret("SIGNING_SECRET"), *key_id)
            correlation_id, ts_ms, _ = verify_envelope(
                device_key, message.topic, message.payload,
                getattr(message.properties, "UserProperty", []),
            )
            if abs(int(time.time() * 1000) - ts_ms) > 120_000:
                raise ValueError("AI alert timestamp outside the 120-second acceptance window")
            payload = json.loads(message.payload.decode("utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("AI alert payload must be an object")
            code = payload.get("alert_code")
            source_message_id = str(payload.get("source_message_id", ""))
            if payload.get("source") != "ai-inference-w6" or payload.get("taxonomy") != "at06-v1":
                return True
            if code not in {"F01", "F02", "F03", "F04"}:
                LOG.warning("Ignoring non-AI alert code=%s topic=%s", code, message.topic)
                return True
            if payload.get("device_id") != parsed.device_id or not source_message_id:
                LOG.warning("AI alert identity/source id mismatch topic=%s", message.topic)
                return True
            severity = payload.get("severity", "WARNING")
            if severity not in {"CRITICAL", "HIGH", "WARNING", "INFO"}:
                severity = "WARNING"
            message_text = str(payload.get("message", code))[:500]
            score = payload.get("anomaly_score")
            if score is not None:
                score = float(score)
            source_time = payload.get("source_time")
            with connection(dicts=True) as conn:
                binding = conn.execute(
                    "SELECT tenant_id,site_id,asset_id FROM lighting.ingestion_bindings "
                    "WHERE field_site=%s AND device_type=%s AND device_code=%s",
                    (parsed.site_id, parsed.device_type, parsed.device_id),
                ).fetchone()
                if binding is None:
                    LOG.warning("AI alert for unregistered asset topic=%s", message.topic)
                    return True
                conn.execute("""
                    INSERT INTO lighting.ai_alerts
                      (tenant_id,site_id,asset_id,source_message_id,correlation_id,fault_code,
                       severity,message,anomaly_score,reasons,source_time,details)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::timestamptz,%s)
                    ON CONFLICT (tenant_id,site_id,asset_id,source_message_id,fault_code) DO NOTHING
                """, (binding["tenant_id"], binding["site_id"], binding["asset_id"],
                      source_message_id, UUID(correlation_id), code, severity, message_text, score,
                      Jsonb(payload.get("reasons") or []), source_time, Jsonb(payload)))
            LOG.warning("AI_ALERT_STORED code=%s device=%s source_message_id=%s",
                        code, parsed.device_id, source_message_id)
            return True
        except ValueError as exc:
            LOG.warning("Invalid/replayed AI alert dropped topic=%s reason=%s", getattr(message, "topic", "?"), exc)
            return True
        except Exception:
            LOG.exception("AI alert persistence failed; will retry topic=%s", getattr(message, "topic", "?"))
            return False

    def tick(self):
        for _ in range(1000):
            try:
                message = self.results.get_nowait()
            except queue.Empty:
                break
            if self.apply_result(message):
                if message.qos > 0:
                    self.client.ack(message.mid, message.qos)
            else:
                self.results.put(message)
                break
        for _ in range(1000):
            try:
                message = self.ai_alerts.get_nowait()
            except queue.Empty:
                break
            if self.apply_ai_alert(message):
                if message.qos > 0:
                    self.client.ack(message.mid, message.qos)
            else:
                self.ai_alerts.put(message)
                break
        with connection(dicts=True) as conn, conn.transaction():
            # Readback only confirms what telemetry reports; is_demo stays visible.
            conn.execute("""
                UPDATE lighting.staging_commands c SET state='verified',verified_at=t.received_time,
                  updated_at=clock_timestamp(),reason='Matched a newer synced measured telemetry report'
                FROM lighting.telemetry_lighting t
                WHERE c.tenant_id=t.tenant_id AND c.site_id=t.site_id AND c.asset_id=t.asset_id
                  AND c.state IN ('sent','acknowledged','executed') AND c.sent_at IS NOT NULL
                  AND t.received_time>=c.sent_at AND t.source_time>=c.sent_at
                  AND t.received_time<=c.expires_at AND t.source_time<=c.expires_at
                  AND t.clock_quality='synced'
                  AND t.details->'metrics'->'dimming_pct'->>'quality'='measured'
                  AND (t.details->'metrics'->'dimming_pct'->>'value')::numeric=c.brightness
                  AND NOT EXISTS (
                    SELECT 1 FROM lighting.staging_commands newer
                    WHERE newer.asset_id=c.asset_id AND newer.tenant_id=c.tenant_id
                      AND newer.created_at>c.created_at AND newer.sent_at IS NOT NULL
                      AND newer.sent_at<=t.source_time)
            """)
            conn.execute("""
                UPDATE lighting.staging_commands SET state='expired',reason='No matching telemetry before deadline',
                    updated_at=clock_timestamp()
                WHERE state IN ('queued','sent','acknowledged','executed') AND expires_at<clock_timestamp()
            """)
            if not self.connected.is_set():
                return
            rows = conn.execute("""
                SELECT c.*,b.field_site,b.device_type,b.device_code,b.command_mode,
                       b.tenant_code,b.cloud_site,b.gateway_code
                FROM lighting.staging_commands c JOIN lighting.ingestion_bindings b
                USING (tenant_id,site_id,asset_id)
                WHERE c.state='queued' AND c.expires_at>clock_timestamp()
                ORDER BY c.created_at LIMIT 50 FOR UPDATE OF c SKIP LOCKED
            """).fetchall()
            for row in rows:
                topic, payload, props = command_packet(row, secret("SIGNING_SECRET"))
                info = self.client.publish(topic, payload, qos=1, retain=False, properties=props)
                info.wait_for_publish(timeout=5)
                if not info.is_published():
                    raise RuntimeError("Command publish not acknowledged; outbox stays queued")
                conn.execute("""
                    UPDATE lighting.staging_commands SET state='sent',sent_at=clock_timestamp(),
                       attempts=attempts+1,updated_at=clock_timestamp()
                    WHERE command_id=%s
                """, (row["command_id"],))

    def run(self):
        while not self.halt.is_set():
            try:
                self.tick()
            except Exception:
                LOG.exception("Command outbox retry")
            self.halt.wait(1)
