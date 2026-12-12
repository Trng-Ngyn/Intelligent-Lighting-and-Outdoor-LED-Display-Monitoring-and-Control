"""OpenAPI 3.0.3 Assets and End-to-End Lighting Dimming Controls over real MQTT 5 outbox."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from typing import Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Query

from app.core.security import current_user

from .audit import record_audit_event, record_denied_audit, require_scoped_roles, user_roles_in_scope
from .db import Jsonb, connection, scope_clause
from .domain import OpenApiLightingDimRequest

router = APIRouter()


def _metric(details: dict[str, Any] | None, name: str):
    entry = (details or {}).get("metrics", {}).get(name, {})
    return entry.get("value") if entry.get("quality") in ("measured", "estimated") else None


def _asset_status(row: dict[str, Any], now: datetime) -> str:
    received = row.get("received_time")
    source = row.get("source_time")
    stale = max(30, int(row["heartbeat_s"]) * 3)
    if received is None or source is None or (now - received).total_seconds() > stale:
        return "offline"
    if (now - source).total_seconds() > stale or (source - now).total_seconds() > 60:
        return "offline"
    details = row.get("details") or {}
    faults = ("driver_fault_code", "cabinet_fault_code", "module_fault_code", "power_fault_code")
    if any(_metric(details, name) not in (None, 0, "", "OK", "NONE") for name in faults):
        return "degraded"
    return "online"


@router.get("/assets")
def list_assets(
    x_tenant_id: UUID | None = Header(default=None, alias="X-Tenant-Id"),
    x_site_id: UUID | None = Header(default=None, alias="X-Site-Id"),
    tenant_id: UUID | None = Query(default=None),
    site_id: UUID | None = Query(default=None),
    kind: Literal["lighting", "led", "gateway"] | None = Query(default=None),
    status: Literal["online", "offline", "degraded", "unknown"] | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    pageSize: int = Query(default=100, ge=1, le=200),
    user: dict = Depends(current_user),
):
    eff_tenant = x_tenant_id or tenant_id
    eff_site = x_site_id or site_id

    with connection(dicts=True) as conn:
        if eff_tenant is not None:
            roles = user_roles_in_scope(conn, user["user_id"], eff_tenant, eff_site)
            if not roles:
                record_denied_audit(
                    tenant_id=eff_tenant,
                    site_id=eff_site,
                    category="security",
                    action="ASSET_LIST",
                    actor_id=user["user_id"],
                    target=f"tenant:{eff_tenant}",
                    final_state="denied",
                    reason="Asset list requested outside authorized tenant/site scope",
                )
                raise HTTPException(status_code=403, detail="Ngoài phạm vi tenant/site được cấp quyền")

        clauses = ["a.retired_at IS NULL", scope_clause("a")]
        params: list[Any] = [UUID(user["user_id"])]
        if eff_tenant is not None:
            clauses.append("a.tenant_id = %s")
            params.append(eff_tenant)
        if eff_site is not None:
            clauses.append("a.site_id = %s")
            params.append(eff_site)
        if kind is not None:
            clauses.append("a.kind = %s")
            params.append(kind)

        rows = conn.execute(
            """
            SELECT a.tenant_id, a.site_id, a.asset_id, a.asset_code, a.device_id, a.kind,
                   a.parent_id, a.location_id, a.circuit_id, a.model, a.firmware,
                   a.energy_mode, a.heartbeat_s, a.commissioned_at, a.retired_at,
                   c.code AS circuit_code, l.name AS location_name, l.latitude, l.longitude,
                   t.source_time, t.received_time, t.power_w, t.metric_quality, t.details
            FROM lighting.assets a
            LEFT JOIN lighting.locations l USING (tenant_id, site_id, location_id)
            LEFT JOIN lighting.circuits c ON c.tenant_id=a.tenant_id AND c.site_id=a.site_id AND c.circuit_id=a.circuit_id
            LEFT JOIN LATERAL (
                SELECT source_time, received_time, power_w, metric_quality, details
                FROM (
                    (SELECT source_time, received_time, power_w, metric_quality, details
                     FROM lighting.telemetry_lighting x
                     WHERE x.tenant_id=a.tenant_id AND x.site_id=a.site_id AND x.asset_id=a.asset_id
                     ORDER BY source_time DESC LIMIT 1)
                    UNION ALL
                    (SELECT source_time, received_time, power_w, metric_quality, details
                     FROM lighting.telemetry_led x
                     WHERE x.tenant_id=a.tenant_id AND x.site_id=a.site_id AND x.asset_id=a.asset_id
                     ORDER BY source_time DESC LIMIT 1)
                ) latest ORDER BY source_time DESC LIMIT 1
            ) t ON true
            WHERE """ + " AND ".join(clauses) + """
            ORDER BY l.name NULLS LAST, a.asset_code
            """,
            params,
        ).fetchall()

    now = datetime.now(timezone.utc)
    items = []
    for row in rows:
        st = _asset_status(row, now)
        if status and st != status:
            continue
        brightness_key = "dimming_pct" if row["kind"] == "lighting" else "brightness_pct"
        brightness = _metric(row.get("details"), brightness_key)
        power_w = row["power_w"] if (row.get("metric_quality") or {}).get("power_w") in ("measured", "estimated") else None
        items.append({
            "asset_id": str(row["asset_id"]),
            "asset_code": row["asset_code"],
            "device_id": str(row["device_id"]),
            "tenant_id": str(row["tenant_id"]),
            "site_id": str(row["site_id"]),
            "kind": row["kind"],
            "parent_id": str(row["parent_id"]) if row["parent_id"] else None,
            "location_id": str(row["location_id"]) if row["location_id"] else None,
            "location_name": row["location_name"],
            "circuit_id": str(row["circuit_id"]) if row["circuit_id"] else None,
            "circuit_code": row["circuit_code"],
            "latitude": row["latitude"],
            "longitude": row["longitude"],
            "model": row["model"],
            "firmware": row["firmware"],
            "energy_mode": row["energy_mode"],
            "heartbeat_s": row["heartbeat_s"],
            "status": st,
            "brightness": brightness,
            "power_w": power_w,
            "last_seen": row["received_time"].isoformat() if row["received_time"] else None,
            "source_time": row["source_time"].isoformat() if row["source_time"] else None,
            "commissioned_at": row["commissioned_at"].isoformat() if row["commissioned_at"] else None,
            "retired_at": row["retired_at"].isoformat() if row["retired_at"] else None,
        })

    total = len(items)
    start = (page - 1) * pageSize
    paged = items[start : start + pageSize]
    return {"items": paged, "page": page, "page_size": pageSize, "total": total}


@router.get("/assets/{asset_id}")
def get_asset(
    asset_id: UUID,
    x_tenant_id: UUID | None = Header(default=None, alias="X-Tenant-Id"),
    x_site_id: UUID | None = Header(default=None, alias="X-Site-Id"),
    user: dict = Depends(current_user),
):
    with connection(dicts=True) as conn:
        if x_tenant_id is not None:
            roles = user_roles_in_scope(conn, user["user_id"], x_tenant_id, x_site_id)
            if not roles:
                raise HTTPException(status_code=403, detail="Ngoài phạm vi tenant/site được cấp quyền")
        clauses = ["a.asset_id = %s", "a.retired_at IS NULL", scope_clause("a")]
        params: list[Any] = [asset_id, UUID(user["user_id"])]
        if x_tenant_id is not None:
            clauses.append("a.tenant_id = %s")
            params.append(x_tenant_id)
        if x_site_id is not None:
            clauses.append("a.site_id = %s")
            params.append(x_site_id)
        row = conn.execute(
            "SELECT a.* FROM lighting.assets a WHERE " + " AND ".join(clauses),
            params,
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy tài sản trong phạm vi được phép")
    return {
        "asset_id": str(row["asset_id"]),
        "asset_code": row["asset_code"],
        "device_id": str(row["device_id"]),
        "tenant_id": str(row["tenant_id"]),
        "site_id": str(row["site_id"]),
        "kind": row["kind"],
        "parent_id": str(row["parent_id"]) if row["parent_id"] else None,
        "location_id": str(row["location_id"]) if row["location_id"] else None,
        "circuit_id": str(row["circuit_id"]) if row["circuit_id"] else None,
        "model": row["model"],
        "firmware": row["firmware"],
        "energy_mode": row["energy_mode"],
        "heartbeat_s": row["heartbeat_s"],
        "commissioned_at": row["commissioned_at"].isoformat() if row["commissioned_at"] else None,
        "retired_at": row["retired_at"].isoformat() if row["retired_at"] else None,
    }


@router.post("/controls/lighting/dim", status_code=202)
def set_lighting_dimming(
    body: OpenApiLightingDimRequest,
    x_tenant_id: UUID | None = Header(default=None, alias="X-Tenant-Id"),
    x_site_id: UUID | None = Header(default=None, alias="X-Site-Id"),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    user: dict = Depends(current_user),
):
    """OpenAPI 3.0.3 End-to-End Dimming API persisted into the real MQTT 5 Dispatcher outbox.

    HTTP 202 indicates backend acceptance and queueing into the durable MQTT outbox,
    never proof that physical actuation occurred (LGT 02, CTL 01).
    """
    idem_key = idempotency_key.strip() if idempotency_key else None
    if idempotency_key is not None and (not idem_key or len(idem_key) > 128):
        raise HTTPException(status_code=422, detail="Idempotency-Key không hợp lệ (1-128 ký tự)")

    brightness = body.target_brightness
    req_fingerprint = {
        "endpoint": "controls.lighting.dim",
        "asset_id": str(body.asset_id),
        "brightness": brightness,
        "priority": body.priority,
        "approval_ref": str(body.approval_ref) if body.approval_ref else None,
        "expires_in_seconds": body.expires_in_seconds,
        "policy_version": body.policy_version,
    }
    digest = hashlib.sha256(json.dumps(req_fingerprint, sort_keys=True).encode("utf-8")).hexdigest()
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(seconds=body.expires_in_seconds)

    with connection(dicts=True) as conn, conn.transaction():
        if idem_key:
            conn.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                (f"dim:{user['user_id']}:{idem_key}",),
            )
            saved = conn.execute(
                """
                SELECT request_hash, response FROM lighting.staging_requests
                WHERE user_id = %s AND idempotency_key = %s
                """,
                (UUID(user["user_id"]), idem_key),
            ).fetchone()
            if saved:
                if saved["request_hash"] != digest:
                    raise HTTPException(status_code=409, detail="Idempotency-Key đã dùng với nội dung lệnh khác")
                cached = dict(saved["response"])
                cached["duplicate"] = True
                return cached

        # Resolve asset and strictly enforce tenant/site scope & OPERATOR/ADMIN role
        asset = conn.execute(
            """
            SELECT a.*, b.field_site, b.device_type, b.device_code, b.command_mode
            FROM lighting.assets a
            LEFT JOIN lighting.ingestion_bindings b USING (tenant_id, site_id, asset_id)
            WHERE a.asset_id = %s AND a.retired_at IS NULL
            """,
            (body.asset_id,),
        ).fetchone()
        if asset is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy thiết bị chiếu sáng")

        if x_tenant_id is not None and asset["tenant_id"] != x_tenant_id:
            record_denied_audit(
                tenant_id=x_tenant_id,
                site_id=x_site_id,
                category="security",
                action="DIM_COMMAND",
                actor_id=user["user_id"],
                target=f"asset:{body.asset_id}",
                final_state="denied",
                reason="Asset tenant does not match X-Tenant-Id header",
            )
            raise HTTPException(status_code=403, detail="Thiết bị không thuộc tenant được chỉ định")
        if x_site_id is not None and asset["site_id"] != x_site_id:
            record_denied_audit(
                tenant_id=asset["tenant_id"],
                site_id=x_site_id,
                category="security",
                action="DIM_COMMAND",
                actor_id=user["user_id"],
                target=f"asset:{body.asset_id}",
                final_state="denied",
                reason="Asset site does not match X-Site-Id header",
            )
            raise HTTPException(status_code=403, detail="Thiết bị không thuộc site được chỉ định")

        require_scoped_roles(
            conn,
            user,
            asset["tenant_id"],
            asset["site_id"],
            {"OPERATOR"},
            action="DIM_COMMAND",
            target=f"asset:{body.asset_id}",
            category="control",
        )

        if asset["kind"] != "lighting":
            raise HTTPException(status_code=422, detail="Dimming chỉ áp dụng cho thiết bị chiếu sáng (kind='lighting')")
        if not asset.get("device_code"):
            raise HTTPException(status_code=422, detail="Thiết bị chưa có binding định tuyến MQTT")

        command_id = uuid4()
        batch_id = uuid4()
        conn.execute(
            """
            INSERT INTO lighting.staging_commands (
                command_id, batch_id, tenant_id, site_id, asset_id, user_id,
                brightness, state, expires_at, priority, approval_ref,
                policy_version, requested_reason
            )
            VALUES (%s,%s,%s,%s,%s,%s,%s,'queued',%s,%s,%s,%s,%s)
            """,
            (
                command_id, batch_id, asset["tenant_id"], asset["site_id"],
                asset["asset_id"], UUID(user["user_id"]), brightness, expires_at,
                body.priority, body.approval_ref, body.policy_version, body.reason,
            ),
        )
        response = {
            "command_id": str(command_id),
            "batch_id": str(batch_id),
            "asset_id": str(asset["asset_id"]),
            "asset_code": asset["asset_code"],
            "brightness": brightness,
            "brightness_pct": brightness,
            "publish_status": "published",
            "command_status": "pending",
            "status": "pending",
            "priority": body.priority,
            "correlation_id": str(command_id),
            "submitted_at": now.isoformat(),
            "expires_at": expires_at.isoformat(),
            "message": "Lệnh dimming đã được tiếp nhận vào hàng đợi MQTT outbox (HTTP 202 không phải bằng chứng thực thi vật lý)",
        }
        if idem_key:
            conn.execute(
                "INSERT INTO lighting.staging_requests VALUES (%s,%s,%s,%s,DEFAULT)",
                (UUID(user["user_id"]), idem_key, digest, Jsonb(response)),
            )
        conn.execute(
            "INSERT INTO lighting.staging_audit (user_id, action, batch_id, details) VALUES (%s,'DIM',%s,%s)",
            (
                UUID(user["user_id"]),
                batch_id,
                Jsonb({"command_id": str(command_id), "assets": [str(asset["asset_id"])], "brightness": brightness}),
            ),
        )
        record_audit_event(
            conn,
            tenant_id=asset["tenant_id"],
            site_id=asset["site_id"],
            category="control",
            action="LIGHTING_DIM_REQUESTED",
            actor_id=user["user_id"],
            requested_by=user["user_id"],
            executed_by=user["user_id"],
            target=f"asset:{asset['asset_id']}",
            policy_outcome="allowed",
            final_state="queued",
            reason=body.reason,
            correlation_id=command_id,
            details={
                "command_id": str(command_id),
                "asset_code": asset["asset_code"],
                "brightness_pct": brightness,
                "priority": body.priority,
                "expires_at": expires_at.isoformat(),
            },
        )
    return response


@router.get("/controls/lighting/commands/{command_id}")
def get_lighting_command(
    command_id: UUID,
    x_tenant_id: UUID | None = Header(default=None, alias="X-Tenant-Id"),
    x_site_id: UUID | None = Header(default=None, alias="X-Site-Id"),
    user: dict = Depends(current_user),
):
    """Query exact command lifecycle state (pending -> sent -> acknowledged -> executed -> verified/expired/rejected)."""
    with connection(dicts=True) as conn:
        row = conn.execute(
            """
            SELECT c.*, a.asset_code, a.device_id
            FROM lighting.staging_commands c
            JOIN lighting.assets a USING (tenant_id, site_id, asset_id)
            WHERE c.command_id = %s AND """ + scope_clause("a"),
            (command_id, UUID(user["user_id"])),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy lệnh điều khiển trong phạm vi được phép")
    if x_tenant_id is not None and row["tenant_id"] != x_tenant_id:
        raise HTTPException(status_code=403, detail="Lệnh không thuộc tenant yêu cầu")
    if x_site_id is not None and row["site_id"] != x_site_id:
        raise HTTPException(status_code=403, detail="Lệnh không thuộc site yêu cầu")

    raw_state = row["state"]
    openapi_status = "pending" if raw_state in ("queued", "sent") else raw_state
    result_data = row.get("result") or {}
    observed_raw = result_data.get("observed_value") if isinstance(result_data, dict) else None
    if observed_raw is None and raw_state == "verified":
        observed_raw = row["brightness"]
    observed_obj = (
        {"kind": "dimming_pct", "value": observed_raw}
        if observed_raw is not None and not isinstance(observed_raw, dict)
        else observed_raw
    )
    evidence_source = (
        "device_reported"
        if raw_state in ("acknowledged", "executed", "verified")
        else "none"
    )
    return {
        "command_id": str(row["command_id"]),
        "batch_id": str(row["batch_id"]),
        "asset_id": str(row["asset_id"]),
        "asset_code": row["asset_code"],
        "brightness": row["brightness"],
        "brightness_pct": row["brightness"],
        "priority": row.get("priority", "operator"),
        "status": openapi_status,
        "delivery_state": raw_state,
        "result": {
            "schema_version": 1,
            "message_type": "command.result",
            "tenant_id": str(row["tenant_id"]),
            "site_id": str(row["site_id"]),
            "command_id": str(row["command_id"]),
            "asset_id": str(row["asset_id"]),
            "device_id": str(row["device_id"]),
            "status": openapi_status,
            "reason": row["reason"],
            "observed_value": observed_obj,
            "evidence_source": evidence_source,
            "received_time": (row["verified_at"] or row["ack_at"] or row["updated_at"]).isoformat(),
        } if raw_state not in ("queued", "sent") else None,
        "created_at": row["created_at"].isoformat(),
        "sent_at": row["sent_at"].isoformat() if row["sent_at"] else None,
        "ack_at": row["ack_at"].isoformat() if row["ack_at"] else None,
        "verified_at": row["verified_at"].isoformat() if row["verified_at"] else None,
        "expires_at": row["expires_at"].isoformat(),
        "updated_at": row["updated_at"].isoformat(),
        "reason": row["reason"],
    }
