"""Emergency Broadcast Override API with 2-Layer Authentication and Automatic TTL Expiry.

Implements RFP DSP 07, DSP 08, Annex B (B 08), SEC 02, SEC 04, and CTL 03 precedence:
    Independent hardware protection > Active Emergency Broadcast Override > Scheduled Approved Playlist > Site Fallback
"""

from __future__ import annotations

import hmac
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field, field_validator

from app.core.config import settings
from app.core.security import current_user

from .audit import record_audit_event, record_denied_audit, require_scoped_roles, user_roles_in_scope
from .db import Jsonb, connection
from .domain import EmergencyBroadcastPayload, blank_to_none_before, strip_str_before
from .led_workflow import ALL_READ_ROLES, _normalize_filter, _utc, _validate_led_targets, sync_expired_contents
from .security_utils import bootstrap_mfa_secret, canonical_json, sha256_hex, verify_password, verify_totp

router = APIRouter()

CHALLENGE_TTL_SECONDS = 120
ACTIVE_TARGET_STATES = frozenset({"queued", "sent", "acknowledged", "active"})


def _clean_mfa_before(value: Any) -> Any:
    if isinstance(value, str):
        cleaned = value.strip().replace(" ", "")
        return cleaned if cleaned else None
    return value


class EmergencyConfirmRequest(BaseModel):
    confirmOverride: bool = False
    mfaCode: str | None = Field(default=None, min_length=6, max_length=12)
    secondaryUsername: str | None = Field(default=None, min_length=1, max_length=128)
    secondaryPassword: str | None = Field(default=None, min_length=1, max_length=256)
    idempotencyKey: str | None = Field(default=None, min_length=4, max_length=128)

    @field_validator("mfaCode", mode="before")
    @classmethod
    def _clean_mfa(cls, value: Any) -> Any:
        return _clean_mfa_before(value)

    @field_validator("secondaryUsername", "secondaryPassword", "idempotencyKey", mode="before")
    @classmethod
    def _clean_optional_fields(cls, value: Any) -> Any:
        return blank_to_none_before(value)


class DirectEmergencyRequest(EmergencyBroadcastPayload):
    confirmOverride: bool = False
    mfaCode: str | None = Field(default=None, min_length=6, max_length=12)
    secondaryUsername: str | None = Field(default=None, min_length=1, max_length=128)
    secondaryPassword: str | None = Field(default=None, min_length=1, max_length=256)
    idempotencyKey: str | None = Field(default=None, min_length=4, max_length=128)

    @field_validator("mfaCode", mode="before")
    @classmethod
    def _clean_mfa(cls, value: Any) -> Any:
        return _clean_mfa_before(value)

    @field_validator("secondaryUsername", "secondaryPassword", "idempotencyKey", mode="before")
    @classmethod
    def _clean_optional_fields(cls, value: Any) -> Any:
        return blank_to_none_before(value)


class EmergencyCancelRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=1000)
    mfaCode: str | None = Field(default=None, min_length=6, max_length=12)

    @field_validator("reason", mode="before")
    @classmethod
    def _clean_reason(cls, value: Any) -> Any:
        return strip_str_before(value)

    @field_validator("mfaCode", mode="before")
    @classmethod
    def _clean_mfa(cls, value: Any) -> Any:
        return _clean_mfa_before(value)


def _user_mfa_secret(conn, user_id: str) -> str | None:
    row = conn.execute(
        "SELECT mfa_secret FROM lighting.users WHERE user_id = %s AND mfa_enabled = true",
        (UUID(str(user_id)),),
    ).fetchone()
    if row and row["mfa_secret"]:
        return row["mfa_secret"]
    if str(user_id) == str(settings.dev_user_id):
        return bootstrap_mfa_secret() or None
    return None


def _verify_second_layer(
    conn,
    *,
    actor: dict[str, Any],
    requester_id: str,
    tenant_id: UUID,
    site_id: UUID,
    confirm_override: bool,
    mfa_code: str | None,
    secondary_username: str | None,
    secondary_password: str | None,
    is_challenge_flow: bool,
    target_desc: str,
) -> tuple[UUID, str]:
    """Enforce Layer-2 authentication (TOTP RFC 6238 OR distinct privileged dual-control approver)."""
    if not confirm_override:
        record_denied_audit(
            tenant_id=tenant_id,
            site_id=site_id,
            category="emergency",
            action="EMERGENCY_2FA_DENIED",
            actor_id=actor["user_id"],
            requested_by=requester_id,
            executed_by=actor["user_id"],
            target=target_desc,
            final_state="denied",
            reason="confirmOverride must be explicitly true",
        )
        raise HTTPException(
            status_code=422,
            detail="Bắt buộc xác nhận tường minh confirmOverride=true trước khi phát khẩn cấp",
        )

    # Path 1: Second distinct privileged user directly confirming an existing challenge (Dual-Control)
    if is_challenge_flow and str(actor["user_id"]) != str(requester_id):
        actor_roles = user_roles_in_scope(conn, actor["user_id"], tenant_id, site_id)
        if actor_roles & {"ADMIN", "OPERATOR", "CONTENT_APPROVER"}:
            return UUID(str(actor["user_id"])), "challenge_dual_control"

    # Path 2: Inline Dual-Control credentials of a second distinct authorized user
    if bool(secondary_username) != bool(secondary_password):
        record_denied_audit(
            tenant_id=tenant_id,
            site_id=site_id,
            category="emergency",
            action="EMERGENCY_2FA_DENIED",
            actor_id=actor["user_id"],
            requested_by=requester_id,
            executed_by=actor["user_id"],
            target=target_desc,
            final_state="denied",
            reason="Incomplete dual-control credentials (both secondaryUsername and secondaryPassword are required)",
        )
        raise HTTPException(
            status_code=403,
            detail="Xác thực lớp 2 (Dual-Control) thất bại: cần cung cấp đầy đủ secondaryUsername và secondaryPassword",
        )

    if secondary_username and secondary_password:
        sec_user_id: UUID | None = None
        sec_user = conn.execute(
            """
            SELECT user_id, password_hash, is_active FROM lighting.users
            WHERE username = %s
            """,
            (secondary_username,),
        ).fetchone()
        if (
            sec_user
            and sec_user["is_active"]
            and verify_password(secondary_password, sec_user["password_hash"])
        ):
            sec_user_id = UUID(str(sec_user["user_id"]))
        elif (
            sec_user is None
            and hmac.compare_digest(secondary_username, settings.dev_username)
            and hmac.compare_digest(secondary_password, settings.dev_password)
        ):
            sec_user_id = UUID(str(settings.dev_user_id))

        if sec_user_id is not None and str(sec_user_id) != str(requester_id):
            sec_roles = user_roles_in_scope(conn, sec_user_id, tenant_id, site_id)
            if sec_roles & {"ADMIN", "OPERATOR", "CONTENT_APPROVER"}:
                method = "challenge_dual_control" if is_challenge_flow else "dual_control"
                return sec_user_id, method
        record_denied_audit(
            tenant_id=tenant_id,
            site_id=site_id,
            category="emergency",
            action="EMERGENCY_2FA_DENIED",
            actor_id=actor["user_id"],
            requested_by=requester_id,
            executed_by=actor["user_id"],
            target=target_desc,
            final_state="denied",
            reason="Dual-control secondary credentials invalid, unauthorized, or identical to requester",
        )
        raise HTTPException(
            status_code=403,
            detail="Xác thực lớp 2 (Dual-Control) thất bại: tài khoản xác nhận thứ hai không hợp lệ hoặc trùng người yêu cầu",
        )

    # Path 3: RFC 6238 TOTP 6-digit MFA code verified against the actor's MFA secret
    if mfa_code:
        secret_b32 = _user_mfa_secret(conn, actor["user_id"])
        if secret_b32 and verify_totp(secret_b32, mfa_code):
            method = "challenge_totp" if is_challenge_flow else "totp_mfa"
            return UUID(str(actor["user_id"])), method
        record_denied_audit(
            tenant_id=tenant_id,
            site_id=site_id,
            category="emergency",
            action="EMERGENCY_2FA_DENIED",
            actor_id=actor["user_id"],
            requested_by=requester_id,
            executed_by=actor["user_id"],
            target=target_desc,
            final_state="denied",
            reason="Invalid or expired TOTP MFA code (or MFA secret not enrolled)",
        )
        raise HTTPException(
            status_code=403,
            detail="INVALID_MFA_CODE: Mã xác thực 2 lớp (TOTP) không hợp lệ, hết hạn hoặc tài khoản chưa kích hoạt MFA",
        )

    record_denied_audit(
        tenant_id=tenant_id,
        site_id=site_id,
        category="emergency",
        action="EMERGENCY_2FA_REQUIRED",
        actor_id=actor["user_id"],
        requested_by=requester_id,
        executed_by=actor["user_id"],
        target=target_desc,
        final_state="denied",
        reason="Missing Layer-2 verification (mfaCode or distinct secondary approver)",
    )
    raise HTTPException(
        status_code=403,
        detail="MFA_REQUIRED: Phát cảnh báo khẩn cấp bắt buộc xác thực 2 lớp (mã TOTP mfaCode hoặc xác nhận Dual-Control)",
    )


def _active_normal_publication_for_asset(conn, tenant_id: UUID, site_id: UUID, asset_id: UUID, now: datetime) -> dict[str, Any] | None:
    """Return the latest valid, unexpired, non-revoked scheduled/active playlist publication for an LED display."""
    return conn.execute(
        """
        SELECT p.publication_id, p.content_id, p.manifest_id, p.manifest_json,
               p.requested_start_at, p.expires_at, c.title, c.version,
               c.content_hash, c.fallback_policy_id, c.status AS content_status
        FROM lighting.led_publications p
        JOIN lighting.led_contents c USING (content_id)
        JOIN lighting.led_publication_targets t ON t.publication_id = p.publication_id
        WHERE p.tenant_id = %s AND p.site_id = %s AND t.asset_id = %s
          AND c.status IN ('scheduled', 'active')
          AND c.end_at > %s
          AND p.status IN ('requested', 'distributing', 'ready', 'active')
          AND t.status NOT IN ('revoked', 'expired', 'failed')
        ORDER BY p.requested_at DESC
        LIMIT 1
        """,
        (tenant_id, site_id, asset_id, now),
    ).fetchone()


def _enqueue_restore_for_target(
    conn,
    *,
    broadcast: dict[str, Any],
    asset_id: UUID,
    actor_id: UUID,
    end_reason: str,
    now: datetime,
) -> dict[str, Any]:
    """Restore an LED screen to its valid normal scheduled playlist or safe fallback (never stale emergency)."""
    # Do not clear if a newer active emergency is still actively overriding this exact display.
    # Filter by active target states so a superseded prior broadcast (still active on another screen)
    # never blocks restoration of this display when the newer override ends first (QA SCRUM-53).
    newer = conn.execute(
        """
        SELECT 1 FROM lighting.emergency_broadcasts b
        JOIN lighting.emergency_broadcast_targets t USING (broadcast_id)
        WHERE t.asset_id = %s AND b.broadcast_id <> %s
          AND b.status = 'active' AND b.expires_at > %s
          AND t.state IN ('queued', 'sent', 'acknowledged', 'active')
        LIMIT 1
        """,
        (asset_id, broadcast["broadcast_id"], now),
    ).fetchone()
    if newer:
        conn.execute(
            """
            UPDATE lighting.emergency_broadcast_targets
            SET state = 'expired', restored_at = clock_timestamp(),
                reason = 'Superseded by newer active emergency broadcast'
            WHERE broadcast_id = %s AND asset_id = %s
            """,
            (broadcast["broadcast_id"], asset_id),
        )
        return {"restore_mode": "superseded", "command_id": None}

    normal = _active_normal_publication_for_asset(conn, broadcast["tenant_id"], broadcast["site_id"], asset_id, now)
    cmd_id = uuid4()
    if normal:
        restore_mode = "playlist"
        restore_payload = {
            "command_id": str(cmd_id),
            "action": "EMERGENCY_CLEAR",
            "priority": "emergency",
            "cleared_broadcast_id": str(broadcast["broadcast_id"]),
            "end_reason": end_reason,
            "restore_mode": "playlist",
            "restored_content_id": str(normal["content_id"]),
            "restored_manifest_id": str(normal["manifest_id"]),
            "restored_title": normal["title"],
            "manifest": normal["manifest_json"],
            "issued_at": now.isoformat(),
            "expires_at": int((now + timedelta(seconds=120)).timestamp()),
        }
        reason_text = f"{end_reason}; restored normal playlist '{normal['title']}' ({normal['manifest_id']})"
    else:
        restore_mode = "fallback"
        restore_payload = {
            "command_id": str(cmd_id),
            "action": "EMERGENCY_CLEAR",
            "priority": "emergency",
            "cleared_broadcast_id": str(broadcast["broadcast_id"]),
            "end_reason": end_reason,
            "restore_mode": "fallback",
            "fallback_policy_id": "default-safe-fallback",
            "issued_at": now.isoformat(),
            "expires_at": int((now + timedelta(seconds=120)).timestamp()),
        }
        reason_text = f"{end_reason}; no unexpired playlist found, switched to approved fallback"

    conn.execute(
        """
        INSERT INTO lighting.led_commands
          (command_id, tenant_id, site_id, asset_id, user_id, command_type,
           priority, reference_id, payload, expires_at)
        VALUES (%s,%s,%s,%s,%s,'emergency_clear','emergency',%s,%s,clock_timestamp()+interval '120 seconds')
        """,
        (
            cmd_id, broadcast["tenant_id"], broadcast["site_id"], asset_id,
            actor_id, broadcast["broadcast_id"], Jsonb(restore_payload),
        ),
    )
    conn.execute(
        """
        UPDATE lighting.emergency_broadcast_targets
        SET state = 'restored', restore_command_id = %s, restored_at = clock_timestamp(),
            reason = %s
        WHERE broadcast_id = %s AND asset_id = %s
        """,
        (cmd_id, reason_text[:500], broadcast["broadcast_id"], asset_id),
    )
    return {
        "restore_mode": restore_mode,
        "command_id": str(cmd_id),
        "restored_manifest_id": str(normal["manifest_id"]) if normal else None,
    }


def sync_expired_emergencies(conn) -> list[dict[str, Any]]:
    """Atomically expire all active Emergency Broadcasts past TTL and dispatch restore commands.

    Invoked both synchronously by API endpoints and every second by Dispatcher.tick().
    """
    sync_expired_contents(conn)
    expired = conn.execute(
        """
        UPDATE lighting.emergency_broadcasts
        SET status = 'expired', ended_at = clock_timestamp(), end_reason = 'TTL_EXPIRED'
        WHERE status = 'active' AND expires_at <= clock_timestamp()
        RETURNING *
        """
    ).fetchall()
    if not expired:
        return []

    now = datetime.now(timezone.utc)
    for b in expired:
        targets = conn.execute(
            "SELECT * FROM lighting.emergency_broadcast_targets WHERE broadcast_id = %s ORDER BY asset_id",
            (b["broadcast_id"],),
        ).fetchall()
        restored_summary = []
        for t in targets:
            if t["state"] not in ACTIVE_TARGET_STATES:
                restored_summary.append({
                    "asset_id": str(t["asset_id"]),
                    "restore_mode": "already_terminal",
                    "target_state": t["state"],
                    "command_id": None,
                })
                continue
            res = _enqueue_restore_for_target(
                conn,
                broadcast=b,
                asset_id=t["asset_id"],
                actor_id=b["verified_by"],
                end_reason="TTL_EXPIRED",
                now=now,
            )
            restored_summary.append({"asset_id": str(t["asset_id"]), **res})
        record_audit_event(
            conn,
            tenant_id=b["tenant_id"],
            site_id=b["site_id"],
            category="emergency",
            action="EMERGENCY_BROADCAST_EXPIRED",
            actor_id=b["verified_by"],
            requested_by=b["requested_by"],
            approved_by=b["verified_by"],
            executed_by=b["verified_by"],
            target=f"emergency:{b['broadcast_id']}",
            policy_outcome="allowed",
            final_state="expired",
            reason="Automatic expiry at TTL deadline; normal playlists restored (DSP 07/08)",
            correlation_id=b["broadcast_id"],
            details={"ttl_seconds": b["ttl_seconds"], "restored_targets": restored_summary},
        )
    return expired


def run_sync_expired_emergencies() -> list[dict[str, Any]]:
    """Run emergency TTL & content expiry sync in its own committed transaction (deadlock-free)."""
    with connection(dicts=True) as sync_conn, sync_conn.transaction():
        return sync_expired_emergencies(sync_conn)


def _serialize_broadcast(b: dict[str, Any], targets: list[dict[str, Any]], now: datetime) -> dict[str, Any]:
    activated_at = _utc(b["activated_at"])
    expires_at = _utc(b["expires_at"])
    remaining = max(0, int((expires_at - now).total_seconds())) if b["status"] == "active" else 0
    return {
        "broadcastId": str(b["broadcast_id"]),
        "challengeId": str(b["challenge_id"]) if b["challenge_id"] else None,
        "tenantId": str(b["tenant_id"]),
        "siteId": str(b["site_id"]),
        "title": b["title"],
        "message": b["message"],
        "severity": b["severity"],
        "priority": b["priority"],
        "authorityName": b["authority_name"],
        "reason": b["reason"],
        "requestedBy": str(b["requested_by"]),
        "verifiedBy": str(b["verified_by"]),
        "authMethod": b["auth_method"],
        "ttlSeconds": b["ttl_seconds"],
        "remainingTtlSeconds": remaining,
        "status": b["status"],
        "activatedAt": activated_at.isoformat(),
        "expiresAt": expires_at.isoformat(),
        "serverTime": now.isoformat(),
        "endedAt": _utc(b["ended_at"]).isoformat() if b["ended_at"] else None,
        "endedBy": str(b["ended_by"]) if b["ended_by"] else None,
        "endReason": b["end_reason"],
        "targets": [
            {
                "assetId": str(t["asset_id"]),
                "state": t["state"],
                "overrideCommandId": str(t["override_command_id"]) if t["override_command_id"] else None,
                "restoreCommandId": str(t["restore_command_id"]) if t["restore_command_id"] else None,
                "previousContentId": str(t["previous_content_id"]) if t["previous_content_id"] else None,
                "previousManifestId": str(t["previous_manifest_id"]) if t["previous_manifest_id"] else None,
                "sentAt": _utc(t["sent_at"]).isoformat() if t["sent_at"] else None,
                "ackAt": _utc(t["ack_at"]).isoformat() if t["ack_at"] else None,
                "latencySeconds": (
                    round(max(0.0, (_utc(t["ack_at"]) - activated_at).total_seconds()), 3)
                    if t.get("ack_at")
                    else None
                ),
                "restoredAt": _utc(t["restored_at"]).isoformat() if t["restored_at"] else None,
                "reason": t["reason"],
            }
            for t in targets
        ],
    }


def _activate_emergency(
    conn,
    *,
    tenant_id: UUID,
    site_id: UUID,
    payload: dict[str, Any],
    requested_by: UUID,
    verified_by: UUID,
    auth_method: str,
    challenge_id: UUID | None,
    idempotency_key: str | None,
) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    sync_expired_emergencies(conn)

    target_strs = sorted(set(str(t) for t in payload["targetIds"]))
    _validate_led_targets(conn, tenant_id, site_id, target_strs)

    ttl_seconds = int(payload["ttlSeconds"])
    expires_at = now + timedelta(seconds=ttl_seconds)
    broadcast_id = uuid4()

    broadcast = conn.execute(
        """
        INSERT INTO lighting.emergency_broadcasts (
            broadcast_id, challenge_id, tenant_id, site_id, title, message, severity,
            priority, authority_name, reason, requested_by, verified_by, auth_method,
            ttl_seconds, status, activated_at, expires_at, idempotency_key
        )
        VALUES (%s,%s,%s,%s,%s,%s,%s,'emergency',%s,%s,%s,%s,%s,%s,'active',%s,%s,%s)
        RETURNING *
        """,
        (
            broadcast_id, challenge_id, tenant_id, site_id,
            payload["title"].strip(), payload["message"].strip(), payload["severity"],
            payload["authorityName"].strip(), payload["reason"].strip(),
            requested_by, verified_by, auth_method, ttl_seconds,
            now, expires_at, idempotency_key,
        ),
    ).fetchone()

    target_rows = []
    for target_str in target_strs:
        target_uuid = UUID(target_str)
        # Preserve original underlying normal playlist if superseding an earlier active emergency (DSP 07)
        prior_emergency = conn.execute(
            """
            SELECT b.broadcast_id, t.previous_content_id, t.previous_publication_id, t.previous_manifest_id
            FROM lighting.emergency_broadcasts b
            JOIN lighting.emergency_broadcast_targets t USING (broadcast_id)
            WHERE t.asset_id = %s AND b.broadcast_id <> %s
              AND b.status = 'active' AND b.expires_at > %s
              AND t.state IN ('queued', 'sent', 'acknowledged', 'active')
            ORDER BY b.activated_at DESC LIMIT 1
            """,
            (target_uuid, broadcast_id, now),
        ).fetchone()

        if prior_emergency:
            prev_content = prior_emergency["previous_content_id"]
            prev_pub = prior_emergency["previous_publication_id"]
            prev_manifest = prior_emergency["previous_manifest_id"]
            conn.execute(
                """
                UPDATE lighting.emergency_broadcast_targets
                SET state = 'expired', reason = %s
                WHERE broadcast_id = %s AND asset_id = %s
                """,
                (f"Superseded by emergency {broadcast_id}", prior_emergency["broadcast_id"], target_uuid),
            )
            # Mark prior broadcast superseded if no active targets remain on it
            remaining_active = conn.execute(
                """
                SELECT count(*) AS cnt FROM lighting.emergency_broadcast_targets
                WHERE broadcast_id = %s AND state IN ('queued', 'sent', 'acknowledged', 'active')
                """,
                (prior_emergency["broadcast_id"],),
            ).fetchone()["cnt"]
            if remaining_active == 0:
                conn.execute(
                    """
                    UPDATE lighting.emergency_broadcasts
                    SET status = 'superseded', ended_at = clock_timestamp(),
                        end_reason = %s
                    WHERE broadcast_id = %s AND status = 'active'
                    """,
                    (f"Superseded by {broadcast_id}", prior_emergency["broadcast_id"]),
                )
        else:
            normal = _active_normal_publication_for_asset(conn, tenant_id, site_id, target_uuid, now)
            prev_content = normal["content_id"] if normal else None
            prev_pub = normal["publication_id"] if normal else None
            prev_manifest = normal["manifest_id"] if normal else None

        cmd_id = uuid4()
        mqtt_payload = {
            "command_id": str(cmd_id),
            "broadcast_id": str(broadcast_id),
            "action": "EMERGENCY_OVERRIDE",
            "priority": "emergency",
            "severity": payload["severity"],
            "title": payload["title"].strip(),
            "message": payload["message"].strip(),
            "authority_name": payload["authorityName"].strip(),
            "reason": payload["reason"].strip(),
            "requested_by": str(requested_by),
            "verified_by": str(verified_by),
            "auth_method": auth_method,
            "ttl_seconds": ttl_seconds,
            "issued_at": now.isoformat(),
            "expires_at": int(expires_at.timestamp()),
            "fallback_action": "restore_playlist",
        }
        conn.execute(
            """
            INSERT INTO lighting.led_commands
              (command_id, tenant_id, site_id, asset_id, user_id, command_type,
               priority, reference_id, payload, expires_at)
            VALUES (%s,%s,%s,%s,%s,'emergency_override','emergency',%s,%s,%s)
            """,
            (cmd_id, tenant_id, site_id, target_uuid, verified_by, broadcast_id, Jsonb(mqtt_payload), expires_at),
        )
        t_row = conn.execute(
            """
            INSERT INTO lighting.emergency_broadcast_targets (
                broadcast_id, asset_id, previous_content_id, previous_publication_id,
                previous_manifest_id, override_command_id, state, reason
            )
            VALUES (%s,%s,%s,%s,%s,%s,'queued','Emergency override queued for MQTT dispatch')
            RETURNING *
            """,
            (broadcast_id, target_uuid, prev_content, prev_pub, prev_manifest, cmd_id),
        ).fetchone()
        target_rows.append(t_row)

    record_audit_event(
        conn,
        tenant_id=tenant_id,
        site_id=site_id,
        category="emergency",
        action="EMERGENCY_BROADCAST_ACTIVATED",
        actor_id=verified_by,
        requested_by=requested_by,
        approved_by=verified_by,
        executed_by=verified_by,
        target=f"emergency:{broadcast_id}",
        policy_outcome="allowed",
        final_state="active",
        reason=payload["reason"].strip(),
        correlation_id=broadcast_id,
        details={
            "challenge_id": str(challenge_id) if challenge_id else None,
            "authority_name": payload["authorityName"].strip(),
            "auth_method": auth_method,
            "ttl_seconds": ttl_seconds,
            "expires_at": expires_at.isoformat(),
            "targets": target_strs,
        },
    )
    return _serialize_broadcast(broadcast, target_rows, now)


@router.post("/emergency/broadcast/challenge", status_code=201)
def create_emergency_challenge(
    body: EmergencyBroadcastPayload,
    tenant_id: UUID = Header(..., alias="X-Tenant-Id"),
    site_id: UUID = Header(..., alias="X-Site-Id"),
    user: dict = Depends(current_user),
):
    """Step 1 of 2-Layer Emergency Broadcast Auth: validate scope/targets and issue single-use challenge."""
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(seconds=CHALLENGE_TTL_SECONDS)
    target_strs = sorted(set(str(t) for t in body.targetIds))
    payload_dict = {
        "title": body.title.strip(),
        "message": body.message.strip(),
        "severity": body.severity,
        "authorityName": body.authorityName.strip(),
        "reason": body.reason.strip(),
        "targetIds": target_strs,
        "ttlSeconds": body.ttlSeconds,
    }
    payload_hash = sha256_hex(canonical_json(payload_dict))
    challenge_id = uuid4()

    with connection(dicts=True) as conn, conn.transaction():
        require_scoped_roles(
            conn,
            user,
            tenant_id,
            site_id,
            {"OPERATOR"},
            action="EMERGENCY_CHALLENGE_CREATE",
            target=f"site:{site_id}",
            category="emergency",
        )
        assets = _validate_led_targets(conn, tenant_id, site_id, target_strs)
        conn.execute(
            """
            INSERT INTO lighting.emergency_challenges
              (challenge_id, tenant_id, site_id, requested_by, payload_hash, payload_json, created_at, expires_at)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
            """,
            (challenge_id, tenant_id, site_id, UUID(user["user_id"]), payload_hash, Jsonb(payload_dict), now, expires_at),
        )
        record_audit_event(
            conn,
            tenant_id=tenant_id,
            site_id=site_id,
            category="emergency",
            action="EMERGENCY_CHALLENGE_CREATED",
            actor_id=user["user_id"],
            requested_by=user["user_id"],
            executed_by=user["user_id"],
            target=f"emergency_challenge:{challenge_id}",
            policy_outcome="allowed",
            final_state="pending_2fa",
            reason=body.reason.strip(),
            correlation_id=challenge_id,
            details={"payload_hash": payload_hash, "ttl_seconds": body.ttlSeconds, "targets": target_strs},
        )
    return {
        "challengeId": str(challenge_id),
        "payloadHash": payload_hash,
        "expiresAt": expires_at.isoformat(),
        "challengeTtlSeconds": CHALLENGE_TTL_SECONDS,
        "requiredSecondFactor": ["totp_mfa", "dual_control"],
        "affectedTargets": [
            {"assetId": str(a["asset_id"]), "assetCode": a["asset_code"]} for a in assets
        ],
    }


@router.post("/emergency/broadcast/{challenge_id}/confirm", status_code=202)
def confirm_emergency_challenge(
    challenge_id: UUID,
    body: EmergencyConfirmRequest,
    tenant_id: UUID = Header(..., alias="X-Tenant-Id"),
    site_id: UUID = Header(..., alias="X-Site-Id"),
    x_mfa_code: str | None = Header(default=None, alias="X-MFA-Code"),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    user: dict = Depends(current_user),
):
    """Step 2 of 2-Layer Emergency Broadcast Auth: verify TOTP or distinct second approver and activate."""
    if idempotency_key is not None:
        cleaned_header_key = idempotency_key.strip()
        if not cleaned_header_key or len(cleaned_header_key) > 128:
            raise HTTPException(status_code=422, detail="Idempotency-Key không hợp lệ (1-128 ký tự)")
    else:
        cleaned_header_key = None
    mfa_code = body.mfaCode or _clean_mfa_before(x_mfa_code)
    idem_key = cleaned_header_key or body.idempotencyKey

    with connection(dicts=True) as conn, conn.transaction():
        require_scoped_roles(
            conn,
            user,
            tenant_id,
            site_id,
            {"OPERATOR", "CONTENT_APPROVER"},
            action="EMERGENCY_CHALLENGE_CONFIRM",
            target=f"emergency_challenge:{challenge_id}",
            category="emergency",
        )
        challenge = conn.execute(
            """
            SELECT * FROM lighting.emergency_challenges
            WHERE challenge_id = %s AND tenant_id = %s AND site_id = %s
            FOR UPDATE
            """,
            (challenge_id, tenant_id, site_id),
        ).fetchone()
        if challenge is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy phiên xác thực khẩn cấp (challenge)")
        if challenge["used_at"] is not None:
            if idem_key:
                existing = conn.execute(
                    """
                    SELECT * FROM lighting.emergency_broadcasts
                    WHERE challenge_id = %s AND tenant_id = %s AND site_id = %s
                      AND idempotency_key = %s
                      AND (verified_by = %s OR requested_by = %s)
                    LIMIT 1
                    """,
                    (challenge_id, tenant_id, site_id, idem_key, UUID(user["user_id"]), UUID(user["user_id"])),
                ).fetchone()
                if existing:
                    sync_expired_emergencies(conn)
                    refreshed = conn.execute(
                        "SELECT * FROM lighting.emergency_broadcasts WHERE broadcast_id = %s",
                        (existing["broadcast_id"],),
                    ).fetchone()
                    targets = conn.execute(
                        "SELECT * FROM lighting.emergency_broadcast_targets WHERE broadcast_id = %s ORDER BY asset_id",
                        (existing["broadcast_id"],),
                    ).fetchall()
                    return _serialize_broadcast(refreshed, targets, datetime.now(timezone.utc))
            record_denied_audit(
                tenant_id=tenant_id,
                site_id=site_id,
                category="emergency",
                action="EMERGENCY_CHALLENGE_REPLAY",
                actor_id=user["user_id"],
                requested_by=challenge["requested_by"],
                executed_by=user["user_id"],
                target=f"emergency_challenge:{challenge_id}",
                final_state="denied",
                reason="Emergency challenge already consumed (anti-replay)",
                correlation_id=challenge_id,
            )
            raise HTTPException(status_code=409, detail="Challenge xác thực khẩn cấp đã được sử dụng (chống replay)")
        if _utc(challenge["expires_at"]) <= datetime.now(timezone.utc):
            record_denied_audit(
                tenant_id=tenant_id,
                site_id=site_id,
                category="emergency",
                action="EMERGENCY_CHALLENGE_EXPIRED",
                actor_id=user["user_id"],
                requested_by=challenge["requested_by"],
                executed_by=user["user_id"],
                target=f"emergency_challenge:{challenge_id}",
                final_state="expired",
                reason="Emergency challenge expired before Layer-2 confirmation",
                correlation_id=challenge_id,
            )
            raise HTTPException(status_code=409, detail="Challenge xác thực khẩn cấp đã hết hạn; hãy khởi tạo lại")

        verifier_id, auth_method = _verify_second_layer(
            conn,
            actor=user,
            requester_id=str(challenge["requested_by"]),
            tenant_id=tenant_id,
            site_id=site_id,
            confirm_override=body.confirmOverride,
            mfa_code=mfa_code,
            secondary_username=body.secondaryUsername,
            secondary_password=body.secondaryPassword,
            is_challenge_flow=True,
            target_desc=f"emergency_challenge:{challenge_id}",
        )
        conn.execute(
            """
            UPDATE lighting.emergency_challenges
            SET used_at = clock_timestamp(), verified_by = %s, verification_method = %s
            WHERE challenge_id = %s
            """,
            (verifier_id, auth_method, challenge_id),
        )
        return _activate_emergency(
            conn,
            tenant_id=tenant_id,
            site_id=site_id,
            payload=challenge["payload_json"],
            requested_by=challenge["requested_by"],
            verified_by=verifier_id,
            auth_method=auth_method,
            challenge_id=challenge_id,
            idempotency_key=idem_key,
        )


@router.post("/emergency/broadcast", status_code=202)
def activate_emergency_direct(
    body: DirectEmergencyRequest,
    tenant_id: UUID = Header(..., alias="X-Tenant-Id"),
    site_id: UUID = Header(..., alias="X-Site-Id"),
    x_mfa_code: str | None = Header(default=None, alias="X-MFA-Code"),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    user: dict = Depends(current_user),
):
    """Single-call Emergency Broadcast Override with mandatory Layer-2 auth (TOTP MFA or Dual-Control)."""
    if idempotency_key is not None:
        cleaned_header_key = idempotency_key.strip()
        if not cleaned_header_key or len(cleaned_header_key) > 128:
            raise HTTPException(status_code=422, detail="Idempotency-Key không hợp lệ (1-128 ký tự)")
    else:
        cleaned_header_key = None
    mfa_code = body.mfaCode or _clean_mfa_before(x_mfa_code)
    idem_key = cleaned_header_key or body.idempotencyKey
    payload_dict = {
        "title": body.title.strip(),
        "message": body.message.strip(),
        "severity": body.severity,
        "authorityName": body.authorityName.strip(),
        "reason": body.reason.strip(),
        "targetIds": sorted(set(str(t) for t in body.targetIds)),
        "ttlSeconds": body.ttlSeconds,
    }

    with connection(dicts=True) as conn, conn.transaction():
        require_scoped_roles(
            conn,
            user,
            tenant_id,
            site_id,
            {"OPERATOR"},
            action="EMERGENCY_BROADCAST",
            target=f"site:{site_id}",
            category="emergency",
        )
        if idem_key:
            conn.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                (f"emg:{tenant_id}:{site_id}:{user['user_id']}:{idem_key}",),
            )
            existing = conn.execute(
                """
                SELECT * FROM lighting.emergency_broadcasts
                WHERE tenant_id = %s AND site_id = %s AND requested_by = %s AND idempotency_key = %s
                ORDER BY activated_at DESC LIMIT 1
                """,
                (tenant_id, site_id, UUID(user["user_id"]), idem_key),
            ).fetchone()
            if existing:
                existing_targets = conn.execute(
                    "SELECT * FROM lighting.emergency_broadcast_targets WHERE broadcast_id = %s ORDER BY asset_id",
                    (existing["broadcast_id"],),
                ).fetchall()
                existing_target_ids = sorted(str(t["asset_id"]) for t in existing_targets)
                if (
                    existing["title"] != payload_dict["title"]
                    or existing["message"] != payload_dict["message"]
                    or existing["severity"] != payload_dict["severity"]
                    or existing["authority_name"] != payload_dict["authorityName"]
                    or existing["reason"] != payload_dict["reason"]
                    or int(existing["ttl_seconds"]) != int(payload_dict["ttlSeconds"])
                    or existing_target_ids != payload_dict["targetIds"]
                ):
                    raise HTTPException(
                        status_code=409,
                        detail="Idempotency-Key đã dùng với nội dung cảnh báo khẩn cấp khác",
                    )
                sync_expired_emergencies(conn)
                refreshed = conn.execute(
                    "SELECT * FROM lighting.emergency_broadcasts WHERE broadcast_id = %s",
                    (existing["broadcast_id"],),
                ).fetchone()
                targets = conn.execute(
                    "SELECT * FROM lighting.emergency_broadcast_targets WHERE broadcast_id = %s ORDER BY asset_id",
                    (existing["broadcast_id"],),
                ).fetchall()
                return _serialize_broadcast(refreshed, targets, datetime.now(timezone.utc))

        verifier_id, auth_method = _verify_second_layer(
            conn,
            actor=user,
            requester_id=user["user_id"],
            tenant_id=tenant_id,
            site_id=site_id,
            confirm_override=body.confirmOverride,
            mfa_code=mfa_code,
            secondary_username=body.secondaryUsername,
            secondary_password=body.secondaryPassword,
            is_challenge_flow=False,
            target_desc=f"site:{site_id}",
        )
        return _activate_emergency(
            conn,
            tenant_id=tenant_id,
            site_id=site_id,
            payload=payload_dict,
            requested_by=UUID(user["user_id"]),
            verified_by=verifier_id,
            auth_method=auth_method,
            challenge_id=None,
            idempotency_key=idem_key,
        )


@router.get("/emergency/broadcasts")
@router.get("/emergency/broadcast", include_in_schema=False)
def list_emergency_broadcasts(
    tenant_id: UUID = Header(..., alias="X-Tenant-Id"),
    site_id: UUID = Header(..., alias="X-Site-Id"),
    status: str | None = Query(default=None),
    user: dict = Depends(current_user),
):
    now = datetime.now(timezone.utc)
    normalized_status = _normalize_filter(status)
    run_sync_expired_emergencies()
    with connection(dicts=True) as conn:
        require_scoped_roles(
            conn,
            user,
            tenant_id,
            site_id,
            ALL_READ_ROLES,
            action="EMERGENCY_LIST",
            target=f"site:{site_id}",
            category="emergency",
        )
        params: list[Any] = [tenant_id, site_id]
        where = "WHERE tenant_id = %s AND site_id = %s"
        if normalized_status:
            where += " AND status = %s"
            params.append(normalized_status)
        rows = conn.execute(
            f"SELECT * FROM lighting.emergency_broadcasts {where} ORDER BY activated_at DESC LIMIT 100",
            params,
        ).fetchall()
        items = []
        for row in rows:
            targets = conn.execute(
                "SELECT * FROM lighting.emergency_broadcast_targets WHERE broadcast_id = %s ORDER BY asset_id",
                (row["broadcast_id"],),
            ).fetchall()
            items.append(_serialize_broadcast(row, targets, now))
    return {"items": items}


@router.get("/emergency/broadcasts/{broadcast_id}")
@router.get("/emergency/broadcast/{broadcast_id}", include_in_schema=False)
def get_emergency_broadcast(
    broadcast_id: UUID,
    tenant_id: UUID = Header(..., alias="X-Tenant-Id"),
    site_id: UUID = Header(..., alias="X-Site-Id"),
    user: dict = Depends(current_user),
):
    now = datetime.now(timezone.utc)
    run_sync_expired_emergencies()
    with connection(dicts=True) as conn:
        require_scoped_roles(
            conn,
            user,
            tenant_id,
            site_id,
            ALL_READ_ROLES,
            action="EMERGENCY_READ",
            target=f"emergency:{broadcast_id}",
            category="emergency",
        )
        row = conn.execute(
            """
            SELECT * FROM lighting.emergency_broadcasts
            WHERE broadcast_id = %s AND tenant_id = %s AND site_id = %s
            """,
            (broadcast_id, tenant_id, site_id),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy phiên phát cảnh báo khẩn cấp")
        targets = conn.execute(
            "SELECT * FROM lighting.emergency_broadcast_targets WHERE broadcast_id = %s ORDER BY asset_id",
            (broadcast_id,),
        ).fetchall()
    return _serialize_broadcast(row, targets, now)


@router.post("/emergency/broadcasts/{broadcast_id}/cancel")
@router.post("/emergency/broadcast/{broadcast_id}/cancel", include_in_schema=False)
def cancel_emergency_broadcast(
    broadcast_id: UUID,
    body: EmergencyCancelRequest,
    tenant_id: UUID = Header(..., alias="X-Tenant-Id"),
    site_id: UUID = Header(..., alias="X-Site-Id"),
    x_mfa_code: str | None = Header(default=None, alias="X-MFA-Code"),
    user: dict = Depends(current_user),
):
    now = datetime.now(timezone.utc)
    mfa_code = body.mfaCode or _clean_mfa_before(x_mfa_code)
    run_sync_expired_emergencies()
    with connection(dicts=True) as conn, conn.transaction():
        require_scoped_roles(
            conn,
            user,
            tenant_id,
            site_id,
            {"OPERATOR"},
            action="EMERGENCY_CANCEL",
            target=f"emergency:{broadcast_id}",
            category="emergency",
        )
        row = conn.execute(
            """
            SELECT * FROM lighting.emergency_broadcasts
            WHERE broadcast_id = %s AND tenant_id = %s AND site_id = %s
            FOR UPDATE
            """,
            (broadcast_id, tenant_id, site_id),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy phiên phát cảnh báo khẩn cấp")
        if row["status"] != "active":
            raise HTTPException(
                status_code=409,
                detail=f"Phiên cảnh báo khẩn cấp không còn hoạt động (trạng thái: '{row['status']}')",
            )
        if _utc(row["expires_at"]) <= now:
            raise HTTPException(
                status_code=409,
                detail="Phiên cảnh báo khẩn cấp đã hết hạn TTL; không thể hủy thủ công",
            )
        if mfa_code is not None:
            secret_b32 = _user_mfa_secret(conn, user["user_id"])
            if not secret_b32 or not verify_totp(secret_b32, mfa_code):
                record_denied_audit(
                    tenant_id=tenant_id,
                    site_id=site_id,
                    category="emergency",
                    action="EMERGENCY_CANCEL_2FA_DENIED",
                    actor_id=user["user_id"],
                    requested_by=row["requested_by"],
                    approved_by=row["verified_by"],
                    executed_by=user["user_id"],
                    target=f"emergency:{broadcast_id}",
                    final_state="active",
                    reason="Invalid TOTP MFA code during emergency broadcast cancel",
                    correlation_id=broadcast_id,
                )
                raise HTTPException(status_code=403, detail="INVALID_MFA_CODE: Mã TOTP không hợp lệ")

        actor_uuid = UUID(user["user_id"])
        updated = conn.execute(
            """
            UPDATE lighting.emergency_broadcasts
            SET status = 'cancelled', ended_at = clock_timestamp(),
                ended_by = %s, end_reason = %s
            WHERE broadcast_id = %s
            RETURNING *
            """,
            (actor_uuid, body.reason.strip(), broadcast_id),
        ).fetchone()
        targets = conn.execute(
            "SELECT * FROM lighting.emergency_broadcast_targets WHERE broadcast_id = %s ORDER BY asset_id",
            (broadcast_id,),
        ).fetchall()
        restored_summary = []
        for t in targets:
            if t["state"] not in ACTIVE_TARGET_STATES:
                restored_summary.append({
                    "asset_id": str(t["asset_id"]),
                    "restore_mode": "already_terminal",
                    "target_state": t["state"],
                    "command_id": None,
                })
                continue
            res = _enqueue_restore_for_target(
                conn,
                broadcast=updated,
                asset_id=t["asset_id"],
                actor_id=actor_uuid,
                end_reason=f"CANCELLED: {body.reason.strip()}",
                now=now,
            )
            restored_summary.append({"asset_id": str(t["asset_id"]), **res})
        refreshed_targets = conn.execute(
            "SELECT * FROM lighting.emergency_broadcast_targets WHERE broadcast_id = %s ORDER BY asset_id",
            (broadcast_id,),
        ).fetchall()
        record_audit_event(
            conn,
            tenant_id=tenant_id,
            site_id=site_id,
            category="emergency",
            action="EMERGENCY_BROADCAST_CANCELLED",
            actor_id=actor_uuid,
            requested_by=row["requested_by"],
            approved_by=row["verified_by"],
            executed_by=actor_uuid,
            target=f"emergency:{broadcast_id}",
            policy_outcome="allowed",
            final_state="cancelled",
            reason=body.reason.strip(),
            correlation_id=broadcast_id,
            details={"mfa_verified": bool(mfa_code), "restored_targets": restored_summary},
        )
    return _serialize_broadcast(updated, refreshed_targets, now)


@router.get("/led/displays/{asset_id}/playback")
def get_led_display_playback(
    asset_id: UUID,
    tenant_id: UUID = Header(..., alias="X-Tenant-Id"),
    site_id: UUID = Header(..., alias="X-Site-Id"),
    user: dict = Depends(current_user),
):
    """Return authoritative CTL 03 playback state for an LED display (Emergency > Scheduled Playlist > Fallback)."""
    now = datetime.now(timezone.utc)
    run_sync_expired_emergencies()
    with connection(dicts=True) as conn:
        require_scoped_roles(
            conn,
            user,
            tenant_id,
            site_id,
            ALL_READ_ROLES,
            action="LED_PLAYBACK_READ",
            target=f"asset:{asset_id}",
            category="publication",
        )
        asset = conn.execute(
            """
            SELECT asset_id, asset_code, kind FROM lighting.assets
            WHERE asset_id = %s AND tenant_id = %s AND site_id = %s AND retired_at IS NULL
            """,
            (asset_id, tenant_id, site_id),
        ).fetchone()
        if asset is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy màn hình LED trong phạm vi được phép")
        if asset["kind"] != "led":
            raise HTTPException(status_code=422, detail="Tài sản không phải màn hình LED")

        active_emg = conn.execute(
            """
            SELECT b.*, t.state AS target_state, t.override_command_id
            FROM lighting.emergency_broadcasts b
            JOIN lighting.emergency_broadcast_targets t USING (broadcast_id)
            WHERE b.tenant_id = %s AND b.site_id = %s AND t.asset_id = %s
              AND b.status = 'active' AND b.expires_at > %s
              AND t.state IN ('queued', 'sent', 'acknowledged', 'active')
            ORDER BY b.activated_at DESC LIMIT 1
            """,
            (tenant_id, site_id, asset_id, now),
        ).fetchone()
        normal_pub = _active_normal_publication_for_asset(conn, tenant_id, site_id, asset_id, now)

    normal_summary = (
        {
            "publicationId": str(normal_pub["publication_id"]),
            "contentId": str(normal_pub["content_id"]),
            "manifestId": str(normal_pub["manifest_id"]),
            "title": normal_pub["title"],
            "version": normal_pub["version"],
            "contentHash": normal_pub["content_hash"],
            "startsAt": _utc(normal_pub["requested_start_at"]).isoformat(),
            "endsAt": _utc(normal_pub["expires_at"]).isoformat(),
            "files": (normal_pub["manifest_json"] or {}).get("files", []),
        }
        if normal_pub
        else None
    )

    if active_emg:
        remaining = max(0, int((_utc(active_emg["expires_at"]) - now).total_seconds()))
        return {
            "assetId": str(asset_id),
            "assetCode": asset["asset_code"],
            "mode": "emergency_override",
            "overrideActive": True,
            "activeEmergency": {
                "broadcastId": str(active_emg["broadcast_id"]),
                "title": active_emg["title"],
                "message": active_emg["message"],
                "severity": active_emg["severity"],
                "authorityName": active_emg["authority_name"],
                "reason": active_emg["reason"],
                "remainingTtlSeconds": remaining,
                "expiresAt": _utc(active_emg["expires_at"]).isoformat(),
                "deliveryState": active_emg["target_state"],
            },
            "preemptedPlaylist": normal_summary,
            "activePlaylist": None,
            "serverTime": now.isoformat(),
        }

    if normal_summary:
        started = _utc(normal_pub["requested_start_at"]) <= now
        return {
            "assetId": str(asset_id),
            "assetCode": asset["asset_code"],
            "mode": "active_playlist" if started else "scheduled_playlist",
            "overrideActive": False,
            "activeEmergency": None,
            "preemptedPlaylist": None,
            "activePlaylist": normal_summary,
            "serverTime": now.isoformat(),
        }

    return {
        "assetId": str(asset_id),
        "assetCode": asset["asset_code"],
        "mode": "fallback",
        "overrideActive": False,
        "activeEmergency": None,
        "preemptedPlaylist": None,
        "activePlaylist": None,
        "fallbackPolicyId": "default-safe-fallback",
        "serverTime": now.isoformat(),
    }
