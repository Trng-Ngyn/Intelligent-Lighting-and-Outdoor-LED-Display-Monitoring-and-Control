"""Multi-tier LED Content & Playlist Approval State Machine (OpenAPI 3.0.3, DSP 02-04, PUB 01-04).

Lifecycle:
    draft -> review -> approved -> scheduled (-> active) -> expired
                                       |-> revoked
    (Reject in review -> draft; editing in review/approved invalidates approval -> draft)
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field

from app.core.security import current_user

from .audit import record_audit_event, record_denied_audit, require_scoped_roles
from .db import Jsonb, connection, secret
from .domain import (
    ContentCreate,
    ContentUpdate,
    PlaylistItem,
    can_transition_content,
    evaluate_content_validation,
    utc_dt,
)
from .security_utils import (
    compute_content_hash,
    compute_manifest_digest,
    sign_manifest,
    validate_iana_timezone,
)

router = APIRouter()

ALL_READ_ROLES = {"ADMIN", "OPERATOR", "CONTENT_AUTHOR", "CONTENT_APPROVER", "CONTENT_PUBLISHER", "AUDITOR"}


class SubmitApprovalRequest(BaseModel):
    note: str | None = Field(default=None, max_length=1000)


class ApprovalDecisionRequest(BaseModel):
    decision: Literal["approve", "reject"]
    comment: str | None = Field(default=None, max_length=2000)


class PublishRequest(BaseModel):
    scheduleMode: Literal["immediate", "scheduled"] = "scheduled"
    requestedStartAt: datetime | None = None
    idempotencyKey: str | None = Field(default=None, min_length=4, max_length=128)
    note: str | None = Field(default=None, max_length=1000)


class RevokeRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=1000)


def _utc(dt: datetime) -> datetime:
    return utc_dt(dt)


def _normalize_playlist(items: list[PlaylistItem] | list[dict[str, Any]]) -> list[dict[str, Any]]:
    result = []
    for idx, item in enumerate(items):
        raw = item.model_dump() if isinstance(item, PlaylistItem) else dict(item)
        raw["orderIndex"] = raw.get("orderIndex", idx)
        result.append(raw)
    result.sort(key=lambda x: x["orderIndex"])
    return result


def _validate_led_targets(conn, tenant_id: UUID, site_id: UUID, target_ids: list[str]) -> list[dict[str, Any]]:
    unique_ids = sorted(set(str(t) for t in target_ids))
    rows = conn.execute(
        """
        SELECT asset_id, asset_code, kind, tenant_id, site_id
        FROM lighting.assets
        WHERE tenant_id = %s AND site_id = %s AND asset_id = ANY(%s::uuid[]) AND retired_at IS NULL
        """,
        (tenant_id, site_id, unique_ids),
    ).fetchall()
    found = {str(r["asset_id"]): r for r in rows}
    missing = [tid for tid in unique_ids if tid not in found]
    if missing:
        raise HTTPException(
            status_code=422,
            detail=f"Target LED display không tồn tại hoặc ngoài phạm vi tenant/site: {missing}",
        )
    non_led = [tid for tid in unique_ids if found[tid]["kind"] != "led"]
    if non_led:
        raise HTTPException(
            status_code=422,
            detail=f"Nội dung LED chỉ áp dụng cho tài sản kind='led', không áp dụng cho: {non_led}",
        )
    return [found[tid] for tid in unique_ids]


def _run_content_validation(conn, content: dict[str, Any], now: datetime) -> dict[str, Any]:
    target_ids = [str(t) for t in (content.get("target_ids") or [])]
    rows = conn.execute(
        """
        SELECT asset_id, kind FROM lighting.assets
        WHERE tenant_id = %s AND site_id = %s AND asset_id = ANY(%s::uuid[]) AND retired_at IS NULL
        """,
        (content["tenant_id"], content["site_id"], target_ids),
    ).fetchall()
    valid_leds = {str(r["asset_id"]) for r in rows if r["kind"] == "led"}
    return evaluate_content_validation(content, valid_leds, now)


def _serialize_content(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "contentId": str(row["content_id"]),
        "tenantId": str(row["tenant_id"]),
        "siteId": str(row["site_id"]),
        "title": row["title"],
        "description": row["description"],
        "version": row["version"],
        "status": row["status"],
        "authorId": str(row["author_id"]),
        "mediaUri": row["media_uri"],
        "mediaType": row["media_type"],
        "fileSizeBytes": row["file_size_bytes"],
        "widthPx": row["width_px"],
        "heightPx": row["height_px"],
        "durationSec": row["duration_sec"],
        "playlistItems": row["playlist_items"] or [],
        "contentHash": row["content_hash"],
        "manifestDigest": row["manifest_digest"],
        "targetIds": [str(t) for t in (row["target_ids"] or [])],
        "startAt": _utc(row["start_at"]).isoformat(),
        "endAt": _utc(row["end_at"]).isoformat(),
        "timeZone": row["time_zone"],
        "brightnessPolicyId": row["brightness_policy_id"],
        "fallbackPolicyId": row["fallback_policy_id"],
        "contentRightsReference": row["content_rights_reference"],
        "malwareScanStatus": row["malware_scan_status"],
        "validationStatus": row["validation_status"],
        "validationResult": row["validation_result"],
        "validatedAt": _utc(row["validated_at"]).isoformat() if row["validated_at"] else None,
        "approvedBy": str(row["approved_by"]) if row["approved_by"] else None,
        "approvedAt": _utc(row["approved_at"]).isoformat() if row["approved_at"] else None,
        "activeApprovalId": str(row["active_approval_id"]) if row["active_approval_id"] else None,
        "revocationVersion": row["revocation_version"],
        "lastRejectionReason": row["last_rejection_reason"],
        "createdAt": _utc(row["created_at"]).isoformat(),
        "updatedAt": _utc(row["updated_at"]).isoformat(),
    }


def _serialize_approval(row: dict[str, Any], content_status: str | None = None) -> dict[str, Any]:
    data = {
        "approvalId": str(row["approval_id"]),
        "contentId": str(row["content_id"]),
        "contentVersion": row["content_version"],
        "contentHash": row["content_hash"],
        "manifestDigest": row["manifest_digest"],
        "authorId": str(row["author_id"]),
        "approverId": str(row["approver_id"]) if row["approver_id"] else None,
        "status": row["status"],
        "note": row["note"],
        "comment": row["comment"],
        "createdAt": _utc(row["created_at"]).isoformat(),
        "decidedAt": _utc(row["decided_at"]).isoformat() if row["decided_at"] else None,
    }
    if content_status is not None:
        data["contentStatus"] = content_status
    return data


def _serialize_publication(pub: dict[str, Any], targets: list[dict[str, Any]], content_status: str | None = None) -> dict[str, Any]:
    data = {
        "publicationId": str(pub["publication_id"]),
        "contentId": str(pub["content_id"]),
        "approvalId": str(pub["approval_id"]),
        "status": pub["status"],
        "manifestId": str(pub["manifest_id"]),
        "manifestSignature": pub["manifest_signature"],
        "manifest": pub["manifest_json"],
        "scheduleMode": pub["schedule_mode"],
        "requestedStartAt": _utc(pub["requested_start_at"]).isoformat(),
        "expiresAt": _utc(pub["expires_at"]).isoformat(),
        "publisherId": str(pub["publisher_id"]),
        "requestedAt": _utc(pub["requested_at"]).isoformat(),
        "completedAt": _utc(pub["completed_at"]).isoformat() if pub["completed_at"] else None,
        "perTargetResults": [
            {
                "targetId": str(t["asset_id"]),
                "commandId": str(t["command_id"]) if t["command_id"] else None,
                "status": t["status"],
                "message": t["message"],
                "updatedAt": _utc(t["updated_at"]).isoformat() if t["updated_at"] else None,
            }
            for t in targets
        ],
    }
    if content_status is not None:
        data["contentStatus"] = content_status
    return data


def sync_expired_contents(conn) -> list[dict[str, Any]]:
    """Transition all past-end_at LED contents to 'expired' and enqueue MQTT fallback commands.

    Called both synchronously by API handlers and periodically by the MQTT Dispatcher loop.
    """
    expired_rows = conn.execute(
        """
        UPDATE lighting.led_contents
        SET status = 'expired', updated_at = clock_timestamp()
        WHERE status IN ('draft', 'review', 'approved', 'scheduled', 'active')
          AND end_at <= clock_timestamp()
        RETURNING content_id, tenant_id, site_id, author_id, approved_by, target_ids,
                  fallback_policy_id, version, end_at
        """
    ).fetchall()
    if not expired_rows:
        return []

    now = datetime.now(timezone.utc)
    for row in expired_rows:
        cid = row["content_id"]
        # Invalidate any pending approvals for expired content
        conn.execute(
            """
            UPDATE lighting.led_approvals
            SET status = 'invalidated', decided_at = clock_timestamp(),
                comment = COALESCE(comment, 'Content schedule expired')
            WHERE content_id = %s AND status = 'pending'
            """,
            (cid,),
        )
        # Expire active/scheduled publications and enqueue expire_manifest MQTT commands
        pubs = conn.execute(
            """
            UPDATE lighting.led_publications
            SET status = 'expired', completed_at = clock_timestamp()
            WHERE content_id = %s AND status IN ('requested', 'distributing', 'ready', 'active')
            RETURNING publication_id, manifest_id, publisher_id
            """,
            (cid,),
        ).fetchall()
        for pub in pubs:
            conn.execute(
                """
                UPDATE lighting.led_publication_targets
                SET status = 'expired', message = 'Content expired; switching to approved fallback',
                    updated_at = clock_timestamp()
                WHERE publication_id = %s AND status NOT IN ('revoked', 'failed')
                """,
                (pub["publication_id"],),
            )
            for target_str in (row["target_ids"] or []):
                cmd_id = uuid4()
                payload = {
                    "command_id": str(cmd_id),
                    "action": "EXPIRE_MANIFEST",
                    "manifest_id": str(pub["manifest_id"]),
                    "content_id": str(cid),
                    "fallback_policy_id": row["fallback_policy_id"],
                    "reason": "Content schedule reached end_at; switch to approved fallback",
                    "issued_at": now.isoformat(),
                    "expires_at": int((now + timedelta(seconds=120)).timestamp()),
                }
                conn.execute(
                    """
                    INSERT INTO lighting.led_commands
                      (command_id, tenant_id, site_id, asset_id, user_id, command_type,
                       priority, reference_id, payload, expires_at)
                    VALUES (%s,%s,%s,%s,%s,'expire_manifest','schedule',%s,%s,clock_timestamp()+interval '120 seconds')
                    """,
                    (
                        cmd_id,
                        row["tenant_id"],
                        row["site_id"],
                        UUID(str(target_str)),
                        pub["publisher_id"],
                        pub["publication_id"],
                        Jsonb(payload),
                    ),
                )
        record_audit_event(
            conn,
            tenant_id=row["tenant_id"],
            site_id=row["site_id"],
            category="publication",
            action="CONTENT_EXPIRED",
            actor_id=row["approved_by"] or row["author_id"],
            requested_by=row["author_id"],
            approved_by=row["approved_by"],
            target=f"content:{cid}",
            policy_outcome="allowed",
            final_state="expired",
            reason="Automatic transition on schedule end_at expiry (PUB 02)",
            details={"version": row["version"], "expired_publications": len(pubs)},
        )
    return expired_rows


def run_sync_expired_contents() -> list[dict[str, Any]]:
    """Run content expiry sync in its own committed transaction so HTTP 403/409/422 never rolls back expirations."""
    with connection(dicts=True) as sync_conn, sync_conn.transaction():
        return sync_expired_contents(sync_conn)


def _load_content_in_scope(conn, content_id: UUID, tenant_id: UUID, site_id: UUID) -> dict[str, Any]:
    row = conn.execute(
        """
        SELECT * FROM lighting.led_contents
        WHERE content_id = %s AND tenant_id = %s AND site_id = %s
        """,
        (content_id, tenant_id, site_id),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy nội dung LED trong phạm vi được phép")
    return row


@router.post("/content", status_code=201)
def create_content(
    body: ContentCreate,
    tenant_id: UUID = Header(..., alias="X-Tenant-Id"),
    site_id: UUID = Header(..., alias="X-Site-Id"),
    user: dict = Depends(current_user),
):
    try:
        validate_iana_timezone(body.timeZone)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    now = datetime.now(timezone.utc)
    start_at = _utc(body.startAt)
    end_at = _utc(body.endAt)
    if start_at >= end_at:
        raise HTTPException(status_code=422, detail="startAt phải nhỏ hơn endAt")
    if end_at <= now:
        raise HTTPException(status_code=422, detail="endAt phải ở tương lai; không thể tạo nội dung đã hết hạn")

    target_strs = sorted(set(str(t) for t in body.targetIds))
    playlist_items = _normalize_playlist(body.playlistItems)
    content_hash = compute_content_hash(
        body.mediaUri, body.mediaType, body.fileSizeBytes, body.widthPx, body.heightPx, body.durationSec, playlist_items
    )
    manifest_digest = compute_manifest_digest(
        content_hash=content_hash,
        version=1,
        target_ids=target_strs,
        start_at=start_at.isoformat(),
        end_at=end_at.isoformat(),
        time_zone=body.timeZone,
        brightness_policy_id=body.brightnessPolicyId,
        fallback_policy_id=body.fallbackPolicyId,
    )
    content_id = uuid4()

    with connection(dicts=True) as conn, conn.transaction():
        require_scoped_roles(
            conn,
            user,
            tenant_id,
            site_id,
            {"CONTENT_AUTHOR"},
            action="CONTENT_CREATE",
            target=f"site:{site_id}",
            category="publication",
        )
        _validate_led_targets(conn, tenant_id, site_id, target_strs)
        row = conn.execute(
            """
            INSERT INTO lighting.led_contents (
                content_id, tenant_id, site_id, title, description, version, status,
                author_id, media_uri, media_type, file_size_bytes, width_px, height_px,
                duration_sec, playlist_items, content_hash, manifest_digest, target_ids,
                start_at, end_at, time_zone, brightness_policy_id, fallback_policy_id,
                content_rights_reference, malware_scan_status
            )
            VALUES (
                %s,%s,%s,%s,%s,1,'draft',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,
                %s,%s,%s,%s,%s,%s,%s
            )
            RETURNING *
            """,
            (
                content_id, tenant_id, site_id, body.title.strip(), body.description,
                UUID(user["user_id"]), body.mediaUri, body.mediaType, body.fileSizeBytes,
                body.widthPx, body.heightPx, body.durationSec, Jsonb(playlist_items),
                content_hash, manifest_digest, Jsonb(target_strs), start_at, end_at,
                body.timeZone, body.brightnessPolicyId, body.fallbackPolicyId,
                body.contentRightsReference, body.malwareScanStatus,
            ),
        ).fetchone()
        record_audit_event(
            conn,
            tenant_id=tenant_id,
            site_id=site_id,
            category="publication",
            action="CONTENT_CREATED",
            actor_id=user["user_id"],
            requested_by=user["user_id"],
            target=f"content:{content_id}",
            policy_outcome="allowed",
            final_state="draft",
            details={"version": 1, "content_hash": content_hash, "targets": target_strs},
        )
    return _serialize_content(row)


@router.get("/content")
def list_content(
    tenant_id: UUID = Header(..., alias="X-Tenant-Id"),
    site_id: UUID = Header(..., alias="X-Site-Id"),
    status: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    pageSize: int = Query(default=20, ge=1, le=100),
    user: dict = Depends(current_user),
):
    normalized_status = "draft" if status == "drafted" else status
    run_sync_expired_contents()
    with connection(dicts=True) as conn:
        require_scoped_roles(
            conn,
            user,
            tenant_id,
            site_id,
            ALL_READ_ROLES,
            action="CONTENT_LIST",
            target=f"site:{site_id}",
            category="publication",
        )
        params: list[Any] = [tenant_id, site_id]
        where = "WHERE tenant_id = %s AND site_id = %s"
        if normalized_status:
            where += " AND status = %s"
            params.append(normalized_status)
        total = conn.execute(f"SELECT count(*) AS cnt FROM lighting.led_contents {where}", params).fetchone()["cnt"]
        rows = conn.execute(
            f"""
            SELECT * FROM lighting.led_contents
            {where}
            ORDER BY updated_at DESC
            LIMIT %s OFFSET %s
            """,
            [*params, pageSize, (page - 1) * pageSize],
        ).fetchall()
    return {
        "items": [_serialize_content(r) for r in rows],
        "page": page,
        "pageSize": pageSize,
        "total": total,
    }


@router.get("/content/{content_id}")
def get_content(
    content_id: UUID,
    tenant_id: UUID = Header(..., alias="X-Tenant-Id"),
    site_id: UUID = Header(..., alias="X-Site-Id"),
    user: dict = Depends(current_user),
):
    run_sync_expired_contents()
    with connection(dicts=True) as conn:
        require_scoped_roles(
            conn,
            user,
            tenant_id,
            site_id,
            ALL_READ_ROLES,
            action="CONTENT_READ",
            target=f"content:{content_id}",
            category="publication",
        )
        row = _load_content_in_scope(conn, content_id, tenant_id, site_id)
        latest_approval = conn.execute(
            "SELECT * FROM lighting.led_approvals WHERE content_id = %s ORDER BY created_at DESC LIMIT 1",
            (content_id,),
        ).fetchone()
        latest_pub = conn.execute(
            "SELECT * FROM lighting.led_publications WHERE content_id = %s ORDER BY requested_at DESC LIMIT 1",
            (content_id,),
        ).fetchone()
        pub_targets = (
            conn.execute(
                "SELECT * FROM lighting.led_publication_targets WHERE publication_id = %s ORDER BY asset_id",
                (latest_pub["publication_id"],),
            ).fetchall()
            if latest_pub
            else []
        )
    data = _serialize_content(row)
    data["latestApproval"] = _serialize_approval(latest_approval) if latest_approval else None
    data["latestPublication"] = _serialize_publication(latest_pub, pub_targets) if latest_pub else None
    return data


@router.patch("/content/{content_id}")
def update_content(
    content_id: UUID,
    body: ContentUpdate,
    tenant_id: UUID = Header(..., alias="X-Tenant-Id"),
    site_id: UUID = Header(..., alias="X-Site-Id"),
    user: dict = Depends(current_user),
):
    updates = body.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(status_code=422, detail="Cần ít nhất một trường để cập nhật")

    run_sync_expired_contents()
    with connection(dicts=True) as conn, conn.transaction():
        roles = require_scoped_roles(
            conn,
            user,
            tenant_id,
            site_id,
            {"CONTENT_AUTHOR"},
            action="CONTENT_UPDATE",
            target=f"content:{content_id}",
            category="publication",
        )
        current = _load_content_in_scope(conn, content_id, tenant_id, site_id)
        if "ADMIN" not in roles and str(current["author_id"]) != str(user["user_id"]):
            record_denied_audit(
                tenant_id=tenant_id,
                site_id=site_id,
                category="security",
                action="CONTENT_UPDATE",
                actor_id=user["user_id"],
                target=f"content:{content_id}",
                final_state=current["status"],
                reason="Only the content author or ADMIN may edit this draft",
            )
            raise HTTPException(status_code=403, detail="Chỉ tác giả tạo nội dung hoặc ADMIN mới được chỉnh sửa")

        if current["status"] not in ("draft", "review", "approved", "failed"):
            raise HTTPException(
                status_code=409,
                detail=f"Không thể chỉnh sửa nội dung ở trạng thái '{current['status']}'; hãy thu hồi hoặc tạo bản mới",
            )

        title = updates.get("title", current["title"]).strip()
        description = updates.get("description", current["description"])
        media_uri = updates.get("mediaUri", current["media_uri"])
        media_type = updates.get("mediaType", current["media_type"])
        file_size = updates.get("fileSizeBytes", current["file_size_bytes"])
        width_px = updates.get("widthPx", current["width_px"])
        height_px = updates.get("heightPx", current["height_px"])
        duration_sec = updates.get("durationSec", current["duration_sec"])
        playlist_items = (
            _normalize_playlist(body.playlistItems)
            if "playlistItems" in updates and body.playlistItems is not None
            else (current["playlist_items"] or [])
        )
        target_strs = (
            sorted(set(str(t) for t in body.targetIds))
            if "targetIds" in updates and body.targetIds is not None
            else [str(t) for t in (current["target_ids"] or [])]
        )
        _validate_led_targets(conn, tenant_id, site_id, target_strs)

        start_at = _utc(updates["startAt"]) if "startAt" in updates else _utc(current["start_at"])
        end_at = _utc(updates["endAt"]) if "endAt" in updates else _utc(current["end_at"])
        if start_at >= end_at:
            raise HTTPException(status_code=422, detail="startAt phải nhỏ hơn endAt")
        if end_at <= datetime.now(timezone.utc):
            raise HTTPException(status_code=422, detail="endAt phải ở tương lai")

        tz_name = updates.get("timeZone", current["time_zone"])
        try:
            validate_iana_timezone(tz_name)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))

        brightness_policy = updates.get("brightnessPolicyId", current["brightness_policy_id"])
        fallback_policy = updates.get("fallbackPolicyId", current["fallback_policy_id"])
        rights_ref = updates.get("contentRightsReference", current["content_rights_reference"])
        malware_status = updates.get("malwareScanStatus", current["malware_scan_status"])

        new_version = current["version"] + 1
        new_hash = compute_content_hash(
            media_uri, media_type, file_size, width_px, height_px, duration_sec, playlist_items
        )
        new_digest = compute_manifest_digest(
            content_hash=new_hash,
            version=new_version,
            target_ids=target_strs,
            start_at=start_at.isoformat(),
            end_at=end_at.isoformat(),
            time_zone=tz_name,
            brightness_policy_id=brightness_policy,
            fallback_policy_id=fallback_policy,
        )

        # PUB 01: Any material update invalidates existing pending/approved approvals and returns to draft.
        invalidated = current["status"] in ("review", "approved")
        if invalidated:
            conn.execute(
                """
                UPDATE lighting.led_approvals
                SET status = 'invalidated', decided_at = clock_timestamp(),
                    comment = COALESCE(comment, 'Invalidated due to content/target/schedule/policy edit (PUB 01)')
                WHERE content_id = %s AND status IN ('pending', 'approved')
                """,
                (content_id,),
            )

        updated = conn.execute(
            """
            UPDATE lighting.led_contents
            SET title=%s, description=%s, version=%s, status='draft',
                media_uri=%s, media_type=%s, file_size_bytes=%s, width_px=%s, height_px=%s,
                duration_sec=%s, playlist_items=%s, content_hash=%s, manifest_digest=%s,
                target_ids=%s, start_at=%s, end_at=%s, time_zone=%s,
                brightness_policy_id=%s, fallback_policy_id=%s, content_rights_reference=%s,
                malware_scan_status=%s, validation_status='pending', validation_result=NULL,
                validated_at=NULL, approved_by=NULL, approved_at=NULL,
                active_approval_id=NULL, approved_manifest_digest=NULL,
                updated_at=clock_timestamp()
            WHERE content_id = %s
            RETURNING *
            """,
            (
                title, description, new_version, media_uri, media_type, file_size, width_px, height_px,
                duration_sec, Jsonb(playlist_items), new_hash, new_digest, Jsonb(target_strs),
                start_at, end_at, tz_name, brightness_policy, fallback_policy, rights_ref,
                malware_status, content_id,
            ),
        ).fetchone()
        record_audit_event(
            conn,
            tenant_id=tenant_id,
            site_id=site_id,
            category="approval" if invalidated else "publication",
            action="APPROVAL_INVALIDATED" if invalidated else "CONTENT_UPDATED",
            actor_id=user["user_id"],
            requested_by=user["user_id"],
            target=f"content:{content_id}",
            policy_outcome="allowed",
            final_state="draft",
            reason="Previous approval invalidated due to edit (PUB 01)" if invalidated else "Draft updated",
            details={"old_version": current["version"], "new_version": new_version, "manifest_digest": new_digest},
        )
    return _serialize_content(updated)


@router.post("/content/{content_id}/validate")
def validate_content(
    content_id: UUID,
    tenant_id: UUID = Header(..., alias="X-Tenant-Id"),
    site_id: UUID = Header(..., alias="X-Site-Id"),
    user: dict = Depends(current_user),
):
    now = datetime.now(timezone.utc)
    run_sync_expired_contents()
    with connection(dicts=True) as conn, conn.transaction():
        require_scoped_roles(
            conn,
            user,
            tenant_id,
            site_id,
            {"CONTENT_AUTHOR"},
            action="CONTENT_VALIDATE",
            target=f"content:{content_id}",
            category="publication",
        )
        current = _load_content_in_scope(conn, content_id, tenant_id, site_id)
        if current["status"] not in ("draft", "failed"):
            raise HTTPException(
                status_code=409,
                detail=f"Chỉ có thể kiểm tra hợp lệ khi nội dung đang ở trạng thái draft (hiện tại: {current['status']})",
            )
        result = _run_content_validation(conn, current, now)
        v_status = "passed" if result["passed"] else "failed"
        conn.execute(
            """
            UPDATE lighting.led_contents
            SET validation_status=%s, validation_result=%s, malware_scan_status=%s,
                validated_at=%s, updated_at=clock_timestamp()
            WHERE content_id = %s
            """,
            (v_status, Jsonb(result), result["malwareScanStatus"], now, content_id),
        )
        record_audit_event(
            conn,
            tenant_id=tenant_id,
            site_id=site_id,
            category="publication",
            action="CONTENT_VALIDATED",
            actor_id=user["user_id"],
            target=f"content:{content_id}",
            policy_outcome="allowed" if result["passed"] else "denied",
            final_state=current["status"],
            reason="Validation passed" if result["passed"] else "Validation failed (DSP 02)",
            details={"passed": result["passed"], "checks": result["checks"]},
        )
    return result


@router.post("/content/{content_id}/submit-approval", status_code=202)
def submit_approval(
    content_id: UUID,
    body: SubmitApprovalRequest | None = None,
    tenant_id: UUID = Header(..., alias="X-Tenant-Id"),
    site_id: UUID = Header(..., alias="X-Site-Id"),
    user: dict = Depends(current_user),
):
    note = body.note if body else None
    now = datetime.now(timezone.utc)
    run_sync_expired_contents()
    with connection(dicts=True) as conn, conn.transaction():
        roles = require_scoped_roles(
            conn,
            user,
            tenant_id,
            site_id,
            {"CONTENT_AUTHOR"},
            action="APPROVAL_SUBMIT",
            target=f"content:{content_id}",
            category="approval",
        )
        current = _load_content_in_scope(conn, content_id, tenant_id, site_id)
        if "ADMIN" not in roles and str(current["author_id"]) != str(user["user_id"]):
            record_denied_audit(
                tenant_id=tenant_id,
                site_id=site_id,
                category="security",
                action="APPROVAL_SUBMIT",
                actor_id=user["user_id"],
                target=f"content:{content_id}",
                final_state=current["status"],
                reason="Only content author or ADMIN may submit for approval",
            )
            raise HTTPException(status_code=403, detail="Chỉ tác giả tạo nội dung hoặc ADMIN mới được gửi duyệt")

        if not can_transition_content(current["status"], "review"):
            raise HTTPException(
                status_code=409,
                detail=f"Chỉ nội dung ở trạng thái 'draft' mới được gửi duyệt (hiện tại: '{current['status']}')",
            )

        # Enforce media/rights/malware/target validation before entering Review (TC-04).
        validation = _run_content_validation(conn, current, now)
        v_status = "passed" if validation["passed"] else "failed"
        conn.execute(
            """
            UPDATE lighting.led_contents
            SET validation_status=%s, validation_result=%s, malware_scan_status=%s,
                validated_at=%s, updated_at=clock_timestamp()
            WHERE content_id = %s
            """,
            (v_status, Jsonb(validation), validation["malwareScanStatus"], now, content_id),
        )
        if not validation["passed"]:
            failed_names = [c["name"] for c in validation["checks"] if not c["passed"]]
            record_denied_audit(
                tenant_id=tenant_id,
                site_id=site_id,
                category="approval",
                action="APPROVAL_SUBMIT_BLOCKED",
                actor_id=user["user_id"],
                target=f"content:{content_id}",
                final_state="draft",
                reason=f"Content validation failed: {failed_names}",
                details={"checks": validation["checks"]},
            )
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "CONTENT_VALIDATION_FAILED",
                    "message": "Nội dung không đạt kiểm tra hợp lệ; không thể gửi duyệt",
                    "failedChecks": [c for c in validation["checks"] if not c["passed"]],
                },
            )

        approval_id = uuid4()
        approval = conn.execute(
            """
            INSERT INTO lighting.led_approvals (
                approval_id, content_id, tenant_id, site_id, content_version,
                content_hash, manifest_digest, author_id, status, note
            )
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'pending',%s)
            RETURNING *
            """,
            (
                approval_id, content_id, tenant_id, site_id, current["version"],
                current["content_hash"], current["manifest_digest"],
                current["author_id"], note,
            ),
        ).fetchone()
        conn.execute(
            """
            UPDATE lighting.led_contents
            SET status = 'review', active_approval_id = %s, updated_at = clock_timestamp()
            WHERE content_id = %s
            """,
            (approval_id, content_id),
        )
        record_audit_event(
            conn,
            tenant_id=tenant_id,
            site_id=site_id,
            category="approval",
            action="APPROVAL_SUBMITTED",
            actor_id=user["user_id"],
            requested_by=current["author_id"],
            target=f"content:{content_id}",
            policy_outcome="allowed",
            final_state="review",
            reason=note,
            details={"approval_id": str(approval_id), "version": current["version"]},
        )
    return _serialize_approval(approval, content_status="review")


@router.get("/approvals")
def list_approvals(
    tenant_id: UUID = Header(..., alias="X-Tenant-Id"),
    site_id: UUID = Header(..., alias="X-Site-Id"),
    status: str | None = Query(default=None),
    user: dict = Depends(current_user),
):
    run_sync_expired_contents()
    with connection(dicts=True) as conn:
        require_scoped_roles(
            conn,
            user,
            tenant_id,
            site_id,
            {"CONTENT_APPROVER", "CONTENT_AUTHOR", "AUDITOR"},
            action="APPROVAL_LIST",
            target=f"site:{site_id}",
            category="approval",
        )
        params: list[Any] = [tenant_id, site_id]
        where = "WHERE a.tenant_id = %s AND a.site_id = %s"
        if status:
            where += " AND a.status = %s"
            params.append(status)
        rows = conn.execute(
            f"""
            SELECT a.*, c.status AS content_status
            FROM lighting.led_approvals a
            JOIN lighting.led_contents c USING (content_id)
            {where}
            ORDER BY a.created_at DESC
            LIMIT 200
            """,
            params,
        ).fetchall()
    return {"items": [_serialize_approval(r, content_status=r["content_status"]) for r in rows]}


@router.get("/approvals/{approval_id}")
def get_approval(
    approval_id: UUID,
    tenant_id: UUID = Header(..., alias="X-Tenant-Id"),
    site_id: UUID = Header(..., alias="X-Site-Id"),
    user: dict = Depends(current_user),
):
    run_sync_expired_contents()
    with connection(dicts=True) as conn:
        require_scoped_roles(
            conn,
            user,
            tenant_id,
            site_id,
            {"CONTENT_APPROVER", "CONTENT_AUTHOR", "AUDITOR"},
            action="APPROVAL_READ",
            target=f"approval:{approval_id}",
            category="approval",
        )
        row = conn.execute(
            """
            SELECT a.*, c.status AS content_status
            FROM lighting.led_approvals a
            JOIN lighting.led_contents c USING (content_id)
            WHERE a.approval_id = %s AND a.tenant_id = %s AND a.site_id = %s
            """,
            (approval_id, tenant_id, site_id),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy yêu cầu phê duyệt trong phạm vi được phép")
    return _serialize_approval(row, content_status=row["content_status"])


@router.post("/approvals/{approval_id}/decision")
def decide_approval(
    approval_id: UUID,
    body: ApprovalDecisionRequest,
    tenant_id: UUID = Header(..., alias="X-Tenant-Id"),
    site_id: UUID = Header(..., alias="X-Site-Id"),
    user: dict = Depends(current_user),
):
    run_sync_expired_contents()
    with connection(dicts=True) as conn, conn.transaction():
        require_scoped_roles(
            conn,
            user,
            tenant_id,
            site_id,
            {"CONTENT_APPROVER"},
            action="APPROVAL_DECIDE",
            target=f"approval:{approval_id}",
            category="approval",
        )
        approval = conn.execute(
            """
            SELECT * FROM lighting.led_approvals
            WHERE approval_id = %s AND tenant_id = %s AND site_id = %s
            FOR UPDATE
            """,
            (approval_id, tenant_id, site_id),
        ).fetchone()
        if approval is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy yêu cầu phê duyệt")

        content = _load_content_in_scope(conn, approval["content_id"], tenant_id, site_id)

        # DSP 03 HARD RULE: Self-approval is strictly prohibited (even for ADMIN).
        if str(user["user_id"]) == str(approval["author_id"]) or str(user["user_id"]) == str(content["author_id"]):
            record_denied_audit(
                tenant_id=tenant_id,
                site_id=site_id,
                category="security",
                action="SELF_APPROVAL_PROHIBITED",
                actor_id=user["user_id"],
                requested_by=content["author_id"],
                target=f"content:{content['content_id']}",
                final_state=content["status"],
                reason="DSP 03 prohibits an author from approving or deciding their own LED content",
                details={"approval_id": str(approval_id)},
            )
            raise HTTPException(
                status_code=403,
                detail="Cấm tự phê duyệt (DSP 03): Người phê duyệt bắt buộc phải khác tác giả tạo nội dung",
            )

        if approval["status"] != "pending":
            raise HTTPException(
                status_code=409,
                detail=f"Yêu cầu phê duyệt đã được xử lý hoặc mất hiệu lực (trạng thái: '{approval['status']}')",
            )

        if content["status"] != "review":
            raise HTTPException(
                status_code=409,
                detail=f"Nội dung không còn ở trạng thái 'review' (hiện tại: '{content['status']}')",
            )

        if (
            approval["content_version"] != content["version"]
            or approval["manifest_digest"] != content["manifest_digest"]
        ):
            raise HTTPException(
                status_code=409,
                detail="APPROVAL_INVALIDATED: Nội dung/lịch/đích phát đã thay đổi so với bản gửi duyệt",
            )

        now = datetime.now(timezone.utc)
        if _utc(content["end_at"]) <= now:
            raise HTTPException(status_code=409, detail="CONTENT_EXPIRED: Nội dung đã quá hạn hiển thị")

        approver_uuid = UUID(user["user_id"])
        if body.decision == "approve":
            decided = conn.execute(
                """
                UPDATE lighting.led_approvals
                SET status = 'approved', approver_id = %s, comment = %s, decided_at = clock_timestamp()
                WHERE approval_id = %s
                RETURNING *
                """,
                (approver_uuid, body.comment, approval_id),
            ).fetchone()
            conn.execute(
                """
                UPDATE lighting.led_contents
                SET status = 'approved', approved_by = %s, approved_at = clock_timestamp(),
                    active_approval_id = %s, approved_manifest_digest = %s,
                    last_rejection_reason = NULL, updated_at = clock_timestamp()
                WHERE content_id = %s
                """,
                (approver_uuid, approval_id, content["manifest_digest"], content["content_id"]),
            )
            new_content_status = "approved"
            audit_action = "APPROVAL_APPROVED"
        else:
            decided = conn.execute(
                """
                UPDATE lighting.led_approvals
                SET status = 'rejected', approver_id = %s, comment = %s, decided_at = clock_timestamp()
                WHERE approval_id = %s
                RETURNING *
                """,
                (approver_uuid, body.comment, approval_id),
            ).fetchone()
            conn.execute(
                """
                UPDATE lighting.led_contents
                SET status = 'draft', approved_by = NULL, approved_at = NULL,
                    approved_manifest_digest = NULL, last_rejection_reason = %s,
                    updated_at = clock_timestamp()
                WHERE content_id = %s
                """,
                (body.comment or "Rejected by approver", content["content_id"]),
            )
            new_content_status = "draft"
            audit_action = "APPROVAL_REJECTED"

        record_audit_event(
            conn,
            tenant_id=tenant_id,
            site_id=site_id,
            category="approval",
            action=audit_action,
            actor_id=approver_uuid,
            requested_by=content["author_id"],
            approved_by=approver_uuid,
            target=f"content:{content['content_id']}",
            policy_outcome="allowed",
            final_state=new_content_status,
            reason=body.comment,
            details={
                "approval_id": str(approval_id),
                "decision": body.decision,
                "version": content["version"],
                "manifest_digest": content["manifest_digest"],
            },
        )
    return _serialize_approval(decided, content_status=new_content_status)


@router.post("/content/{content_id}/publish", status_code=202)
def publish_content(
    content_id: UUID,
    body: PublishRequest,
    tenant_id: UUID = Header(..., alias="X-Tenant-Id"),
    site_id: UUID = Header(..., alias="X-Site-Id"),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    user: dict = Depends(current_user),
):
    idem_key = (idempotency_key or body.idempotencyKey or "").strip() or None
    now = datetime.now(timezone.utc)
    run_sync_expired_contents()

    with connection(dicts=True) as conn, conn.transaction():
        require_scoped_roles(
            conn,
            user,
            tenant_id,
            site_id,
            {"OPERATOR", "CONTENT_PUBLISHER"},
            action="CONTENT_PUBLISH",
            target=f"content:{content_id}",
            category="publication",
        )

        if idem_key:
            conn.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                (f"pub:{tenant_id}:{site_id}:{user['user_id']}:{idem_key}",),
            )
            existing_pub = conn.execute(
                """
                SELECT * FROM lighting.led_publications
                WHERE tenant_id = %s AND site_id = %s AND publisher_id = %s AND idempotency_key = %s
                """,
                (tenant_id, site_id, UUID(user["user_id"]), idem_key),
            ).fetchone()
            if existing_pub:
                if existing_pub["content_id"] != content_id:
                    raise HTTPException(status_code=409, detail="Idempotency-Key đã dùng cho nội dung khác")
                targets = conn.execute(
                    "SELECT * FROM lighting.led_publication_targets WHERE publication_id = %s ORDER BY asset_id",
                    (existing_pub["publication_id"],),
                ).fetchall()
                cur = _load_content_in_scope(conn, content_id, tenant_id, site_id)
                return _serialize_publication(existing_pub, targets, content_status=cur["status"])

        content = _load_content_in_scope(conn, content_id, tenant_id, site_id)

        if content["status"] == "expired":
            raise HTTPException(
                status_code=409,
                detail="CONTENT_EXPIRED: Nội dung đã hết hạn và không được phép kích hoạt lại (Annex C)",
            )
        if content["status"] != "approved":
            raise HTTPException(
                status_code=409,
                detail=f"Chỉ nội dung đã ở trạng thái 'approved' mới được lên lịch phát (hiện tại: '{content['status']}')",
            )

        # Verify immutable approval binding (DSP 03, PUB 01)
        approval = conn.execute(
            """
            SELECT * FROM lighting.led_approvals
            WHERE approval_id = %s AND content_id = %s AND status = 'approved'
            """,
            (content["active_approval_id"], content_id),
        ).fetchone()
        if approval is None or str(approval["approver_id"]) == str(content["author_id"]):
            raise HTTPException(
                status_code=409,
                detail="APPROVAL_INVALIDATED: Thiếu bản ghi phê duyệt độc lập hợp lệ (DSP 03)",
            )

        recomputed_digest = compute_manifest_digest(
            content_hash=content["content_hash"],
            version=content["version"],
            target_ids=[str(t) for t in content["target_ids"]],
            start_at=_utc(content["start_at"]).isoformat(),
            end_at=_utc(content["end_at"]).isoformat(),
            time_zone=content["time_zone"],
            brightness_policy_id=content["brightness_policy_id"],
            fallback_policy_id=content["fallback_policy_id"],
        )
        if (
            recomputed_digest != content["approved_manifest_digest"]
            or recomputed_digest != approval["manifest_digest"]
            or approval["content_version"] != content["version"]
        ):
            raise HTTPException(
                status_code=409,
                detail="APPROVAL_INVALIDATED: Gói nội dung đã bị thay đổi sau khi phê duyệt (PUB 01)",
            )

        end_at = _utc(content["end_at"])
        if end_at <= now:
            raise HTTPException(status_code=409, detail="CONTENT_EXPIRED: Nội dung đã hết hạn trước khi phân phối")

        requested_start = (
            _utc(body.requestedStartAt)
            if body.requestedStartAt is not None
            else (now if body.scheduleMode == "immediate" else _utc(content["start_at"]))
        )
        if requested_start >= end_at:
            raise HTTPException(status_code=422, detail="requestedStartAt phải nhỏ hơn thời gian hết hạn endAt")

        target_strs = [str(t) for t in content["target_ids"]]
        _validate_led_targets(conn, tenant_id, site_id, target_strs)

        publication_id = uuid4()
        manifest_id = uuid4()
        publisher_uuid = UUID(user["user_id"])

        playlist_files = [
            {
                "item_id": item.get("itemId"),
                "title": item.get("title"),
                "media_uri": item.get("mediaUri"),
                "media_type": item.get("mediaType"),
                "sha256": item.get("sha256") or content["content_hash"],
                "size_bytes": item.get("fileSizeBytes"),
                "width_px": item.get("widthPx"),
                "height_px": item.get("heightPx"),
                "duration_sec": item.get("durationSec"),
                "transition": item.get("transition", "cut"),
                "order_index": item.get("orderIndex", 0),
            }
            for item in (content["playlist_items"] or [])
        ] or [
            {
                "item_id": str(content_id),
                "title": content["title"],
                "media_uri": content["media_uri"],
                "media_type": content["media_type"],
                "sha256": content["content_hash"],
                "size_bytes": content["file_size_bytes"],
                "width_px": content["width_px"],
                "height_px": content["height_px"],
                "duration_sec": content["duration_sec"],
                "transition": "cut",
                "order_index": 0,
            }
        ]

        manifest_body = {
            "schema_version": 1,
            "manifest_id": str(manifest_id),
            "publication_id": str(publication_id),
            "content_id": str(content_id),
            "tenant_id": str(tenant_id),
            "site_id": str(site_id),
            "version": content["version"],
            "content_hash": content["content_hash"],
            "manifest_digest": recomputed_digest,
            "approval_id": str(approval["approval_id"]),
            "author_id": str(content["author_id"]),
            "approver_id": str(approval["approver_id"]),
            "publisher_id": str(publisher_uuid),
            "target_ids": target_strs,
            "files": playlist_files,
            "starts_at": requested_start.isoformat(),
            "ends_at": end_at.isoformat(),
            "time_zone": content["time_zone"],
            "brightness_policy": content["brightness_policy_id"],
            "fallback_policy": content["fallback_policy_id"],
            "revocation_version": content["revocation_version"],
            "schedule_mode": body.scheduleMode,
        }
        signing_key = secret("SIGNING_SECRET", "staging-default-signing-key")
        signature = sign_manifest(signing_key, manifest_body)
        manifest_body["signature"] = signature

        pub = conn.execute(
            """
            INSERT INTO lighting.led_publications (
                publication_id, content_id, approval_id, tenant_id, site_id,
                manifest_id, content_version, content_hash, manifest_signature,
                manifest_json, schedule_mode, requested_start_at, expires_at,
                status, publisher_id, idempotency_key, note
            )
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'distributing',%s,%s,%s)
            RETURNING *
            """,
            (
                publication_id, content_id, approval["approval_id"], tenant_id, site_id,
                manifest_id, content["version"], content["content_hash"], signature,
                Jsonb(manifest_body), body.scheduleMode, requested_start, end_at,
                publisher_uuid, idem_key, body.note,
            ),
        ).fetchone()

        target_rows = []
        for target_str in target_strs:
            target_uuid = UUID(target_str)
            cmd_id = uuid4()
            mqtt_payload = {
                "command_id": str(cmd_id),
                "action": "ACTIVATE_MANIFEST",
                "priority": "schedule",
                "approval_ref": str(approval["approval_id"]),
                "manifest_id": str(manifest_id),
                "publication_id": str(publication_id),
                "content_id": str(content_id),
                "version": content["version"],
                "sha256": content["content_hash"],
                "manifest_signature": signature,
                "starts_at": requested_start.isoformat(),
                "ends_at": end_at.isoformat(),
                "time_zone": content["time_zone"],
                "brightness_policy": content["brightness_policy_id"],
                "fallback_policy": content["fallback_policy_id"],
                "revocation_version": content["revocation_version"],
                "files": playlist_files,
                "issued_at": now.isoformat(),
                "expires_at": int(end_at.timestamp()),
            }
            conn.execute(
                """
                INSERT INTO lighting.led_commands
                  (command_id, tenant_id, site_id, asset_id, user_id, command_type,
                   priority, reference_id, payload, expires_at)
                VALUES (%s,%s,%s,%s,%s,'activate_manifest','schedule',%s,%s,%s)
                """,
                (cmd_id, tenant_id, site_id, target_uuid, publisher_uuid, publication_id, Jsonb(mqtt_payload), end_at),
            )
            t_row = conn.execute(
                """
                INSERT INTO lighting.led_publication_targets
                  (publication_id, asset_id, command_id, status, message)
                VALUES (%s,%s,%s,'pending','Queued for signed MQTT distribution')
                RETURNING *
                """,
                (publication_id, target_uuid, cmd_id),
            ).fetchone()
            target_rows.append(t_row)

        conn.execute(
            """
            UPDATE lighting.led_contents
            SET status = 'scheduled', updated_at = clock_timestamp()
            WHERE content_id = %s
            """,
            (content_id,),
        )
        record_audit_event(
            conn,
            tenant_id=tenant_id,
            site_id=site_id,
            category="publication",
            action="CONTENT_PUBLISHED",
            actor_id=publisher_uuid,
            requested_by=content["author_id"],
            approved_by=approval["approver_id"],
            executed_by=publisher_uuid,
            target=f"content:{content_id}",
            policy_outcome="allowed",
            final_state="scheduled",
            reason=body.note or f"Published manifest {manifest_id} ({body.scheduleMode})",
            details={
                "publication_id": str(publication_id),
                "manifest_id": str(manifest_id),
                "approval_id": str(approval["approval_id"]),
                "targets": target_strs,
            },
        )
    return _serialize_publication(pub, target_rows, content_status="scheduled")


@router.post("/content/{content_id}/revoke", status_code=202)
def revoke_content(
    content_id: UUID,
    body: RevokeRequest,
    tenant_id: UUID = Header(..., alias="X-Tenant-Id"),
    site_id: UUID = Header(..., alias="X-Site-Id"),
    user: dict = Depends(current_user),
):
    now = datetime.now(timezone.utc)
    run_sync_expired_contents()
    with connection(dicts=True) as conn, conn.transaction():
        require_scoped_roles(
            conn,
            user,
            tenant_id,
            site_id,
            {"OPERATOR", "CONTENT_PUBLISHER", "CONTENT_APPROVER"},
            action="CONTENT_REVOKE",
            target=f"content:{content_id}",
            category="publication",
        )
        content = _load_content_in_scope(conn, content_id, tenant_id, site_id)
        if content["status"] not in ("approved", "scheduled", "active"):
            raise HTTPException(
                status_code=409,
                detail=f"Chỉ có thể thu hồi nội dung ở trạng thái approved/scheduled/active (hiện tại: '{content['status']}')",
            )
        new_rev = content["revocation_version"] + 1
        actor_uuid = UUID(user["user_id"])

        conn.execute(
            """
            UPDATE lighting.led_contents
            SET status = 'revoked', revocation_version = %s, updated_at = clock_timestamp()
            WHERE content_id = %s
            """,
            (new_rev, content_id),
        )
        pub = conn.execute(
            """
            UPDATE lighting.led_publications
            SET status = 'revoked', revoke_reason = %s, revoked_by = %s,
                revoked_at = clock_timestamp(), completed_at = clock_timestamp()
            WHERE content_id = %s AND status IN ('requested', 'distributing', 'ready', 'active')
            RETURNING *
            """,
            (body.reason, actor_uuid, content_id),
        ).fetchone()

        target_rows = []
        target_strs = [str(t) for t in content["target_ids"]]
        for target_str in target_strs:
            target_uuid = UUID(target_str)
            cmd_id = uuid4()
            mqtt_payload = {
                "command_id": str(cmd_id),
                "action": "REVOKE_MANIFEST",
                "priority": "approved_override",
                "content_id": str(content_id),
                "manifest_id": str(pub["manifest_id"]) if pub else None,
                "revocation_version": new_rev,
                "fallback_policy": content["fallback_policy_id"],
                "reason": body.reason,
                "issued_at": now.isoformat(),
                "expires_at": int((now + timedelta(seconds=300)).timestamp()),
            }
            conn.execute(
                """
                INSERT INTO lighting.led_commands
                  (command_id, tenant_id, site_id, asset_id, user_id, command_type,
                   priority, reference_id, payload, expires_at)
                VALUES (%s,%s,%s,%s,%s,'revoke_manifest','approved_override',%s,%s,clock_timestamp()+interval '300 seconds')
                """,
                (
                    cmd_id, tenant_id, site_id, target_uuid, actor_uuid,
                    pub["publication_id"] if pub else content_id, Jsonb(mqtt_payload),
                ),
            )
            if pub:
                t_row = conn.execute(
                    """
                    UPDATE lighting.led_publication_targets
                    SET status = 'revoked', command_id = %s,
                        message = %s, updated_at = clock_timestamp()
                    WHERE publication_id = %s AND asset_id = %s
                    RETURNING *
                    """,
                    (cmd_id, f"Revoked: {body.reason}", pub["publication_id"], target_uuid),
                ).fetchone()
                if t_row:
                    target_rows.append(t_row)

        record_audit_event(
            conn,
            tenant_id=tenant_id,
            site_id=site_id,
            category="publication",
            action="CONTENT_REVOKED",
            actor_id=actor_uuid,
            requested_by=content["author_id"],
            approved_by=content["approved_by"],
            executed_by=actor_uuid,
            target=f"content:{content_id}",
            policy_outcome="allowed",
            final_state="revoked",
            reason=body.reason,
            details={"revocation_version": new_rev, "targets": target_strs},
        )

    if pub:
        return _serialize_publication(pub, target_rows, content_status="revoked")
    return {
        "publicationId": str(uuid4()),
        "contentId": str(content_id),
        "status": "revoked",
        "contentStatus": "revoked",
        "revocationVersion": new_rev,
        "requestedAt": now.isoformat(),
        "completedAt": now.isoformat(),
        "perTargetResults": [
            {"targetId": tid, "status": "revoked", "message": f"Revoked: {body.reason}"}
            for tid in target_strs
        ],
    }


@router.get("/publications")
def list_publications(
    tenant_id: UUID = Header(..., alias="X-Tenant-Id"),
    site_id: UUID = Header(..., alias="X-Site-Id"),
    user: dict = Depends(current_user),
):
    run_sync_expired_contents()
    with connection(dicts=True) as conn:
        require_scoped_roles(
            conn,
            user,
            tenant_id,
            site_id,
            ALL_READ_ROLES,
            action="PUBLICATION_LIST",
            target=f"site:{site_id}",
            category="publication",
        )
        pubs = conn.execute(
            """
            SELECT p.*, c.status AS content_status
            FROM lighting.led_publications p
            JOIN lighting.led_contents c USING (content_id)
            WHERE p.tenant_id = %s AND p.site_id = %s
            ORDER BY p.requested_at DESC
            LIMIT 100
            """,
            (tenant_id, site_id),
        ).fetchall()
        items = []
        for pub in pubs:
            targets = conn.execute(
                "SELECT * FROM lighting.led_publication_targets WHERE publication_id = %s ORDER BY asset_id",
                (pub["publication_id"],),
            ).fetchall()
            items.append(_serialize_publication(pub, targets, content_status=pub["content_status"]))
    return {"items": items}


@router.get("/publications/{publication_id}")
def get_publication(
    publication_id: UUID,
    tenant_id: UUID = Header(..., alias="X-Tenant-Id"),
    site_id: UUID = Header(..., alias="X-Site-Id"),
    user: dict = Depends(current_user),
):
    run_sync_expired_contents()
    with connection(dicts=True) as conn:
        require_scoped_roles(
            conn,
            user,
            tenant_id,
            site_id,
            ALL_READ_ROLES,
            action="PUBLICATION_READ",
            target=f"publication:{publication_id}",
            category="publication",
        )
        pub = conn.execute(
            """
            SELECT p.*, c.status AS content_status
            FROM lighting.led_publications p
            JOIN lighting.led_contents c USING (content_id)
            WHERE p.publication_id = %s AND p.tenant_id = %s AND p.site_id = %s
            """,
            (publication_id, tenant_id, site_id),
        ).fetchone()
        if pub is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy bản ghi xuất bản")
        targets = conn.execute(
            "SELECT * FROM lighting.led_publication_targets WHERE publication_id = %s ORDER BY asset_id",
            (publication_id,),
        ).fetchall()
    return _serialize_publication(pub, targets, content_status=pub["content_status"])
