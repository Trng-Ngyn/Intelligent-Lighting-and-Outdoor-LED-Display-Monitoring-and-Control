"""Append-only hash-chained audit logging and scoped RBAC enforcement (SEC 02, SEC 04)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException

from .db import Jsonb, connection
from .security_utils import GENESIS_AUDIT_HASH, canonical_json, sha256_hex


def _compute_audit_hash(prev_hash: str, record: dict[str, Any]) -> str:
    material = {"prev_hash": prev_hash, "record": record}
    return sha256_hex(canonical_json(material))


def record_audit_event(
    conn,
    *,
    tenant_id: UUID | str,
    site_id: UUID | str | None,
    category: str,
    action: str,
    actor_id: UUID | str,
    target: str,
    policy_outcome: str,
    final_state: str | None = None,
    reason: str | None = None,
    requested_by: UUID | str | None = None,
    approved_by: UUID | str | None = None,
    executed_by: UUID | str | None = None,
    correlation_id: UUID | str | None = None,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Append a tamper-evident hash-chained audit record inside the caller's connection/transaction."""
    event_id = uuid4()
    corr_id = UUID(str(correlation_id)) if correlation_id else uuid4()
    tenant_uuid = UUID(str(tenant_id))
    site_uuid = UUID(str(site_id)) if site_id is not None else None
    actor_uuid = UUID(str(actor_id))
    req_uuid = UUID(str(requested_by)) if requested_by is not None else None
    app_uuid = UUID(str(approved_by)) if approved_by is not None else None
    exe_uuid = UUID(str(executed_by)) if executed_by is not None else None
    now = datetime.now(timezone.utc)
    payload_details = details or {}

    # Serialize chain appends so prev_hash forms an unbroken linear chain.
    conn.execute("SELECT pg_advisory_xact_lock(260077)")
    prev_row = conn.execute(
        "SELECT event_hash FROM lighting.audit_events ORDER BY seq DESC LIMIT 1"
    ).fetchone()
    prev_hash = prev_row["event_hash"] if isinstance(prev_row, dict) else (prev_row[0] if prev_row else GENESIS_AUDIT_HASH)

    canonical_record = {
        "event_id": str(event_id),
        "tenant_id": str(tenant_uuid),
        "site_id": str(site_uuid) if site_uuid else None,
        "category": category,
        "action": action,
        "actor_id": str(actor_uuid),
        "requested_by": str(req_uuid) if req_uuid else None,
        "approved_by": str(app_uuid) if app_uuid else None,
        "executed_by": str(exe_uuid) if exe_uuid else None,
        "target": target,
        "policy_outcome": policy_outcome,
        "final_state": final_state,
        "reason": reason,
        "correlation_id": str(corr_id),
        "details": payload_details,
        "created_at": now.isoformat(),
    }
    event_hash = _compute_audit_hash(prev_hash, canonical_record)

    conn.execute(
        """
        INSERT INTO lighting.audit_events (
            event_id, tenant_id, site_id, category, action, actor_id,
            requested_by, approved_by, executed_by, target, policy_outcome,
            final_state, reason, correlation_id, details, prev_hash, event_hash, created_at
        )
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
        """,
        (
            event_id, tenant_uuid, site_uuid, category, action, actor_uuid,
            req_uuid, app_uuid, exe_uuid, target, policy_outcome,
            final_state, reason, corr_id, Jsonb(payload_details),
            prev_hash, event_hash, now,
        ),
    )
    return {
        "eventId": str(event_id),
        "actorId": str(actor_uuid),
        "action": action,
        "target": target,
        "tenantId": str(tenant_uuid),
        "siteId": str(site_uuid) if site_uuid else None,
        "timestamp": now.isoformat(),
        "policyOutcome": policy_outcome,
        "finalState": final_state,
        "reason": reason,
        "correlationId": str(corr_id),
        "eventHash": event_hash,
    }


def record_denied_audit(**kwargs: Any) -> None:
    """Persist a DENIED audit event on a standalone connection so rollbacks never erase security denials."""
    with connection(dicts=True) as audit_conn, audit_conn.transaction():
        record_audit_event(audit_conn, policy_outcome="denied", **kwargs)


def verify_audit_chain(conn, tenant_id: UUID | None = None) -> dict[str, Any]:
    """Verify SHA-256 hash linkage across lighting.audit_events to detect tampering (SEC 04)."""
    rows = conn.execute(
        """
        SELECT seq, event_id, tenant_id, site_id, category, action, actor_id,
               requested_by, approved_by, executed_by, target, policy_outcome,
               final_state, reason, correlation_id, details, prev_hash, event_hash, created_at
        FROM lighting.audit_events
        ORDER BY seq ASC
        """
    ).fetchall()
    expected_prev = GENESIS_AUDIT_HASH
    checked = 0
    for row in rows:
        if row["prev_hash"] != expected_prev:
            return {
                "valid": False,
                "checked_events": checked,
                "tampered_event_id": str(row["event_id"]),
                "reason": "Broken prev_hash chain link",
            }
        canonical_record = {
            "event_id": str(row["event_id"]),
            "tenant_id": str(row["tenant_id"]),
            "site_id": str(row["site_id"]) if row["site_id"] else None,
            "category": row["category"],
            "action": row["action"],
            "actor_id": str(row["actor_id"]),
            "requested_by": str(row["requested_by"]) if row["requested_by"] else None,
            "approved_by": str(row["approved_by"]) if row["approved_by"] else None,
            "executed_by": str(row["executed_by"]) if row["executed_by"] else None,
            "target": row["target"],
            "policy_outcome": row["policy_outcome"],
            "final_state": row["final_state"],
            "reason": row["reason"],
            "correlation_id": str(row["correlation_id"]),
            "details": row["details"] or {},
            "created_at": row["created_at"].astimezone(timezone.utc).isoformat(),
        }
        recomputed = _compute_audit_hash(expected_prev, canonical_record)
        if recomputed != row["event_hash"]:
            return {
                "valid": False,
                "checked_events": checked,
                "tampered_event_id": str(row["event_id"]),
                "reason": "Event payload hash mismatch",
            }
        expected_prev = row["event_hash"]
        if tenant_id is None or row["tenant_id"] == tenant_id:
            checked += 1
    return {
        "valid": True,
        "checked_events": checked,
        "total_chain_events": len(rows),
        "head_hash": expected_prev,
    }


def user_roles_in_scope(
    conn,
    user_id: UUID | str,
    tenant_id: UUID,
    site_id: UUID | None = None,
) -> set[str]:
    """Return all RBAC roles assigned to user_id in the specified tenant (and optional site)."""
    if site_id is not None:
        rows = conn.execute(
            """
            SELECT role_code FROM lighting.users_roles
            WHERE user_id = %s AND tenant_id = %s AND site_id = %s
            """,
            (UUID(str(user_id)), tenant_id, site_id),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT DISTINCT role_code FROM lighting.users_roles
            WHERE user_id = %s AND tenant_id = %s
            """,
            (UUID(str(user_id)), tenant_id),
        ).fetchall()
    return {r["role_code"] if isinstance(r, dict) else r[0] for r in rows}


def require_scoped_roles(
    conn,
    user: dict[str, Any],
    tenant_id: UUID,
    site_id: UUID | None,
    allowed_roles: set[str] | tuple[str, ...],
    *,
    action: str,
    target: str,
    category: str = "security",
    allow_admin: bool = True,
) -> set[str]:
    """Enforce both tenant/site scope isolation and RBAC role membership; audit every denial."""
    scoped_roles = user_roles_in_scope(conn, user["user_id"], tenant_id, site_id)
    if not scoped_roles:
        record_denied_audit(
            tenant_id=tenant_id,
            site_id=site_id,
            category=category,
            action=action,
            actor_id=user["user_id"],
            target=target,
            final_state="denied",
            reason="Outside authorized tenant/site scope",
        )
        raise HTTPException(
            status_code=403,
            detail="Không đủ quyền hoặc ngoài phạm vi tenant/site được cấp phép",
        )
    permitted = set(allowed_roles)
    if allow_admin:
        permitted.add("ADMIN")
    if not (scoped_roles & permitted):
        record_denied_audit(
            tenant_id=tenant_id,
            site_id=site_id,
            category=category,
            action=action,
            actor_id=user["user_id"],
            target=target,
            final_state="denied",
            reason=f"Missing required role; required one of {sorted(permitted)}, had {sorted(scoped_roles)}",
        )
        raise HTTPException(
            status_code=403,
            detail="Vai trò của bạn không được phép thực hiện thao tác này trong phạm vi hiện tại",
        )
    return scoped_roles
