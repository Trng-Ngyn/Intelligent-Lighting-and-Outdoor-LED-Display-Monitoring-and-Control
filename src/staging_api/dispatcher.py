"""Durable MQTT 5 command outbox (Dimming, LED Manifests, Emergency Broadcasts) with mTLS and TTL automation."""

import json
import logging
import os
import queue
import threading
import time
from datetime import datetime
from uuid import UUID

import paho.mqtt.client as mqtt
from paho.mqtt.packettypes import PacketTypes
from paho.mqtt.properties import Properties

from iot_protocol.headers import verify_envelope
from iot_protocol.northbound_payload import derive_gateway_key
from iot_protocol.signing import derive_device_key
from iot_protocol.topics import (
    command_led_content_result_topic,
    command_led_content_result_wildcard,
    command_led_emergency_result_topic,
    command_led_emergency_result_wildcard,
    parse_topic,
)

from .audit import record_audit_event
from .db import Jsonb, connection, secret
from .domain import build_dim_command_packet, build_led_command_packet
from .emergency import sync_expired_emergencies
from .led_workflow import sync_expired_contents

LOG = logging.getLogger(__name__)


def command_packet(row, signing_secret):
    return build_dim_command_packet(row, signing_secret)


def led_command_packet(row, signing_secret):
    return build_led_command_packet(row, signing_secret)


class Dispatcher:
    def __init__(self):
        self.connected = threading.Event()
        self.halt = threading.Event()
        self.client = None
        self.thread = None
        self.results = queue.Queue(maxsize=1000)
        self.led_results = queue.Queue(maxsize=1000)
        self.ai_alerts = queue.Queue(maxsize=1000)

    def start(self):
        self.client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id="pccom-web-gateway",
            protocol=mqtt.MQTTv5,
            manual_ack=True,
        )
        self.client.tls_set(
            ca_certs=os.environ["MQTT_CA"],
            certfile=os.environ["MQTT_CERT"],
            keyfile=os.environ["MQTT_KEY"],
        )
        self.client.on_connect = self.on_connect
        self.client.on_disconnect = lambda *args: self.connected.clear()
        self.client.on_message = self.on_message
        self.client.reconnect_delay_set(1, 30)
        connect_properties = Properties(PacketTypes.CONNECT)
        connect_properties.SessionExpiryInterval = 86400
        connect_properties.ReceiveMaximum = 1000
        self.client.connect_async(
            os.getenv("MQTT_HOST", "mosquitto"),
            int(os.getenv("MQTT_PORT", "8883")),
            clean_start=False,
            properties=connect_properties,
        )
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
        client.subscribe([
            ("commands/v1/+/+/+/dim/result", 1),
            (command_led_content_result_wildcard(), 1),
            (command_led_emergency_result_wildcard(), 1),
            ("pccom/v1/+/+/+/ack", 1),
            ("pccom/lighting/+/+/result", 1),
            ("alerts/v1/+/+/+", 1),
        ])
        self.connected.set()

    def on_message(self, client, userdata, message):
        # The MQTT network thread must keep consuming PUBACKs while a batch of
        # commands is being published. A database UPDATE here can wait on the
        # outbox transaction and deadlock that same transaction's next PUBACK.
        if message.retain or len(message.payload) > 16384:
            if message.qos > 0:
                client.ack(message.mid, message.qos)
            return
        if message.topic.startswith("alerts/v1/"):
            target = self.ai_alerts
        elif message.topic.endswith("/content/result") or message.topic.endswith("/emergency/result"):
            target = self.led_results
        else:
            target = self.results
        try:
            target.put_nowait(message)
        except queue.Full:
            LOG.warning("MQTT inbound queue full; topic=%s", message.topic)

    def apply_result(self, message):
        """Return True when an inbound dimming result (or northbound LED ack) was safely handled or discarded."""
        try:
            raw = json.loads(message.payload)
            if not isinstance(raw, dict):
                raise ValueError("Command result payload must be a JSON object")
            data = raw.get("data", raw)
            if not isinstance(data, dict):
                raise ValueError("Command result data must be a JSON object")
            cid_raw = data.get("command_id", raw.get("correlation_id"))
            if not cid_raw:
                raise ValueError("Command result missing command_id/correlation_id")
            cid = str(UUID(str(cid_raw)))
            with connection(dicts=True) as conn, conn.transaction():
                row = conn.execute(
                    """
                    SELECT c.*,b.field_site,b.device_type,b.device_code,b.command_mode,
                           b.tenant_code,b.cloud_site,b.gateway_code
                    FROM lighting.staging_commands c JOIN lighting.ingestion_bindings b
                    USING (tenant_id,site_id,asset_id) WHERE command_id=%s
                    """,
                    (cid,),
                ).fetchone()
                if not row:
                    # Fallback: northbound gateway ACK could be for an LED command.
                    return self.apply_led_result(message)
                if row["state"] in ("verified", "rejected", "expired", "failed"):
                    return True
                mode = row["command_mode"]
                expected = "commands/v1/" + row["field_site"] + "/" + row["device_type"] + "/" + row["device_code"] + "/dim/result"
                key = derive_device_key(secret("SIGNING_SECRET"), row["field_site"], row["device_type"], row["device_code"])
                if mode == "legacy":
                    expected = "pccom/lighting/" + row["field_site"] + "/" + row["device_code"] + "/result"
                elif mode == "northbound":
                    expected = "pccom/v1/" + row["tenant_code"] + "/" + row["cloud_site"] + "/" + row["gateway_code"] + "/ack"
                    key = derive_gateway_key(secret("SIGNING_SECRET"), row["tenant_code"], row["cloud_site"], row["gateway_code"])
                if message.topic != expected:
                    return True
                if mode != "legacy":
                    header_cid, _, _ = verify_envelope(
                        key, message.topic, message.payload, getattr(message.properties, "UserProperty", [])
                    )
                    if header_cid != str(row["command_id"]):
                        return True
                state = str(data.get("status", "")).lower()
                if state not in ("executed", "rejected", "expired", "failed", "acknowledged"):
                    return True
                reason = str(data.get("reason", ""))[:500]
                updated_cmd = conn.execute(
                    """
                    UPDATE lighting.staging_commands SET state=%s,ack_at=clock_timestamp(),
                      result=%s,reason=%s,updated_at=clock_timestamp()
                    WHERE command_id=%s AND state IN ('queued','sent','acknowledged','executed')
                    RETURNING command_id
                    """,
                    (state, json.dumps(data), reason, cid),
                ).fetchone()
                if updated_cmd:
                    record_audit_event(
                        conn,
                        tenant_id=row["tenant_id"],
                        site_id=row["site_id"],
                        category="control",
                        action=f"LIGHTING_DIM_{state.upper()}",
                        actor_id=row["user_id"],
                        requested_by=row["user_id"],
                        executed_by=row["user_id"],
                        target=f"asset:{row['asset_id']}",
                        policy_outcome="denied" if state == "rejected" else "allowed",
                        final_state=state,
                        reason=reason or f"Device reported dimming command {state}",
                        correlation_id=row["command_id"],
                        details={
                            "command_id": str(row["command_id"]),
                            "device_code": row["device_code"],
                            "brightness_pct": row["brightness"],
                            "observed_value": data.get("observed_value"),
                            "approval_ref": str(row["approval_ref"]) if row.get("approval_ref") else None,
                        },
                    )
            return True
        except ValueError:
            LOG.warning("Invalid command result dropped topic=%s", getattr(message, "topic", "?"))
            return True
        except Exception:
            LOG.exception("Command result storage failed; will retry topic=%s", getattr(message, "topic", "?"))
            return False

    def apply_led_result(self, message):
        """Verify HMAC-signed LED content or emergency broadcast result and reconcile DB state."""
        try:
            raw = json.loads(message.payload)
            if not isinstance(raw, dict):
                raise ValueError("LED command result payload must be a JSON object")
            data = raw.get("data", raw)
            if not isinstance(data, dict):
                raise ValueError("LED command result data must be a JSON object")
            cid_raw = data.get("command_id", raw.get("correlation_id"))
            if not cid_raw:
                return True
            cid = str(UUID(str(cid_raw)))
            with connection(dicts=True) as conn, conn.transaction():
                row = conn.execute(
                    """
                    SELECT c.*, b.field_site, b.device_type, b.device_code, b.command_mode,
                           b.tenant_code, b.cloud_site, b.gateway_code
                    FROM lighting.led_commands c
                    JOIN lighting.ingestion_bindings b USING (tenant_id, site_id, asset_id)
                    WHERE c.command_id = %s
                    """,
                    (cid,),
                ).fetchone()
                if not row or row["state"] in ("verified", "rejected", "expired", "failed"):
                    return True
                is_emergency = row["command_type"] in ("emergency_override", "emergency_clear")
                if row["command_mode"] == "northbound":
                    expected = f"pccom/v1/{row['tenant_code']}/{row['cloud_site']}/{row['gateway_code']}/ack"
                    key = derive_gateway_key(secret("SIGNING_SECRET"), row["tenant_code"], row["cloud_site"], row["gateway_code"])
                elif is_emergency:
                    expected = command_led_emergency_result_topic(row["field_site"], row["device_code"])
                    key = derive_device_key(secret("SIGNING_SECRET"), row["field_site"], "led_display", row["device_code"])
                else:
                    expected = command_led_content_result_topic(row["field_site"], row["device_code"])
                    key = derive_device_key(secret("SIGNING_SECRET"), row["field_site"], "led_display", row["device_code"])

                if message.topic != expected:
                    return True
                header_cid, _, _ = verify_envelope(
                    key, message.topic, message.payload, getattr(message.properties, "UserProperty", [])
                )
                if header_cid != str(row["command_id"]):
                    return True

                raw_status = str(data.get("status", "")).lower()
                status_map = {
                    "acknowledged": "acknowledged",
                    "ready": "acknowledged",
                    "active": "executed",
                    "executed": "executed",
                    "verified": "verified",
                    "restored": "executed",
                    "rejected": "rejected",
                    "expired": "expired",
                    "failed": "failed",
                }
                cmd_state = status_map.get(raw_status)
                if not cmd_state:
                    return True

                reason = str(data.get("reason", ""))[:500]
                updated_led_cmd = conn.execute(
                    """
                    UPDATE lighting.led_commands
                    SET state=%s, ack_at=clock_timestamp(), result=%s, reason=%s, updated_at=clock_timestamp()
                    WHERE command_id=%s AND state IN ('queued','sent','acknowledged','executed')
                    RETURNING command_id
                    """,
                    (cmd_state, Jsonb(data), reason, cid),
                ).fetchone()
                if not updated_led_cmd:
                    return True

                # Propagate delivery state to LED publication or Emergency Broadcast target rows
                if row["command_type"] == "activate_manifest" and row["reference_id"]:
                    target_state = (
                        "active" if raw_status in ("active", "executed", "verified")
                        else ("ready" if raw_status in ("ready", "acknowledged") else "failed")
                    )
                    conn.execute(
                        """
                        UPDATE lighting.led_publication_targets
                        SET status=%s, message=%s, updated_at=clock_timestamp()
                        WHERE publication_id=%s AND asset_id=%s
                        """,
                        (target_state, reason or f"Player reported {raw_status}", row["reference_id"], row["asset_id"]),
                    )
                    statuses = {
                        r["status"]
                        for r in conn.execute(
                            "SELECT status FROM lighting.led_publication_targets WHERE publication_id=%s",
                            (row["reference_id"],),
                        ).fetchall()
                    }
                    if statuses == {"active"}:
                        pub_state = "active"
                    elif statuses <= {"ready", "active"}:
                        pub_state = "ready"
                    elif "failed" in statuses:
                        pub_state = "failed"
                    else:
                        pub_state = "distributing"
                    conn.execute(
                        """
                        UPDATE lighting.led_publications
                        SET status=%s, completed_at=CASE WHEN %s IN ('active','failed') THEN clock_timestamp() ELSE completed_at END
                        WHERE publication_id=%s AND status NOT IN ('revoked','expired')
                        """,
                        (pub_state, pub_state, row["reference_id"]),
                    )
                    if pub_state == "active":
                        conn.execute(
                            """
                            UPDATE lighting.led_contents c
                            SET status='active', updated_at=clock_timestamp()
                            FROM lighting.led_publications p
                            WHERE p.publication_id=%s AND c.content_id=p.content_id AND c.status='scheduled'
                            """,
                            (row["reference_id"],),
                        )
                    meta = conn.execute(
                        """
                        SELECT p.content_id, p.publisher_id, c.author_id, c.approved_by
                        FROM lighting.led_publications p
                        JOIN lighting.led_contents c USING (content_id)
                        WHERE p.publication_id = %s
                        """,
                        (row["reference_id"],),
                    ).fetchone()
                    record_audit_event(
                        conn,
                        tenant_id=row["tenant_id"],
                        site_id=row["site_id"],
                        category="publication",
                        action="CONTENT_DELIVERY_UPDATED",
                        actor_id=meta["publisher_id"] if meta else row["user_id"],
                        requested_by=meta["author_id"] if meta else row["user_id"],
                        approved_by=meta["approved_by"] if meta else None,
                        executed_by=meta["publisher_id"] if meta else row["user_id"],
                        target=f"content:{meta['content_id']}" if meta else f"asset:{row['asset_id']}",
                        policy_outcome="denied" if raw_status == "rejected" else "allowed",
                        final_state=target_state,
                        reason=reason or f"LED player reported {raw_status}",
                        correlation_id=row["command_id"],
                        details={
                            "command_id": str(row["command_id"]),
                            "publication_id": str(row["reference_id"]),
                            "asset_id": str(row["asset_id"]),
                            "device_code": row["device_code"],
                            "publication_status": pub_state,
                            "player_status": raw_status,
                        },
                    )
                elif row["command_type"] in ("revoke_manifest", "expire_manifest"):
                    payload_obj = row.get("payload") or {}
                    content_ref = payload_obj.get("content_id")
                    meta = (
                        conn.execute(
                            "SELECT content_id, author_id, approved_by FROM lighting.led_contents WHERE content_id = %s",
                            (UUID(str(content_ref)),),
                        ).fetchone()
                        if content_ref
                        else None
                    )
                    if row["command_type"] == "revoke_manifest" and row["reference_id"]:
                        conn.execute(
                            """
                            UPDATE lighting.led_publication_targets
                            SET message=%s, updated_at=clock_timestamp()
                            WHERE publication_id=%s AND asset_id=%s
                            """,
                            (reason or f"Player confirmed revoke ({raw_status})", row["reference_id"], row["asset_id"]),
                        )
                    record_audit_event(
                        conn,
                        tenant_id=row["tenant_id"],
                        site_id=row["site_id"],
                        category="publication",
                        action=(
                            "CONTENT_REVOKE_DELIVERY_UPDATED"
                            if row["command_type"] == "revoke_manifest"
                            else "CONTENT_EXPIRE_DELIVERY_UPDATED"
                        ),
                        actor_id=row["user_id"],
                        requested_by=meta["author_id"] if meta else row["user_id"],
                        approved_by=meta["approved_by"] if meta else None,
                        executed_by=row["user_id"],
                        target=f"content:{meta['content_id']}" if meta else f"asset:{row['asset_id']}",
                        policy_outcome="denied" if raw_status == "rejected" else "allowed",
                        final_state=cmd_state,
                        reason=reason or f"LED player reported {raw_status} for {row['command_type']}",
                        correlation_id=row["command_id"],
                        details={
                            "command_id": str(row["command_id"]),
                            "asset_id": str(row["asset_id"]),
                            "device_code": row["device_code"],
                            "player_status": raw_status,
                        },
                    )
                elif row["command_type"] == "emergency_override" and row["reference_id"]:
                    t_state = (
                        "active" if raw_status in ("active", "executed", "verified")
                        else ("acknowledged" if raw_status == "acknowledged" else "failed")
                    )
                    conn.execute(
                        """
                        UPDATE lighting.emergency_broadcast_targets
                        SET state=%s, ack_at=clock_timestamp(), reason=%s
                        WHERE broadcast_id=%s AND asset_id=%s AND state IN ('queued','sent','acknowledged')
                        """,
                        (t_state, reason or f"Player reported {raw_status}", row["reference_id"], row["asset_id"]),
                    )
                    emg_meta = conn.execute(
                        "SELECT requested_by, verified_by FROM lighting.emergency_broadcasts WHERE broadcast_id = %s",
                        (row["reference_id"],),
                    ).fetchone()
                    record_audit_event(
                        conn,
                        tenant_id=row["tenant_id"],
                        site_id=row["site_id"],
                        category="emergency",
                        action="EMERGENCY_DELIVERY_UPDATED",
                        actor_id=emg_meta["verified_by"] if emg_meta else row["user_id"],
                        requested_by=emg_meta["requested_by"] if emg_meta else row["user_id"],
                        approved_by=emg_meta["verified_by"] if emg_meta else row["user_id"],
                        executed_by=row["user_id"],
                        target=f"emergency:{row['reference_id']}",
                        policy_outcome="denied" if raw_status == "rejected" else "allowed",
                        final_state=t_state,
                        reason=reason or f"LED player reported emergency override {raw_status}",
                        correlation_id=row["command_id"],
                        details={
                            "command_id": str(row["command_id"]),
                            "asset_id": str(row["asset_id"]),
                            "device_code": row["device_code"],
                            "player_status": raw_status,
                        },
                    )
                elif row["command_type"] == "emergency_clear" and row["reference_id"]:
                    clear_failed = raw_status in ("failed", "rejected")
                    if clear_failed:
                        conn.execute(
                            """
                            UPDATE lighting.emergency_broadcast_targets
                            SET state='failed', reason=%s
                            WHERE broadcast_id=%s AND asset_id=%s
                            """,
                            (reason or f"Player reported emergency clear {raw_status}", row["reference_id"], row["asset_id"]),
                        )
                    else:
                        conn.execute(
                            """
                            UPDATE lighting.emergency_broadcast_targets
                            SET state='restored', restored_at=clock_timestamp(), reason=%s
                            WHERE broadcast_id=%s AND asset_id=%s
                            """,
                            (reason or "Player confirmed normal playlist restored", row["reference_id"], row["asset_id"]),
                        )
                    emg_meta = conn.execute(
                        "SELECT requested_by, verified_by FROM lighting.emergency_broadcasts WHERE broadcast_id = %s",
                        (row["reference_id"],),
                    ).fetchone()
                    record_audit_event(
                        conn,
                        tenant_id=row["tenant_id"],
                        site_id=row["site_id"],
                        category="emergency",
                        action="EMERGENCY_RESTORE_DELIVERY_UPDATED",
                        actor_id=row["user_id"],
                        requested_by=emg_meta["requested_by"] if emg_meta else row["user_id"],
                        approved_by=emg_meta["verified_by"] if emg_meta else row["user_id"],
                        executed_by=row["user_id"],
                        target=f"emergency:{row['reference_id']}",
                        policy_outcome="denied" if raw_status == "rejected" else "allowed",
                        final_state="restored" if raw_status not in ("failed", "rejected") else cmd_state,
                        reason=reason or "Player confirmed normal playlist restored",
                        correlation_id=row["command_id"],
                        details={
                            "command_id": str(row["command_id"]),
                            "asset_id": str(row["asset_id"]),
                            "device_code": row["device_code"],
                            "player_status": raw_status,
                        },
                    )
            return True
        except ValueError:
            LOG.warning("Invalid LED command result dropped topic=%s", getattr(message, "topic", "?"))
            return True
        except Exception:
            LOG.exception("LED result storage failed; will retry topic=%s", getattr(message, "topic", "?"))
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
                device_key,
                message.topic,
                message.payload,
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
            if source_time is not None:
                datetime.fromisoformat(str(source_time).replace("Z", "+00:00"))
            with connection(dicts=True) as conn:
                binding = conn.execute(
                    "SELECT tenant_id,site_id,asset_id FROM lighting.ingestion_bindings "
                    "WHERE field_site=%s AND device_type=%s AND device_code=%s",
                    (parsed.site_id, parsed.device_type, parsed.device_id),
                ).fetchone()
                if binding is None:
                    LOG.warning("AI alert for unregistered asset topic=%s", message.topic)
                    return True
                conn.execute(
                    """
                    INSERT INTO lighting.ai_alerts
                      (tenant_id,site_id,asset_id,source_message_id,correlation_id,fault_code,
                       severity,message,anomaly_score,reasons,source_time,details)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::timestamptz,%s)
                    ON CONFLICT (tenant_id,site_id,asset_id,source_message_id,fault_code) DO NOTHING
                    """,
                    (
                        binding["tenant_id"],
                        binding["site_id"],
                        binding["asset_id"],
                        source_message_id,
                        UUID(correlation_id),
                        code,
                        severity,
                        message_text,
                        score,
                        Jsonb(payload.get("reasons") or []),
                        source_time,
                        Jsonb(payload),
                    ),
                )
            LOG.warning(
                "AI_ALERT_STORED code=%s device=%s source_message_id=%s",
                code,
                parsed.device_id,
                source_message_id,
            )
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
                message = self.led_results.get_nowait()
            except queue.Empty:
                break
            if self.apply_led_result(message):
                if message.qos > 0:
                    self.client.ack(message.mid, message.qos)
            else:
                self.led_results.put(message)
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
            verified_cmds = conn.execute(
                """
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
                RETURNING c.command_id, c.tenant_id, c.site_id, c.asset_id, c.user_id, c.brightness, c.approval_ref
                """
            ).fetchall()
            for vc in verified_cmds:
                record_audit_event(
                    conn,
                    tenant_id=vc["tenant_id"],
                    site_id=vc["site_id"],
                    category="control",
                    action="LIGHTING_DIM_VERIFIED",
                    actor_id=vc["user_id"],
                    requested_by=vc["user_id"],
                    executed_by=vc["user_id"],
                    target=f"asset:{vc['asset_id']}",
                    policy_outcome="allowed",
                    final_state="verified",
                    reason="Matched a newer synced measured telemetry report",
                    correlation_id=vc["command_id"],
                    details={
                        "command_id": str(vc["command_id"]),
                        "brightness_pct": vc["brightness"],
                        "approval_ref": str(vc["approval_ref"]) if vc.get("approval_ref") else None,
                    },
                )
            expired_cmds = conn.execute(
                """
                UPDATE lighting.staging_commands SET state='expired',reason='No matching telemetry before deadline',
                    updated_at=clock_timestamp()
                WHERE state IN ('queued','sent','acknowledged','executed') AND expires_at<clock_timestamp()
                RETURNING command_id, tenant_id, site_id, asset_id, user_id, brightness
                """
            ).fetchall()
            for ec in expired_cmds:
                record_audit_event(
                    conn,
                    tenant_id=ec["tenant_id"],
                    site_id=ec["site_id"],
                    category="control",
                    action="LIGHTING_DIM_EXPIRED",
                    actor_id=ec["user_id"],
                    requested_by=ec["user_id"],
                    executed_by=ec["user_id"],
                    target=f"asset:{ec['asset_id']}",
                    policy_outcome="allowed",
                    final_state="expired",
                    reason="No matching telemetry before deadline",
                    correlation_id=ec["command_id"],
                    details={"command_id": str(ec["command_id"]), "brightness_pct": ec["brightness"]},
                )
            # Automated W7 LED Content expiry & Emergency Broadcast TTL expiry + restore to normal playlist.
            sync_expired_contents(conn)
            sync_expired_emergencies(conn)
            expired_led_cmds = conn.execute(
                """
                UPDATE lighting.led_commands SET state='expired', reason='LED command expired before acknowledgement',
                    updated_at=clock_timestamp()
                WHERE state IN ('queued','sent') AND expires_at < clock_timestamp()
                RETURNING command_id, tenant_id, site_id, asset_id, user_id, command_type, reference_id
                """
            ).fetchall()
            for elc in expired_led_cmds:
                is_emg = elc["command_type"] in ("emergency_override", "emergency_clear")
                record_audit_event(
                    conn,
                    tenant_id=elc["tenant_id"],
                    site_id=elc["site_id"],
                    category="emergency" if is_emg else "publication",
                    action="LED_COMMAND_EXPIRED",
                    actor_id=elc["user_id"],
                    requested_by=elc["user_id"],
                    executed_by=elc["user_id"],
                    target=f"asset:{elc['asset_id']}",
                    policy_outcome="allowed",
                    final_state="expired",
                    reason="LED command expired before acknowledgement",
                    correlation_id=elc["command_id"],
                    details={
                        "command_id": str(elc["command_id"]),
                        "command_type": elc["command_type"],
                        "reference_id": str(elc["reference_id"]) if elc["reference_id"] else None,
                    },
                )

            if not self.connected.is_set():
                return

            # 1. Dispatch queued Lighting Dimming commands over real mTLS MQTT 5
            rows = conn.execute(
                """
                SELECT c.*,b.field_site,b.device_type,b.device_code,b.command_mode,
                       b.tenant_code,b.cloud_site,b.gateway_code
                FROM lighting.staging_commands c JOIN lighting.ingestion_bindings b
                USING (tenant_id,site_id,asset_id)
                WHERE c.state='queued' AND c.expires_at>clock_timestamp()
                ORDER BY c.created_at LIMIT 50 FOR UPDATE OF c SKIP LOCKED
                """
            ).fetchall()
            for row in rows:
                topic, payload, props = command_packet(row, secret("SIGNING_SECRET"))
                sent_at = conn.execute("SELECT clock_timestamp() AS ts").fetchone()["ts"]
                info = self.client.publish(topic, payload, qos=1, retain=False, properties=props)
                info.wait_for_publish(timeout=5)
                if not info.is_published():
                    raise RuntimeError("Command publish not acknowledged; outbox stays queued")
                conn.execute(
                    """
                    UPDATE lighting.staging_commands SET state='sent',sent_at=%s,
                       attempts=attempts+1,updated_at=clock_timestamp()
                    WHERE command_id=%s
                    """,
                    (sent_at, row["command_id"]),
                )

            # 2. Dispatch queued LED commands (Emergency Broadcasts prioritized over scheduled playlists!)
            led_rows = conn.execute(
                """
                SELECT c.*, b.field_site, b.device_type, b.device_code, b.command_mode,
                       b.tenant_code, b.cloud_site, b.gateway_code
                FROM lighting.led_commands c
                JOIN lighting.ingestion_bindings b USING (tenant_id, site_id, asset_id)
                WHERE c.state='queued' AND c.expires_at > clock_timestamp()
                ORDER BY CASE c.priority WHEN 'emergency' THEN 0 WHEN 'approved_override' THEN 1 ELSE 2 END,
                         c.created_at
                LIMIT 50 FOR UPDATE OF c SKIP LOCKED
                """
            ).fetchall()
            for row in led_rows:
                topic, payload, props = led_command_packet(row, secret("SIGNING_SECRET"))
                sent_at = conn.execute("SELECT clock_timestamp() AS ts").fetchone()["ts"]
                info = self.client.publish(topic, payload, qos=1, retain=False, properties=props)
                info.wait_for_publish(timeout=5)
                if not info.is_published():
                    raise RuntimeError("LED command publish not acknowledged; outbox stays queued")
                conn.execute(
                    """
                    UPDATE lighting.led_commands SET state='sent', sent_at=%s,
                       attempts=attempts+1, updated_at=clock_timestamp()
                    WHERE command_id=%s
                    """,
                    (sent_at, row["command_id"]),
                )
                if row["command_type"] == "activate_manifest" and row["reference_id"]:
                    conn.execute(
                        """
                        UPDATE lighting.led_publication_targets
                        SET status='transferring', message='Signed manifest dispatched over MQTT 5',
                            updated_at=clock_timestamp()
                        WHERE publication_id=%s AND asset_id=%s AND status='pending'
                        """,
                        (row["reference_id"], row["asset_id"]),
                    )
                elif row["command_type"] == "emergency_override" and row["reference_id"]:
                    conn.execute(
                        """
                        UPDATE lighting.emergency_broadcast_targets
                        SET state='sent', sent_at=clock_timestamp(),
                            reason='Signed emergency override dispatched over MQTT 5'
                        WHERE broadcast_id=%s AND asset_id=%s AND state='queued'
                        """,
                        (row["reference_id"], row["asset_id"]),
                    )

    def run(self):
        while not self.halt.is_set():
            try:
                self.tick()
            except Exception:
                LOG.exception("Command outbox retry")
            self.halt.wait(1)
