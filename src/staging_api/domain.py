"""Pure domain logic, state machine rules, Pydantic contracts, and signed MQTT 5 packet builders.

Kept free of ORM/database/JWT drivers so both Staging services and offline CI unit tests
share one authoritative implementation of validation, state transitions, CTL 03 precedence,
and MQTT 5 command signing.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, Field, field_validator, model_validator

from iot_protocol.headers import build_headers
from iot_protocol.mqtt5 import make_publish_properties
from iot_protocol.northbound_payload import build_envelope, derive_gateway_key
from iot_protocol.signing import derive_device_key
from iot_protocol.topics import (
    command_led_content_result_topic,
    command_led_content_topic,
    command_led_emergency_result_topic,
    command_led_emergency_topic,
)

from .security_utils import validate_iana_timezone

ALLOWED_MEDIA_TYPES = frozenset({
    "video/mp4",
    "video/hevc",
    "video/webm",
    "image/png",
    "image/jpeg",
    "image/webp",
})
ALLOWED_URI_SCHEMES = ("https://", "http://", "s3://", "pccom://")
MAX_TOTAL_MEDIA_BYTES = 100 * 1024 * 1024  # 100 MiB (RFP Annex D)
MAX_WIDTH_PX = 3840
MAX_HEIGHT_PX = 2160
MALWARE_SUSPICIOUS_MARKERS = ("eicar", "infected", "malware", ".exe", ".bat", ".cmd", ".scr")

# Authoritative multi-tier LED Content state machine transitions
LED_STATE_TRANSITIONS: dict[str, frozenset[str]] = {
    "draft": frozenset({"review", "expired", "failed"}),
    "failed": frozenset({"draft", "expired"}),
    "review": frozenset({"approved", "draft", "expired"}),
    "approved": frozenset({"scheduled", "draft", "revoked", "expired"}),
    "scheduled": frozenset({"active", "revoked", "expired"}),
    "active": frozenset({"revoked", "expired"}),
    "expired": frozenset(),  # Annex C: expired content cannot reactivate
    "revoked": frozenset(),  # Terminal once revoked
}


def can_transition_content(current_state: str, next_state: str) -> bool:
    return next_state in LED_STATE_TRANSITIONS.get(current_state, frozenset())


def utc_dt(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def strip_str_before(value: Any) -> Any:
    return value.strip() if isinstance(value, str) else value


def blank_to_none_before(value: Any) -> Any:
    if isinstance(value, str):
        cleaned = value.strip()
        return cleaned if cleaned else None
    return value


class PlaylistItem(BaseModel):
    itemId: str = Field(default_factory=lambda: str(uuid4()), max_length=64)
    title: str = Field(min_length=1, max_length=200)
    mediaUri: str = Field(min_length=1, max_length=1024)
    mediaType: str = Field(min_length=1, max_length=80)
    sha256: str | None = Field(default=None, min_length=64, max_length=64)
    fileSizeBytes: int = Field(default=1048576, ge=1)
    widthPx: int = Field(default=1920, ge=1)
    heightPx: int = Field(default=1080, ge=1)
    durationSec: int = Field(default=15, ge=1, le=3600)
    transition: str = Field(default="cut", max_length=40)
    orderIndex: int = Field(default=0, ge=0)

    @field_validator("itemId", "title", "mediaUri", "mediaType", "transition", mode="before")
    @classmethod
    def _strip_required_strings(cls, value: Any) -> Any:
        return strip_str_before(value)

    @field_validator("sha256", mode="before")
    @classmethod
    def _normalize_optional_sha256(cls, value: Any) -> Any:
        return blank_to_none_before(value)


class ContentCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=2000)
    mediaUri: str | None = Field(default=None, min_length=1, max_length=1024)
    mediaType: str | None = Field(default=None, min_length=1, max_length=80)
    fileSizeBytes: int = Field(default=1048576, ge=1)
    widthPx: int = Field(default=1920, ge=1)
    heightPx: int = Field(default=1080, ge=1)
    durationSec: int = Field(default=15, ge=1, le=86400)
    playlistItems: list[PlaylistItem] = Field(default_factory=list, max_length=200)
    targetIds: list[UUID] = Field(min_length=1, max_length=200)
    startAt: datetime
    endAt: datetime
    timeZone: str = Field(default="Asia/Ho_Chi_Minh", min_length=1, max_length=80)
    brightnessPolicyId: str = Field(default="default-outdoor-cap", min_length=1, max_length=64)
    fallbackPolicyId: str = Field(default="default-safe-fallback", min_length=1, max_length=64)
    contentRightsReference: str | None = Field(default=None, max_length=256)
    malwareScanStatus: Literal["pending", "clean", "infected", "error"] = "pending"

    @field_validator("title", "timeZone", "brightnessPolicyId", "fallbackPolicyId", mode="before")
    @classmethod
    def _strip_required(cls, value: Any) -> Any:
        return strip_str_before(value)

    @field_validator("mediaUri", "mediaType", mode="before")
    @classmethod
    def _strip_media_fields(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("description", mode="before")
    @classmethod
    def _normalize_description(cls, value: Any) -> Any:
        return "" if value is None else value

    @field_validator("contentRightsReference", mode="before")
    @classmethod
    def _normalize_rights(cls, value: Any) -> Any:
        return blank_to_none_before(value)

    @model_validator(mode="after")
    def _resolve_primary_media(self):
        if self.mediaUri is None and self.playlistItems:
            self.mediaUri = self.playlistItems[0].mediaUri
        if self.mediaType is None and self.playlistItems:
            self.mediaType = self.playlistItems[0].mediaType
        if not self.mediaUri or not self.mediaUri.strip():
            raise ValueError("mediaUri là bắt buộc (hoặc phải có ít nhất 1 mục trong playlistItems)")
        if not self.mediaType or not self.mediaType.strip():
            raise ValueError("mediaType là bắt buộc (hoặc phải có ít nhất 1 mục trong playlistItems)")
        return self


class ContentUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    mediaUri: str | None = Field(default=None, min_length=1, max_length=1024)
    mediaType: str | None = Field(default=None, min_length=1, max_length=80)
    fileSizeBytes: int | None = Field(default=None, ge=1)
    widthPx: int | None = Field(default=None, ge=1)
    heightPx: int | None = Field(default=None, ge=1)
    durationSec: int | None = Field(default=None, ge=1, le=86400)
    playlistItems: list[PlaylistItem] | None = Field(default=None, max_length=200)
    targetIds: list[UUID] | None = Field(default=None, min_length=1, max_length=200)
    startAt: datetime | None = None
    endAt: datetime | None = None
    timeZone: str | None = Field(default=None, min_length=1, max_length=80)
    brightnessPolicyId: str | None = Field(default=None, min_length=1, max_length=64)
    fallbackPolicyId: str | None = Field(default=None, min_length=1, max_length=64)
    contentRightsReference: str | None = Field(default=None, max_length=256)
    malwareScanStatus: Literal["pending", "clean", "infected", "error"] | None = None

    @field_validator(
        "title", "mediaUri", "mediaType", "timeZone",
        "brightnessPolicyId", "fallbackPolicyId",
        mode="before",
    )
    @classmethod
    def _strip_optional_non_blank(cls, value: Any) -> Any:
        return strip_str_before(value)

    @field_validator("contentRightsReference", mode="before")
    @classmethod
    def _normalize_optional_rights(cls, value: Any) -> Any:
        return blank_to_none_before(value)


class EmergencyBroadcastPayload(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    message: str = Field(min_length=1, max_length=1000)
    severity: Literal["CRITICAL", "HIGH", "WARNING"] = "CRITICAL"
    authorityName: str = Field(min_length=2, max_length=160)
    reason: str = Field(min_length=5, max_length=1000)
    targetIds: list[UUID] = Field(min_length=1, max_length=200)
    ttlSeconds: int = Field(ge=5, le=86400)

    @field_validator("severity", mode="before")
    @classmethod
    def _normalize_severity(cls, value: Any) -> Any:
        return value.strip().upper() if isinstance(value, str) else value

    @field_validator("title", "message", "authorityName", "reason", mode="before")
    @classmethod
    def _strip_emergency_fields(cls, value: Any) -> Any:
        return strip_str_before(value)


class OpenApiLightingDimRequest(BaseModel):
    asset_id: UUID
    brightness_pct: float | None = Field(default=None, ge=0, le=100)
    brightness: int | None = Field(default=None, ge=0, le=100)
    priority: Literal["operator", "approved_override", "emergency"] = "operator"
    approval_ref: UUID | None = None
    expires_in_seconds: int = Field(default=60, ge=1, le=3600)
    policy_version: str = Field(default="v1.0", min_length=1, max_length=80)
    reason: str | None = Field(default=None, max_length=512)

    @field_validator("policy_version", mode="before")
    @classmethod
    def _strip_policy_version(cls, value: Any) -> Any:
        return strip_str_before(value)

    @field_validator("reason", mode="before")
    @classmethod
    def _normalize_reason(cls, value: Any) -> Any:
        return blank_to_none_before(value)

    @model_validator(mode="after")
    def validate_brightness_and_approval(self):
        if self.brightness_pct is None and self.brightness is None:
            raise ValueError("Cần cung cấp brightness_pct (hoặc brightness) trong [0, 100]")
        if self.brightness_pct is not None and self.brightness is not None:
            if round(self.brightness_pct) != self.brightness:
                raise ValueError("brightness_pct và brightness không khớp nhau")
        if self.priority in ("approved_override", "emergency") and self.approval_ref is None:
            raise ValueError("priority 'approved_override'/'emergency' bắt buộc có approval_ref")
        return self

    @property
    def target_brightness(self) -> int:
        val = self.brightness_pct if self.brightness_pct is not None else self.brightness
        return int(round(float(val)))


def evaluate_content_validation(
    content: dict[str, Any],
    valid_led_target_ids: set[str],
    now: datetime,
) -> dict[str, Any]:
    """Run all DSP 02 / B 05 validation checks (format, resolution, size, schedule, targets, rights, malware)."""
    checks: list[dict[str, Any]] = []
    playlist_items = content.get("playlist_items") or []

    all_media = [
        (
            str(content.get("media_uri") or ""),
            str(content.get("media_type") or ""),
            int(content.get("file_size_bytes") or 0),
            int(content.get("width_px") or 0),
            int(content.get("height_px") or 0),
        )
    ]
    for item in playlist_items:
        if not isinstance(item, dict):
            continue
        all_media.append((
            str(item.get("mediaUri") or ""),
            str(item.get("mediaType") or ""),
            int(item.get("fileSizeBytes") or 0),
            int(item.get("widthPx") or 0),
            int(item.get("heightPx") or 0),
        ))

    bad_formats = []
    for uri, mtype, _, _, _ in all_media:
        norm_type = mtype.strip().lower()
        norm_uri = uri.strip()
        if norm_type not in ALLOWED_MEDIA_TYPES:
            bad_formats.append(f"Unsupported mediaType={mtype}")
        if not any(norm_uri.lower().startswith(scheme) for scheme in ALLOWED_URI_SCHEMES):
            bad_formats.append(f"Unsupported URI scheme for {uri}")
    checks.append({
        "name": "codec_format",
        "passed": not bad_formats,
        "message": "OK" if not bad_formats else "; ".join(bad_formats),
    })

    bad_res = [
        f"{w}x{h}" for _, _, _, w, h in all_media
        if w < 1 or h < 1 or w > MAX_WIDTH_PX or h > MAX_HEIGHT_PX
    ]
    checks.append({
        "name": "resolution_limit",
        "passed": not bad_res,
        "message": (
            f"All items within {MAX_WIDTH_PX}x{MAX_HEIGHT_PX}"
            if not bad_res
            else f"Resolution exceeds outdoor LED bounds ({MAX_WIDTH_PX}x{MAX_HEIGHT_PX}): {bad_res}"
        ),
    })

    total_size = (
        sum(int(item.get("fileSizeBytes") or 0) for item in playlist_items if isinstance(item, dict))
        if playlist_items
        else int(content.get("file_size_bytes") or 0)
    )
    size_ok = 1 <= total_size <= MAX_TOTAL_MEDIA_BYTES
    checks.append({
        "name": "file_size_limit",
        "passed": size_ok,
        "message": (
            f"Total size {total_size} bytes <= {MAX_TOTAL_MEDIA_BYTES} bytes"
            if size_ok
            else f"Total media size {total_size} bytes exceeds limit {MAX_TOTAL_MEDIA_BYTES} bytes"
        ),
    })

    tz_ok = True
    tz_msg = "OK"
    try:
        validate_iana_timezone(content["time_zone"])
    except ValueError as exc:
        tz_ok = False
        tz_msg = str(exc)
    start_at = utc_dt(content["start_at"])
    end_at = utc_dt(content["end_at"])
    sched_ok = tz_ok and start_at < end_at and end_at > now
    if tz_ok and start_at >= end_at:
        tz_msg = "startAt must be earlier than endAt"
    elif tz_ok and end_at <= now:
        tz_msg = "Content schedule is already expired (endAt <= now)"
    checks.append({"name": "schedule_window", "passed": sched_ok, "message": tz_msg})

    target_ids = [str(t) for t in (content.get("target_ids") or [])]
    targets_ok = bool(target_ids) and all(t in valid_led_target_ids for t in target_ids)
    checks.append({
        "name": "target_displays",
        "passed": targets_ok,
        "message": (
            f"{len(valid_led_target_ids)} authorized LED target(s) verified"
            if targets_ok
            else "One or more targetIds are missing, retired, or not LED displays"
        ),
    })

    rights = (content.get("content_rights_reference") or "").strip()
    rights_ok = bool(rights)
    checks.append({
        "name": "content_rights",
        "passed": rights_ok,
        "message": f"Rights ref: {rights}" if rights_ok else "Missing contentRightsReference (unlicensed content blocked)",
    })

    scan_status = content.get("malware_scan_status", "pending")
    suspicious_uri = any(
        marker in uri.lower()
        for uri, _, _, _, _ in all_media
        for marker in MALWARE_SUSPICIOUS_MARKERS
    )
    malware_ok = scan_status not in ("infected", "error") and not suspicious_uri
    effective_scan = (
        "infected" if (scan_status == "infected" or suspicious_uri)
        else ("error" if scan_status == "error" else "clean")
    )
    checks.append({
        "name": "malware_scan",
        "passed": malware_ok,
        "message": "Clean" if malware_ok else f"Malware scan blocked package (status={effective_scan})",
    })

    return {
        "passed": all(c["passed"] for c in checks),
        "malwareScanStatus": effective_scan,
        "checks": checks,
        "previewUri": content["media_uri"],
        "validatedAt": now.isoformat(),
    }


def resolve_playback_precedence(
    *,
    active_emergency: dict[str, Any] | None,
    normal_playlist: dict[str, Any] | None,
    now: datetime,
) -> dict[str, Any]:
    """Resolve CTL 03 display precedence: Active Unexpired Emergency > Valid Approved Playlist > Fallback."""
    if active_emergency and active_emergency.get("status") == "active" and utc_dt(active_emergency["expires_at"]) > now:
        remaining = max(0, int((utc_dt(active_emergency["expires_at"]) - now).total_seconds()))
        return {
            "mode": "emergency_override",
            "overrideActive": True,
            "remainingTtlSeconds": remaining,
            "activeEmergency": active_emergency,
            "preemptedPlaylist": normal_playlist,
            "activePlaylist": None,
        }
    if normal_playlist and utc_dt(normal_playlist["expires_at"]) > now:
        started = utc_dt(normal_playlist["requested_start_at"]) <= now
        return {
            "mode": "active_playlist" if started else "scheduled_playlist",
            "overrideActive": False,
            "remainingTtlSeconds": 0,
            "activeEmergency": None,
            "preemptedPlaylist": None,
            "activePlaylist": normal_playlist,
        }
    return {
        "mode": "fallback",
        "overrideActive": False,
        "remainingTtlSeconds": 0,
        "activeEmergency": None,
        "preemptedPlaylist": None,
        "activePlaylist": None,
    }


def build_dim_command_packet(row: dict[str, Any], signing_secret: str):
    """Build signed MQTT 5 packet for lighting dimming command (southbound/northbound/legacy)."""
    cid = str(row["command_id"])
    payload: dict[str, Any] = {
        "command_id": cid,
        "actor": str(row["user_id"]),
        "action": "DIM",
        "requested_value": row["brightness"],
        "expires_at": int(row["expires_at"].timestamp()),
    }
    if row.get("priority"):
        payload["priority"] = row["priority"]
    if row.get("approval_ref"):
        payload["approval_ref"] = str(row["approval_ref"])
    if row.get("policy_version"):
        payload["policy_version"] = row["policy_version"]

    field, dtype, code = row["field_site"], row["device_type"], row["device_code"]
    mode = row["command_mode"]
    if mode == "legacy":
        topic = "pccom/lighting/" + field + "/" + code + "/command"
        response_topic = "pccom/lighting/" + field + "/" + code + "/result"
        key = derive_device_key(signing_secret, field, dtype, code)
    elif mode == "northbound":
        suffix = os.getenv("NORTHBOUND_CMD_SUFFIX", "cmd").strip("/") or "cmd"
        topic = "pccom/v1/" + row["tenant_code"] + "/" + row["cloud_site"] + "/" + row["gateway_code"] + "/" + suffix
        response_topic = "pccom/v1/" + row["tenant_code"] + "/" + row["cloud_site"] + "/" + row["gateway_code"] + "/ack"
        payload = build_envelope(
            tenant_id=row["tenant_code"],
            site_id=row["cloud_site"],
            gateway_id=row["gateway_code"],
            source_site_id=field,
            device_type=dtype,
            device_id=code,
            category=suffix,
            data=payload,
        )
        payload["correlation_id"] = cid
        payload["command_id"] = cid
        key = derive_gateway_key(signing_secret, row["tenant_code"], row["cloud_site"], row["gateway_code"])
    else:
        topic = "commands/v1/" + field + "/" + dtype + "/" + code + "/dim"
        response_topic = topic + "/result"
        key = derive_device_key(signing_secret, field, dtype, code)

    encoded = json.dumps(payload, separators=(",", ":"))
    headers, _, _ = build_headers(key, topic, encoded, correlation_id=cid)
    props = make_publish_properties(
        headers,
        message_expiry_interval=max(1, int((row["expires_at"] - datetime.now(timezone.utc)).total_seconds())),
        correlation_data=cid.encode(),
        response_topic=response_topic,
    )
    return topic, encoded, props


def build_led_command_packet(row: dict[str, Any], signing_secret: str):
    """Build signed MQTT 5 packet for LED content distribution/revocation/expiry or emergency override/clear."""
    cid = str(row["command_id"])
    cmd_type = row["command_type"]
    payload = dict(row["payload"] or {})
    payload.setdefault("command_id", cid)
    payload.setdefault("priority", row["priority"])
    payload["expires_at"] = int(row["expires_at"].timestamp())

    field, dtype, code = row["field_site"], row["device_type"], row["device_code"]
    mode = row["command_mode"]
    is_emergency = cmd_type in ("emergency_override", "emergency_clear")

    if mode == "northbound":
        suffix = os.getenv("NORTHBOUND_CMD_SUFFIX", "cmd").strip("/") or "cmd"
        topic = f"pccom/v1/{row['tenant_code']}/{row['cloud_site']}/{row['gateway_code']}/{suffix}"
        response_topic = f"pccom/v1/{row['tenant_code']}/{row['cloud_site']}/{row['gateway_code']}/ack"
        payload = build_envelope(
            tenant_id=row["tenant_code"],
            site_id=row["cloud_site"],
            gateway_id=row["gateway_code"],
            source_site_id=field,
            device_type=dtype,
            device_id=code,
            category=suffix,
            data=payload,
            extra={"command_id": cid, "command_type": cmd_type, "priority": row["priority"]},
        )
        payload["correlation_id"] = cid
        key = derive_gateway_key(signing_secret, row["tenant_code"], row["cloud_site"], row["gateway_code"])
    elif is_emergency:
        topic = command_led_emergency_topic(field, code)
        response_topic = command_led_emergency_result_topic(field, code)
        key = derive_device_key(signing_secret, field, "led_display", code)
    else:
        topic = command_led_content_topic(field, code)
        response_topic = command_led_content_result_topic(field, code)
        key = derive_device_key(signing_secret, field, "led_display", code)

    encoded = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
    headers, _, _ = build_headers(key, topic, encoded, correlation_id=cid)
    ttl_remaining = max(1, int((row["expires_at"] - datetime.now(timezone.utc)).total_seconds()))
    props = make_publish_properties(
        headers,
        message_expiry_interval=ttl_remaining,
        correlation_data=cid.encode(),
        response_topic=response_topic,
    )
    return topic, encoded, props
