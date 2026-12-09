"""Temporal context for AT 06, kept per registered device."""

from dataclasses import dataclass
from datetime import datetime
from math import isfinite

OFFLINE_SECONDS = 180
DIMMING_TOLERANCE_PCT = 2


def measurement(metrics, name, unit):
    item = metrics.get(name)
    if isinstance(item, dict) and item.get("quality") == "measured" and item.get("unit") == unit:
        return item.get("value")
    return None


def number(metrics, name, unit, minimum, maximum):
    value = measurement(metrics, name, unit)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if isfinite(value) and minimum <= value <= maximum:
            return value
    return None


@dataclass
class DeviceHistory:
    source_time: datetime | None = None
    hot_since: datetime | None = None
    brightness: float | None = None
    command_id: str | None = None
    last_contact: float | None = None
    last_message_id: str | None = None
    active_fault: str | None = None

    def observe(self, *, timestamp, metrics, kind, heartbeat_s, command):
        temperature = number(metrics, "temperature_c", "°C", -80, 250)
        reported_field = "dimming_pct" if kind == "light" else "brightness_pct"
        brightness = number(metrics, reported_field, "%", 0, 100)
        relay = measurement(metrics, "is_on", "1")
        gap = (timestamp - self.source_time).total_seconds() if self.source_time else None
        continuous = gap is not None and 0 < gap <= min(heartbeat_s * 2, OFFLINE_SECONDS)

        if temperature is None or temperature <= 75:
            self.hot_since = None
        elif self.hot_since is None or not continuous:
            self.hot_since = timestamp

        requested = None
        command_id = None
        stuck = False
        if command and command["state"] in {"acknowledged", "executed", "verified"}:
            requested = command["brightness"]
            acknowledged = command["ack_at"]
            if (command["state"] != "verified" and acknowledged is not None
                    and acknowledged < timestamp <= command["expires_at"]):
                command_id = str(command["command_id"])
                stuck = (
                    continuous and command_id == self.command_id
                    and brightness is not None and self.brightness is not None
                    and (timestamp - acknowledged).total_seconds() >= max(5, heartbeat_s)
                    and abs(brightness - requested) > DIMMING_TOLERANCE_PCT
                    and abs(brightness - self.brightness) <= DIMMING_TOLERANCE_PCT
                )

        self.source_time = timestamp
        self.brightness = brightness
        self.command_id = command_id
        return {
            "voltage_v": number(metrics, "voltage_v", "V", 0, 1000),
            "current_a": number(metrics, "current_a", "A", 0, 10000),
            "relay_on": relay if isinstance(relay, bool) else None,
            "requested_brightness_pct": requested,
            "dimming_stuck": stuck,
            "operating_temperature_c": temperature,
            "overheat_seconds": (timestamp - self.hot_since).total_seconds() if self.hot_since else 0,
        }

    def silence(self, now, connected_since):
        if self.last_contact is None:
            return 0
        return now - max(self.last_contact, connected_since)
