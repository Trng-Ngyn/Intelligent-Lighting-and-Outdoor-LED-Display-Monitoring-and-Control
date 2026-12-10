"""Durable command outbox with MQTT v5 mTLS, command ACKs and telemetry readback."""

import json
import logging
import os
import queue
import threading
import time
from datetime import datetime, timezone
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import paho.mqtt.client as mqtt
from iot_protocol.headers import build_headers, verify_envelope
from iot_protocol.mqtt5 import make_publish_properties
from iot_protocol.northbound_payload import build_envelope, derive_gateway_key
from iot_protocol.signing import derive_device_key

from .db import connection, secret

LOG = logging.getLogger(__name__)

TERMINAL_COMMAND_STATES = {"verified", "rejected", "expired", "failed"}
ACTIVE_COMMAND_STATES = {"queued", "sent", "acknowledged", "executed"}
ACCEPTED_RESULT_STATES = {"executed", "rejected", "expired", "failed", "acknowledged"}


def _reason_code_failed(code):
    """Handle Paho ReasonCode objects and integer return codes."""
    failed = getattr(code, "is_failure", None)
    if failed is not None:
        return bool(failed() if callable(failed) else failed)
    try:
        return int(code) >= 0x80
    except (TypeError, ValueError):
        return False


def result_topic_for_row(row):
    """Return the exact result topic paired with an outbox command."""
    mode = row["command_mode"]
    if mode == "legacy":
        return f"pccom/lighting/{row['field_site']}/{row['device_code']}/result"
    if mode == "northbound":
        return f"pccom/v1/{row['tenant_code']}/{row['cloud_site']}/{row['gateway_code']}/ack"
    return (
        f"commands/v1/{row['field_site']}/{row['device_type']}/"
        f"{row['device_code']}/dim/result"
    )


def command_packet(row, signing_secret):
    """Build a signed MQTT command packet for the configured device/gateway mode."""
    cid = str(row["command_id"])
    field, dtype, code = row["field_site"], row["device_type"], row["device_code"]
    mode = row["command_mode"]

    action = row.get("action") or "DIM"
    if action == "SWITCH":
        switch_on = row.get("switch_on")
        if switch_on is None:
            raise ValueError(f"SWITCH command is missing switch_on command_id={cid}")
        # The northbound contract uses set_power; the southbound virtual/edge
        # device handler currently accepts SWITCH with a boolean requested_value.
        wire_action = "set_power" if mode == "northbound" else "SWITCH"
        requested_value = bool(switch_on)
    elif action == "DIM":
        wire_action = "DIM"
        requested_value = row["brightness"]
    else:
        raise ValueError(f"Unsupported command action={action!r} command_id={cid}")

    command_data = {
        "command_id": cid,
        "actor": str(row["user_id"]),
        "action": wire_action,
        "requested_value": requested_value,
        "expires_at": int(row["expires_at"].timestamp()),
    }

    if mode == "legacy":
        topic = f"pccom/lighting/{field}/{code}/command"
        payload = command_data
        key = derive_device_key(signing_secret, field, dtype, code)
    elif mode == "northbound":
        topic = f"pccom/v1/{row['tenant_code']}/{row['cloud_site']}/{row['gateway_code']}/command"
        payload = build_envelope(
            tenant_id=row["tenant_code"],
            site_id=row["cloud_site"],
            gateway_id=row["gateway_code"],
            source_site_id=field,
            device_type=dtype,
            device_id=code,
            category="command",
            data=command_data,
        )
        payload["correlation_id"] = cid
        key = derive_gateway_key(
            signing_secret, row["tenant_code"], row["cloud_site"], row["gateway_code"]
        )
    else:  # southbound device topic; both DIM and SWITCH use the existing command topic.
        topic = f"commands/v1/{field}/{dtype}/{code}/dim"
        payload = command_data
        key = derive_device_key(signing_secret, field, dtype, code)

    encoded = json.dumps(payload, separators=(",", ":"))
    headers, _, _ = build_headers(key, topic, encoded, correlation_id=cid)
    remaining = int((row["expires_at"] - datetime.now(timezone.utc)).total_seconds())
    props = make_publish_properties(
        headers,
        message_expiry_interval=max(1, remaining),
        correlation_data=cid.encode("utf-8"),
    )
    return topic, encoded, props



class Dispatcher:
    """MQTT subscriber/outbox worker. ACK processing is isolated from schedule/telemetry work."""

    def __init__(self):
        self.connected = threading.Event()
        self.subscriptions_ready = threading.Event()
        self.halt = threading.Event()
        self.wakeup = threading.Event()
        self.client = None
        self.thread = None
        self.results = queue.Queue(maxsize=1000)
        self._last_schedule_check = 0.0
        self._client_id = os.getenv("MQTT_CLIENT_ID", "pccom-web-gateway")
        self._subscription_lock = threading.Lock()
        self._pending_subscriptions = {}
        self._exact_result_topics = set()

    def wake(self):
        self.wakeup.set()

    def start(self):
        if self.thread and self.thread.is_alive():
            LOG.warning("Dispatcher start ignored: worker thread is already running")
            return

        self.halt.clear()
        self.connected.clear()
        self.subscriptions_ready.clear()
        self.client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id=self._client_id,
            protocol=mqtt.MQTTv5,
        )
        self.client.tls_set(
            ca_certs=os.environ["MQTT_CA"],
            certfile=os.environ["MQTT_CERT"],
            keyfile=os.environ["MQTT_KEY"],
        )
        self.client.on_connect = self.on_connect
        self.client.on_disconnect = self.on_disconnect
        self.client.on_subscribe = self.on_subscribe
        self.client.on_message = self.on_message
        self.client.reconnect_delay_set(1, 30)

        host = os.getenv("MQTT_HOST", "mosquitto")
        port = int(os.getenv("MQTT_PORT", "8883"))
        LOG.warning("Dispatcher starting MQTT client_id=%s broker=%s:%s", self._client_id, host, port)
        self.client.connect_async(host, port, keepalive=30)
        self.client.loop_start()

        self.thread = threading.Thread(target=self.run, name="command-outbox", daemon=True)
        self.thread.start()
        LOG.warning("Dispatcher worker started")

    def stop(self):
        self.halt.set()
        self.wakeup.set()
        if self.thread:
            self.thread.join(timeout=10)
        if self.client:
            try:
                self.client.disconnect()
            finally:
                self.client.loop_stop()
        self.connected.clear()
        self.subscriptions_ready.clear()
        self._fail_pending_subscriptions("dispatcher stopped")
        LOG.warning("Dispatcher stopped")

    def _fail_pending_subscriptions(self, reason):
        with self._subscription_lock:
            pending = list(self._pending_subscriptions.values())
            self._pending_subscriptions.clear()
            self._exact_result_topics.clear()
        for item in pending:
            item["error"] = reason
            item["event"].set()

    def on_connect(self, client, userdata, flags, reason_code, properties):
        if _reason_code_failed(reason_code):
            self.connected.clear()
            self.subscriptions_ready.clear()
            LOG.error("Dispatcher MQTT CONNACK rejected reason=%s", reason_code)
            return

        self.connected.set()
        self.subscriptions_ready.clear()
        with self._subscription_lock:
            self._exact_result_topics.clear()

        filters = [
            ("commands/v1/+/+/+/dim/result", 1),
            ("pccom/v1/+/+/+/ack", 1),
            ("pccom/lighting/+/+/result", 1),
        ]
        try:
            with self._subscription_lock:
                rc, mid = client.subscribe(filters)
                if rc != mqtt.MQTT_ERR_SUCCESS:
                    LOG.error("Dispatcher MQTT SUBSCRIBE request failed rc=%s", rc)
                else:
                    self._pending_subscriptions[mid] = {
                        "event": threading.Event(),
                        "kind": "wildcard",
                        "topic": None,
                        "reason_codes": None,
                        "error": None,
                    }
                    LOG.warning(
                        "Dispatcher MQTT connected client_id=%s; waiting for SUBACK mid=%s filters=%s",
                        self._client_id,
                        mid,
                        filters,
                    )
        except Exception:
            LOG.exception("Dispatcher could not request MQTT result subscriptions")
        self.wake()

    def on_disconnect(self, client, userdata, disconnect_flags, reason_code, properties):
        self.connected.clear()
        self.subscriptions_ready.clear()
        self._fail_pending_subscriptions("broker disconnected")
        LOG.warning("Dispatcher MQTT disconnected reason=%s", reason_code)

    def on_subscribe(self, client, userdata, mid, reason_code_list, properties):
        codes = list(reason_code_list or [])
        failures = [str(code) for code in codes if _reason_code_failed(code)]
        with self._subscription_lock:
            pending = self._pending_subscriptions.pop(mid, None)
            if pending:
                pending["reason_codes"] = codes
                if failures:
                    pending["error"] = ", ".join(failures)
                elif pending["kind"] == "wildcard":
                    self.subscriptions_ready.set()
                elif pending["kind"] == "exact":
                    self._exact_result_topics.add(pending["topic"])
                pending["event"].set()

        if failures:
            LOG.error("Dispatcher MQTT SUBACK denied mid=%s reason_codes=%s", mid, failures)
        else:
            LOG.warning("Dispatcher MQTT SUBACK accepted mid=%s reason_codes=%s", mid, codes)
        self.wake()

    def _ensure_result_subscription(self, topic):
        """Use broad subscriptions when granted; otherwise request an exact per-device filter."""
        if self.subscriptions_ready.is_set():
            return
        if topic in self._exact_result_topics:
            return
        if not self.connected.is_set() or self.client is None:
            raise RuntimeError("MQTT is not connected; cannot subscribe to command result topic")

        with self._subscription_lock:
            if self.subscriptions_ready.is_set() or topic in self._exact_result_topics:
                return
            rc, mid = self.client.subscribe(topic, qos=1)
            if rc != mqtt.MQTT_ERR_SUCCESS:
                raise RuntimeError(f"MQTT exact result SUBSCRIBE request failed rc={rc} topic={topic}")
            item = {
                "event": threading.Event(),
                "kind": "exact",
                "topic": topic,
                "reason_codes": None,
                "error": None,
            }
            self._pending_subscriptions[mid] = item

        if not item["event"].wait(timeout=3.0):
            raise RuntimeError(f"Timed out waiting for MQTT SUBACK topic={topic}")
        if item["error"]:
            raise RuntimeError(f"MQTT subscription denied topic={topic}: {item['error']}")
        LOG.warning("Dispatcher exact MQTT result subscription ready topic=%s", topic)

    def on_message(self, client, userdata, message):
        if message.retain:
            LOG.warning("Dispatcher ignored retained MQTT result topic=%s", message.topic)
            return
        if len(message.payload) > 16384:
            LOG.warning(
                "Dispatcher ignored oversized MQTT result topic=%s bytes=%s",
                message.topic,
                len(message.payload),
            )
            return
        LOG.warning("Dispatcher received MQTT result topic=%s bytes=%s", message.topic, len(message.payload))
        try:
            self.results.put_nowait(message)
            self.wake()
        except queue.Full:
            LOG.error("Dispatcher result queue full; ACK dropped topic=%s", message.topic)

    def apply_result(self, message):
        """Validate one MQTT result and commit its state against the correlated command."""
        try:
            raw = json.loads(message.payload.decode("utf-8"))
            if not isinstance(raw, dict):
                LOG.warning("ACK ignored: JSON root is not an object topic=%s", message.topic)
                return

            data = raw.get("data") if isinstance(raw.get("data"), dict) else raw
            properties = getattr(message, "properties", None)
            correlation_data = getattr(properties, "CorrelationData", None) if properties else None
            if isinstance(correlation_data, bytes):
                correlation_data = correlation_data.decode("utf-8", errors="strict")

            cid_value = (
                data.get("command_id")
                or raw.get("command_id")
                or raw.get("correlation_id")
                or correlation_data
            )
            if cid_value is None:
                LOG.warning("ACK ignored: missing command_id/correlation_id topic=%s", message.topic)
                return
            try:
                cid = UUID(str(cid_value))
            except (ValueError, TypeError, AttributeError):
                LOG.warning("ACK ignored: invalid command_id=%r topic=%s", cid_value, message.topic)
                return

            with connection(dicts=True) as conn, conn.transaction():
                row = conn.execute(
                    """
                    SELECT c.*, b.field_site, b.device_type, b.device_code, b.command_mode,
                           b.tenant_code, b.cloud_site, b.gateway_code
                    FROM lighting.staging_commands AS c
                    JOIN lighting.ingestion_bindings AS b
                      USING (tenant_id, site_id, asset_id)
                    WHERE c.command_id = %s
                    FOR UPDATE OF c
                    """,
                    (cid,),
                ).fetchone()

                if not row:
                    LOG.warning("ACK ignored: command/binding not found command_id=%s topic=%s", cid, message.topic)
                    return
                if row["state"] in TERMINAL_COMMAND_STATES:
                    LOG.warning(
                        "ACK ignored: command already terminal command_id=%s state=%s",
                        cid,
                        row["state"],
                    )
                    return
                if row["state"] not in ACTIVE_COMMAND_STATES:
                    LOG.warning("ACK ignored: unsupported current state command_id=%s state=%s", cid, row["state"])
                    return

                mode = row["command_mode"]
                expected_topic = result_topic_for_row(row)
                if message.topic != expected_topic:
                    LOG.warning(
                        "ACK ignored: topic mismatch command_id=%s received=%s expected=%s",
                        cid,
                        message.topic,
                        expected_topic,
                    )
                    return

                if mode != "legacy":
                    if mode == "northbound":
                        key = derive_gateway_key(
                            secret("SIGNING_SECRET"),
                            row["tenant_code"],
                            row["cloud_site"],
                            row["gateway_code"],
                        )
                    else:
                        key = derive_device_key(
                            secret("SIGNING_SECRET"),
                            row["field_site"],
                            row["device_type"],
                            row["device_code"],
                        )
                    user_properties = getattr(properties, "UserProperty", []) if properties else []
                    header_cid, _, _ = verify_envelope(
                        key, message.topic, message.payload, user_properties or []
                    )
                    if str(header_cid) != str(cid):
                        LOG.warning(
                            "ACK ignored: signed correlation mismatch command_id=%s signed=%s",
                            cid,
                            header_cid,
                        )
                        return

                state = str(data.get("status", "")).strip().lower()
                if state in {"success", "ok", "completed"}:
                    state = "executed"
                if state not in ACCEPTED_RESULT_STATES:
                    LOG.warning(
                        "ACK ignored: unsupported result status command_id=%s status=%r",
                        cid,
                        data.get("status"),
                    )
                    return

                reason = str(data.get("reason") or data.get("message") or "")[:500]
                update = conn.execute(
                    """
                    UPDATE lighting.staging_commands
                    SET state = %s,
                        ack_at = clock_timestamp(),
                        result = %s,
                        reason = %s,
                        updated_at = clock_timestamp()
                    WHERE command_id = %s
                      AND state IN ('queued', 'sent', 'acknowledged', 'executed')
                    """,
                    (state, json.dumps(data, separators=(",", ":")), reason, cid),
                )
                if update.rowcount == 1:
                    LOG.warning("ACK persisted command_id=%s state=%s", cid, state)
                else:
                    LOG.error("ACK matched command but DB update affected %s rows command_id=%s", update.rowcount, cid)

        except Exception:
            LOG.exception("ACK processing failed topic=%s", getattr(message, "topic", "<unknown>"))

    def process_schedules(self, conn):
        """Queue dimming commands for enabled schedules whose local time has arrived."""
        now_mono = time.monotonic()
        if now_mono - self._last_schedule_check < 10.0:
            return

        schedules = conn.execute(
            """
            SELECT s.schedule_id, s.tenant_id, s.site_id, s.asset_id, s.cron_time,
                   s.days_of_week, s.brightness, s.timezone, s.created_by, s.last_triggered_key
            FROM lighting.staging_schedules AS s
            JOIN lighting.assets AS a USING (tenant_id, site_id, asset_id)
            WHERE s.enabled = TRUE AND a.retired_at IS NULL
            """
        ).fetchall()
        self._last_schedule_check = now_mono

        now_utc = datetime.now(timezone.utc)
        for sch in schedules:
            try:
                tz = ZoneInfo(sch["timezone"] or "Asia/Ho_Chi_Minh")
            except Exception:
                LOG.warning(
                    "Invalid schedule timezone=%r; using Asia/Ho_Chi_Minh",
                    sch["timezone"],
                )
                tz = ZoneInfo("Asia/Ho_Chi_Minh")

            local_now = now_utc.astimezone(tz)
            dow = (local_now.weekday() + 1) % 7
            hhmm = local_now.strftime("%H:%M")
            trigger_key = f"{local_now.strftime('%Y-%m-%d')} {hhmm}"
            if (
                dow in (sch["days_of_week"] or [])
                and hhmm == sch["cron_time"]
                and sch["last_triggered_key"] != trigger_key
            ):
                cid, batch_id = uuid4(), uuid4()
                conn.execute(
                    "UPDATE lighting.staging_schedules SET last_triggered_key=%s WHERE schedule_id=%s",
                    (trigger_key, sch["schedule_id"]),
                )
                conn.execute(
                    """
                    INSERT INTO lighting.staging_commands
                      (command_id, batch_id, tenant_id, site_id, asset_id, user_id, brightness, expires_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, clock_timestamp() + interval '60 seconds')
                    """,
                    (
                        cid,
                        batch_id,
                        sch["tenant_id"],
                        sch["site_id"],
                        sch["asset_id"],
                        sch["created_by"],
                        sch["brightness"],
                    ),
                )
                LOG.info("Queued scheduled command_id=%s schedule_id=%s", cid, sch["schedule_id"])

    def reconcile_telemetry(self, conn):
        """Mark commands verified only when a newer synced measured value matches."""
        conn.execute(
            """
            UPDATE lighting.staging_commands AS c
            SET state = 'verified',
                verified_at = t.received_time,
                updated_at = clock_timestamp(),
                reason = 'Matched a newer synced measured telemetry report'
            FROM lighting.telemetry_lighting AS t
            WHERE c.tenant_id = t.tenant_id
              AND c.site_id = t.site_id
              AND c.asset_id = t.asset_id
              AND c.action = 'DIM'
              AND c.state IN ('sent', 'acknowledged', 'executed')
              AND c.sent_at IS NOT NULL
              AND t.received_time >= c.sent_at
              AND t.source_time >= c.sent_at
              AND t.received_time <= c.expires_at
              AND t.source_time <= c.expires_at
              AND t.clock_quality = 'synced'
              AND t.details->'metrics'->'dimming_pct'->>'quality' = 'measured'
              AND CASE
                    WHEN (t.details->'metrics'->'dimming_pct'->>'value') ~ '^-?[0-9]+(\\.[0-9]+)?$'
                    THEN (t.details->'metrics'->'dimming_pct'->>'value')::numeric
                    ELSE NULL
                  END = c.brightness
              AND NOT EXISTS (
                  SELECT 1
                  FROM lighting.staging_commands AS newer
                  WHERE newer.asset_id = c.asset_id
                    AND newer.tenant_id = c.tenant_id
                    AND newer.created_at > c.created_at
                    AND newer.sent_at IS NOT NULL
                    AND newer.sent_at <= t.source_time
              )
            """
        )

    def expire_commands(self, conn):
        conn.execute(
            """
            UPDATE lighting.staging_commands
            SET state = 'expired',
                reason = 'No matching telemetry before deadline',
                updated_at = clock_timestamp()
            WHERE state IN ('queued', 'sent', 'acknowledged', 'executed')
              AND expires_at < clock_timestamp()
              AND NOT (action = 'SWITCH' AND state = 'executed')
            """
        )

    def dispatch_queued(self, conn):
        """Subscribe for the matching ACK before publishing each command."""
        if not self.connected.is_set() or self.client is None:
            return

        rows = conn.execute(
            """
            SELECT c.*, b.field_site, b.device_type, b.device_code, b.command_mode,
                   b.tenant_code, b.cloud_site, b.gateway_code
            FROM lighting.staging_commands AS c
            JOIN lighting.ingestion_bindings AS b USING (tenant_id, site_id, asset_id)
            WHERE c.state = 'queued'
              AND c.expires_at > clock_timestamp()
            ORDER BY c.created_at
            LIMIT 50
            FOR UPDATE OF c SKIP LOCKED
            """
        ).fetchall()
        if not rows:
            return

        signing_secret = secret("SIGNING_SECRET")
        for row in rows:
            result_topic = result_topic_for_row(row)
            self._ensure_result_subscription(result_topic)

            started = time.perf_counter()
            topic, payload, props = command_packet(row, signing_secret)
            info = self.client.publish(topic, payload, qos=1, retain=False, properties=props)
            if info.rc != mqtt.MQTT_ERR_SUCCESS:
                raise RuntimeError(
                    f"MQTT publish request failed rc={info.rc} command_id={row['command_id']}"
                )
            info.wait_for_publish(timeout=5)
            if not info.is_published():
                raise RuntimeError(
                    f"MQTT PUBACK not received for command_id={row['command_id']}; outbox remains queued"
                )

            elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
            updated = conn.execute(
                """
                UPDATE lighting.staging_commands
                SET state = 'sent',
                    sent_at = clock_timestamp(),
                    attempts = attempts + 1,
                    updated_at = clock_timestamp()
                WHERE command_id = %s AND state = 'queued'
                """,
                (row["command_id"],),
            )
            if updated.rowcount != 1:
                raise RuntimeError(f"Could not mark command sent command_id={row['command_id']}")
            LOG.warning(
                "Published command_id=%s topic=%s broker_puback_ms=%.2f result_subscription=%s",
                row["command_id"],
                topic,
                elapsed_ms,
                result_topic,
            )

    def tick(self):
        # ACK queue is drained first and independently from all periodic DB work.
        for _ in range(1000):
            try:
                message = self.results.get_nowait()
            except queue.Empty:
                break
            try:
                self.apply_result(message)
            finally:
                try:
                    self.results.task_done()
                except ValueError:
                    pass

        try:
            with connection(dicts=True) as conn, conn.transaction():
                self.process_schedules(conn)
        except Exception:
            LOG.exception("Schedule processing failed; ACK and outbox processing will continue")

        try:
            with connection(dicts=True) as conn, conn.transaction():
                self.reconcile_telemetry(conn)
                self.expire_commands(conn)
        except Exception:
            LOG.exception("Telemetry/expiry reconciliation failed; outbox processing will continue")

        if not self.connected.is_set():
            return

        with connection(dicts=True) as conn, conn.transaction():
            self.dispatch_queued(conn)

    def run(self):
        while not self.halt.is_set():
            self.wakeup.clear()
            try:
                self.tick()
                wait_seconds = 0.2
            except Exception:
                LOG.exception("Command outbox cycle failed; retrying")
                wait_seconds = 1.0
            if not self.halt.is_set():
                self.wakeup.wait(wait_seconds)
