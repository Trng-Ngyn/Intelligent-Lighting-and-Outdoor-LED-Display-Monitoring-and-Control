"""Cloud-side Adaptive Lighting controller for W6 vehicle sensor events.

Position in the flow::

    ESP32 --alerts/v1/...--> Mosquitto 8883 --(this service)--> commands/v1/.../dim

The controller verifies the HMAC-SHA256 signature produced by the firmware
(reusing ``iot_protocol.signing``), applies a small, explicit occupancy policy,
and publishes a signed DIM command using the same envelope the Staging
dispatcher already uses. It never logs payloads, PEM files, master secrets or
device keys.

Policy (configurable through environment variables):

* ``VEHICLE_ENTER`` -> ``ADAPTIVE_ENTER_BRIGHTNESS`` (default 100 %)
* ``VEHICLE_EXIT``  -> ``ADAPTIVE_EXIT_BRIGHTNESS``  (default 0 %)

Only messages whose signature verifies against the per-device key derived from
``SIGNING_SECRET`` are acted on. Non-vehicle alerts and replayed messages are
ignored. Repeated identical decisions are suppressed per device so an alert
storm cannot spam the command topic.
"""

from __future__ import annotations

import json
import logging
import os
import queue
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional
from uuid import uuid4

import paho.mqtt.client as mqtt
from paho.mqtt.packettypes import PacketTypes
from paho.mqtt.properties import Properties

from iot_protocol.headers import build_headers, verify_envelope
from iot_protocol.signing import ReplayGuard, derive_device_key

LOG = logging.getLogger("adaptive")

COMMAND_TEMPLATE = "commands/v1/{site}/{device_type}/{device_id}/dim"
# Deterministic system actor; the command payload only needs a stable UUID.
ADAPTIVE_ACTOR_ID = "00000000-0000-4000-8000-0000000000ad"
DEFAULT_TTL_SECONDS = 60


@dataclass(frozen=True)
class Decision:
    """One occupancy-driven dimming decision."""

    site: str
    device_type: str
    device_id: str
    alert_code: str
    brightness: int
    event_seq: Optional[int]
    occupancy: bool


def decide_brightness(
    alert_code: str, enter_brightness: int, exit_brightness: int
) -> Optional[int]:
    """Return the target brightness for a vehicle alert, or None if unrelated."""
    if alert_code == "VEHICLE_ENTER":
        return enter_brightness
    if alert_code == "VEHICLE_EXIT":
        return exit_brightness
    return None


def parse_alert_topic(topic: str) -> Optional[tuple[str, str, str]]:
    """Split ``alerts/v1/{site}/{type}/{id}``; None when malformed."""
    parts = topic.split("/")
    if len(parts) != 5 or parts[0] != "alerts" or parts[1] != "v1":
        return None
    return parts[2], parts[3], parts[4]


def build_dim_command(
    device_key: bytes,
    site: str,
    device_type: str,
    device_id: str,
    brightness: int,
    *,
    ttl_seconds: int = DEFAULT_TTL_SECONDS,
    now_ms: Optional[int] = None,
    correlation_id: Optional[str] = None,
) -> tuple[str, bytes, Properties, str]:
    """Build the signed DIM command tuple ``(topic, payload, props, cid)``.

    Mirrors ``staging_api.dispatcher.command_packet`` for southbound devices so
    the existing ingest/command envelope rules keep working.
    """
    if not 0 <= brightness <= 100:
        raise ValueError("brightness must be within 0..100")
    timestamp = int(now_ms) if now_ms is not None else int(time.time() * 1000)
    topic = COMMAND_TEMPLATE.format(
        site=site, device_type=device_type, device_id=device_id
    )
    cid = correlation_id or str(uuid4())
    body = {
        "command_id": cid,
        "actor": ADAPTIVE_ACTOR_ID,
        "action": "DIM",
        "requested_value": int(brightness),
        "expires_at": int(timestamp / 1000) + int(ttl_seconds),
        "source": "ADAPTIVE_LIGHTING",
    }
    encoded = json.dumps(
        body, separators=(",", ":"), sort_keys=True
    ).encode("utf-8")

    headers, cid, timestamp = build_headers(
        device_key, topic, encoded, correlation_id=cid, ts_ms=timestamp
    )
    props = Properties(PacketTypes.PUBLISH)
    props.UserProperty = list(headers.items())
    props.ContentType = "application/json"
    props.MessageExpiryInterval = int(ttl_seconds)
    props.CorrelationData = cid.encode("ascii")
    return topic, encoded, props, cid


class AdaptiveController:
    """MQTT client that turns verified vehicle alerts into DIM commands."""

    def __init__(
        self,
        *,
        master_secret: str,
        enter_brightness: int = 100,
        exit_brightness: int = 0,
        ttl_seconds: int = DEFAULT_TTL_SECONDS,
        client: Optional[mqtt.Client] = None,
    ) -> None:
        if not master_secret:
            raise ValueError("master secret is empty")
        self.master_secret = master_secret
        self.enter_brightness = int(enter_brightness)
        self.exit_brightness = int(exit_brightness)
        self.ttl_seconds = int(ttl_seconds)
        self._guards: dict[tuple[str, str, str], ReplayGuard] = {}
        self._last_brightness: dict[tuple[str, str, str], int] = {}
        self._lock = threading.Lock()
        self._work: Optional[queue.Queue] = None
        self.decisions = 0
        self.rejected = 0
        self.client = client

    def _guard(self, key: tuple[str, str, str]) -> ReplayGuard:
        with self._lock:
            guard = self._guards.get(key)
            if guard is None:
                guard = ReplayGuard()
                self._guards[key] = guard
            return guard

    def handle_message(
        self, topic: str, payload: bytes, user_properties: Iterable[tuple[str, str]]
    ) -> Optional[Decision]:
        """Validate one alert; return a Decision when a command was published."""
        identity = parse_alert_topic(topic)
        if identity is None:
            LOG.warning("ignored alert on unexpected topic")
            return None
        site, device_type, device_id = identity
        key_id = (site, device_type, device_id)
        try:
            device_key = derive_device_key(
                self.master_secret, site, device_type, device_id
            )
            verify_envelope(
                device_key,
                topic,
                payload,
                user_properties,
                replay_guard=self._guard(key_id),
            )
            document = json.loads(payload.decode("utf-8"))
        except Exception as exc:  # noqa: BLE001 - reject anything unverifiable
            self.rejected += 1
            LOG.warning("rejected alert (%s)", type(exc).__name__)
            return None

        alert_code = document.get("alert_code")
        brightness = decide_brightness(
            str(alert_code), self.enter_brightness, self.exit_brightness
        )
        if brightness is None:
            return None
        sensors = document.get("sensors")
        occupancy = bool(sensors.get("occupancy")) if isinstance(sensors, dict) else False
        event_seq = document.get("event_seq")
        if not isinstance(event_seq, int) or isinstance(event_seq, bool):
            event_seq = None

        with self._lock:
            if self._last_brightness.get(key_id) == brightness:
                LOG.info(
                    "adaptive %s %s/%s already at %d%%; no new command",
                    alert_code, site, device_id, brightness,
                )
                return None
            self._last_brightness[key_id] = brightness

        command_topic, encoded, props, cid = build_dim_command(
            device_key,
            site,
            device_type,
            device_id,
            brightness,
            ttl_seconds=self.ttl_seconds,
        )
        if self.client is not None:
            info = self.client.publish(
                command_topic, encoded, qos=1, retain=False, properties=props
            )
            info.wait_for_publish(timeout=5)
            if not info.is_published():
                # Roll back the suppression so the next alert retries the command.
                with self._lock:
                    self._last_brightness.pop(key_id, None)
                LOG.error("adaptive DIM publish not acknowledged for %s", device_id)
                return None

        self.decisions += 1
        LOG.info(
            "adaptive %s %s/%s -> DIM %d%% event_seq=%s",
            alert_code, site, device_id, brightness, event_seq,
        )
        return Decision(
            site=site,
            device_type=device_type,
            device_id=device_id,
            alert_code=str(alert_code),
            brightness=brightness,
            event_seq=event_seq,
            occupancy=occupancy,
        )

    def on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            LOG.error("adaptive MQTT connect failed: %s", reason_code)
            return
        client.subscribe("alerts/v1/+/+/+", qos=1)
        LOG.info("adaptive controller subscribed to alerts/v1/+/+/+")

    def on_message(self, client, userdata, message):
        props = getattr(message.properties, "UserProperty", None) or []
        if self._work is not None:
            # Never run the decision/publish path inside the network loop: it
            # calls wait_for_publish(), which needs the same loop to process the
            # PUBACK and would otherwise deadlock until timeout.
            try:
                self._work.put_nowait(
                    (message.topic, bytes(message.payload), list(props))
                )
            except queue.Full:
                LOG.warning("adaptive work queue full; dropping one alert")
            return
        self.handle_message(message.topic, message.payload, props)

    def _worker(self) -> None:
        assert self._work is not None
        while True:
            topic, payload, props = self._work.get()
            try:
                self.handle_message(topic, payload, props)
            except Exception:  # noqa: BLE001 - a bad alert must not kill the worker
                LOG.exception("adaptive worker failed on one message")
            finally:
                self._work.task_done()


def _read_secret() -> str:
    path = os.getenv("SIGNING_SECRET_FILE")
    if path:
        return Path(path).read_text(encoding="utf-8").strip()
    return os.getenv("PCCOM_SIGNING_SECRET", "")


def _build_client() -> mqtt.Client:
    client = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,
        client_id="pccom-adaptive",
        protocol=mqtt.MQTTv5,
    )
    client.tls_set(
        ca_certs=os.environ["MQTT_CA"],
        certfile=os.environ["MQTT_CERT"],
        keyfile=os.environ["MQTT_KEY"],
    )
    client.reconnect_delay_set(1, 30)
    return client


def main() -> int:
    logging.basicConfig(
        level=os.getenv("ADAPTIVE_LOG_LEVEL", "INFO"),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    controller = AdaptiveController(
        master_secret=_read_secret(),
        enter_brightness=int(os.getenv("ADAPTIVE_ENTER_BRIGHTNESS", "100")),
        exit_brightness=int(os.getenv("ADAPTIVE_EXIT_BRIGHTNESS", "0")),
        ttl_seconds=int(os.getenv("ADAPTIVE_TTL_SECONDS", str(DEFAULT_TTL_SECONDS))),
    )
    client = _build_client()
    controller.client = client
    controller._work = queue.Queue(maxsize=1000)
    threading.Thread(
        target=controller._worker, name="adaptive-worker", daemon=True
    ).start()
    client.on_connect = controller.on_connect
    client.on_message = controller.on_message
    client.connect(
        os.getenv("MQTT_HOST", "mosquitto"),
        int(os.getenv("MQTT_PORT", "8883")),
    )
    LOG.info("adaptive controller connected; policy enter=%d%% exit=%d%%",
             controller.enter_brightness, controller.exit_brightness)
    client.loop_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
