"""Administration (RBAC roles, multi-user provisioning) and Tamper-Evident Audit APIs (SEC 02, SEC 04)."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field, field_validator

from app.core.config import settings
from app.core.security import current_user

from .audit import record_audit_event, require_scoped_roles, verify_audit_chain
from .db import connection
from .domain import strip_str_before, utc_dt
from .security_utils import (
    ROLE_CATALOG,
    VALID_ROLES,
    build_otpauth_uri,
    generate_totp_secret,
    hash_password,
)

router = APIRouter()


class UserCreateRequest(BaseModel):
    username: str = Field(min_length=3, max_length=80, pattern=r"^[A-Za-z0-9_.-]+$")
    password: str = Field(min_length=12, max_length=256)
    display_name: str = Field(min_length=1, max_length=120)
    roles: list[str] = Field(min_length=1, max_length=6)
    site_ids: list[UUID] = Field(min_length=1, max_length=50)
    enable_mfa: bool = False

    @field_validator("username", "display_name", mode="before")
    @classmethod
    def _clean_user_strings(cls, value: Any) -> Any:
        return strip_str_before(value)


def _clean_query_filter(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return None if not cleaned or cleaned.lower() == "all" else cleaned


class RoleAssignmentRequest(BaseModel):
    roles: list[str] = Field(min_length=1, max_length=6)
    site_ids: list[UUID] = Field(min_length=1, max_length=50)


@router.get("/roles")
def list_roles(user: dict = Depends(current_user)):
    """List RBAC roles and their explicit permission catalog (OpenAPI 3.0.3)."""
    return ROLE_CATALOG


@router.post("/users", status_code=201)
def create_user(
    body: UserCreateRequest,
    tenant_id: UUID = Header(..., alias="X-Tenant-Id"),
    user: dict = Depends(current_user),
):
    invalid_roles = [r for r in body.roles if r not in VALID_ROLES]
    if invalid_roles:
        raise HTTPException(status_code=422, detail=f"Vai trò RBAC không hợp lệ: {invalid_roles}")

    user_id = uuid4()
    pwd_hash = hash_password(body.password)
    mfa_secret = generate_totp_secret() if body.enable_mfa else None
    unique_roles = sorted(set(body.roles))
    unique_sites = sorted(set(body.site_ids), key=str)

    with connection(dicts=True) as conn, conn.transaction():
        require_scoped_roles(
            conn,
            user,
            tenant_id,
            None,
            {"ADMIN"},
            action="USER_CREATE",
            target=f"user:{body.username}",
            category="admin",
        )
        existing = conn.execute(
            "SELECT 1 FROM lighting.users WHERE username = %s",
            (body.username,),
        ).fetchone()
        if existing:
            raise HTTPException(status_code=409, detail="Username đã tồn tại")

        conn.execute(
            """
            INSERT INTO lighting.users
              (user_id, username, display_name, password_hash, mfa_secret, mfa_enabled)
            VALUES (%s,%s,%s,%s,%s,%s)
            """,
            (user_id, body.username, body.display_name.strip(), pwd_hash, mfa_secret, body.enable_mfa),
        )
        for site_id in unique_sites:
            for role in unique_roles:
                conn.execute(
                    """
                    INSERT INTO lighting.users_roles (tenant_id, site_id, user_id, role_code)
                    VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING
                    """,
                    (tenant_id, site_id, user_id, role),
                )
        record_audit_event(
            conn,
            tenant_id=tenant_id,
            site_id=unique_sites[0] if len(unique_sites) == 1 else None,
            category="admin",
            action="USER_CREATED",
            actor_id=user["user_id"],
            requested_by=user["user_id"],
            approved_by=user["user_id"],
            executed_by=user["user_id"],
            target=f"user:{user_id}",
            policy_outcome="allowed",
            final_state="active",
            correlation_id=user_id,
            details={
                "username": body.username,
                "roles": unique_roles,
                "site_ids": [str(s) for s in unique_sites],
                "mfa_enabled": body.enable_mfa,
            },
        )

    result: dict[str, Any] = {
        "user_id": str(user_id),
        "username": body.username,
        "display_name": body.display_name.strip(),
        "tenant_id": str(tenant_id),
        "site_ids": [str(s) for s in unique_sites],
        "roles": unique_roles,
        "mfa_enabled": body.enable_mfa,
    }
    if mfa_secret:
        result["mfa_secret"] = mfa_secret
        result["otpauth_uri"] = build_otpauth_uri(mfa_secret, body.username)
    return result


@router.get("/users")
def list_users(
    tenant_id: UUID = Header(..., alias="X-Tenant-Id"),
    user: dict = Depends(current_user),
):
    with connection(dicts=True) as conn:
        require_scoped_roles(
            conn,
            user,
            tenant_id,
            None,
            {"ADMIN", "AUDITOR"},
            action="USER_LIST",
            target=f"tenant:{tenant_id}",
            category="admin",
        )
        rows = conn.execute(
            """
            SELECT u.user_id, u.username, u.display_name, u.mfa_enabled, u.is_active, u.created_at,
                   array_agg(DISTINCT ur.role_code ORDER BY ur.role_code) AS roles,
                   array_agg(DISTINCT ur.site_id::text ORDER BY ur.site_id::text) AS site_ids
            FROM lighting.users u
            JOIN lighting.users_roles ur ON ur.user_id = u.user_id AND ur.tenant_id = %s
            GROUP BY u.user_id
            ORDER BY u.created_at DESC
            """,
            (tenant_id,),
        ).fetchall()
    return {
        "items": [
            {
                "user_id": str(r["user_id"]),
                "username": r["username"],
                "display_name": r["display_name"],
                "mfa_enabled": r["mfa_enabled"],
                "is_active": r["is_active"],
                "roles": r["roles"] or [],
                "site_ids": r["site_ids"] or [],
                "created_at": r["created_at"].isoformat(),
            }
            for r in rows
        ]
    }


@router.put("/users/{user_id}/roles")
def assign_user_roles(
    user_id: UUID,
    body: RoleAssignmentRequest,
    tenant_id: UUID = Header(..., alias="X-Tenant-Id"),
    user: dict = Depends(current_user),
):
    """Assign RBAC roles to a user within tenant/site scope (OpenAPI 3.0.3)."""
    invalid_roles = [r for r in body.roles if r not in VALID_ROLES]
    if invalid_roles:
        raise HTTPException(status_code=422, detail=f"Vai trò RBAC không hợp lệ: {invalid_roles}")

    unique_roles = sorted(set(body.roles))
    unique_sites = sorted(set(body.site_ids), key=str)

    with connection(dicts=True) as conn, conn.transaction():
        require_scoped_roles(
            conn,
            user,
            tenant_id,
            None,
            {"ADMIN"},
            action="USER_ROLE_ASSIGN",
            target=f"user:{user_id}",
            category="admin",
        )
        exists = conn.execute(
            """
            SELECT 1 FROM lighting.users WHERE user_id = %s
            UNION ALL
            SELECT 1 FROM lighting.users_roles WHERE user_id = %s
            LIMIT 1
            """,
            (user_id, user_id),
        ).fetchone()
        if not exists:
            raise HTTPException(status_code=404, detail="Không tìm thấy người dùng")

        conn.execute(
            "DELETE FROM lighting.users_roles WHERE tenant_id = %s AND user_id = %s",
            (tenant_id, user_id),
        )
        for site_id in unique_sites:
            for role in unique_roles:
                conn.execute(
                    """
                    INSERT INTO lighting.users_roles (tenant_id, site_id, user_id, role_code)
                    VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING
                    """,
                    (tenant_id, site_id, user_id, role),
                )
        record_audit_event(
            conn,
            tenant_id=tenant_id,
            site_id=unique_sites[0] if len(unique_sites) == 1 else None,
            category="admin",
            action="USER_ROLES_UPDATED",
            actor_id=user["user_id"],
            requested_by=user["user_id"],
            approved_by=user["user_id"],
            executed_by=user["user_id"],
            target=f"user:{user_id}",
            policy_outcome="allowed",
            final_state="updated",
            correlation_id=user_id,
            details={"roles": unique_roles, "site_ids": [str(s) for s in unique_sites]},
        )
    return {"roles": unique_roles, "site_ids": [str(s) for s in unique_sites]}


@router.get("/audit-events")
def list_audit_events(
    tenant_id: UUID = Header(..., alias="X-Tenant-Id"),
    siteId: UUID | None = Query(default=None),
    category: str | None = Query(default=None),
    action: str | None = Query(default=None),
    target: str | None = Query(default=None),
    actorId: UUID | None = Query(default=None),
    policyOutcome: str | None = Query(default=None),
    correlationId: UUID | None = Query(default=None),
    from_time: datetime | None = Query(default=None, alias="from"),
    to_time: datetime | None = Query(default=None, alias="to"),
    limit: int = Query(default=100, ge=1, le=500),
    user: dict = Depends(current_user),
):
    """Query append-only audit trail (ADMIN or AUDITOR only, scoped to tenant/site)."""
    clean_category = _clean_query_filter(category)
    clean_action = _clean_query_filter(action)
    clean_target = _clean_query_filter(target)
    clean_outcome = _clean_query_filter(policyOutcome)

    with connection(dicts=True) as conn:
        require_scoped_roles(
            conn,
            user,
            tenant_id,
            siteId,
            {"AUDITOR"},
            action="AUDIT_READ",
            target=f"tenant:{tenant_id}",
            category="security",
        )
        clauses = ["tenant_id = %s"]
        params: list[Any] = [tenant_id]
        if siteId is not None:
            clauses.append("site_id = %s")
            params.append(siteId)
        if clean_category:
            clauses.append("category = %s")
            params.append(clean_category.lower())
        if clean_action:
            clauses.append("action = %s")
            params.append(clean_action)
        if clean_target:
            clauses.append("target = %s")
            params.append(clean_target)
        if actorId is not None:
            clauses.append("actor_id = %s")
            params.append(actorId)
        if clean_outcome:
            clauses.append("policy_outcome = %s")
            params.append(clean_outcome.lower())
        if correlationId is not None:
            clauses.append("correlation_id = %s")
            params.append(correlationId)
        if from_time is not None:
            clauses.append("created_at >= %s")
            params.append(utc_dt(from_time))
        if to_time is not None:
            clauses.append("created_at <= %s")
            params.append(utc_dt(to_time))
        rows = conn.execute(
            f"""
            SELECT seq, event_id, tenant_id, site_id, category, action, actor_id,
                   requested_by, approved_by, executed_by, target, policy_outcome,
                   final_state, reason, correlation_id, details, prev_hash, event_hash, created_at
            FROM lighting.audit_events
            WHERE {' AND '.join(clauses)}
            ORDER BY seq DESC
            LIMIT %s
            """,
            [*params, limit],
        ).fetchall()

        user_ids = sorted({
            str(uid)
            for r in rows
            for uid in (r["actor_id"], r["requested_by"], r["approved_by"], r["executed_by"])
            if uid is not None
        })
        usernames: dict[str, str] = {}
        if str(settings.dev_user_id) in user_ids:
            usernames[str(settings.dev_user_id)] = settings.dev_username
        if user_ids:
            user_rows = conn.execute(
                "SELECT user_id, username FROM lighting.users WHERE user_id = ANY(%s::uuid[])",
                (user_ids,),
            ).fetchall()
            for urow in user_rows:
                usernames[str(urow["user_id"])] = urow["username"]

    def _uname(uid: Any) -> str | None:
        return usernames.get(str(uid)) if uid is not None else None

    return [
        {
            "seq": r["seq"],
            "eventId": str(r["event_id"]),
            "tenantId": str(r["tenant_id"]),
            "siteId": str(r["site_id"]) if r["site_id"] else None,
            "category": r["category"],
            "action": r["action"],
            "actorId": str(r["actor_id"]),
            "actorUsername": _uname(r["actor_id"]),
            "requestedBy": str(r["requested_by"]) if r["requested_by"] else None,
            "requestedByUsername": _uname(r["requested_by"]),
            "approvedBy": str(r["approved_by"]) if r["approved_by"] else None,
            "approvedByUsername": _uname(r["approved_by"]),
            "executedBy": str(r["executed_by"]) if r["executed_by"] else None,
            "executedByUsername": _uname(r["executed_by"]),
            "target": r["target"],
            "timestamp": utc_dt(r["created_at"]).isoformat(),
            "policyOutcome": r["policy_outcome"],
            "finalState": r["final_state"],
            "reason": r["reason"],
            "correlationId": str(r["correlation_id"]),
            "details": r["details"],
            "prevHash": r["prev_hash"],
            "eventHash": r["event_hash"],
        }
        for r in rows
    ]


@router.get("/audit-events/verify")
def verify_audit_integrity(
    tenant_id: UUID = Header(..., alias="X-Tenant-Id"),
    user: dict = Depends(current_user),
):
    """Verify hash-chain integrity across append-only lighting.audit_events (SEC 04)."""
    with connection(dicts=True) as conn:
        require_scoped_roles(
            conn,
            user,
            tenant_id,
            None,
            {"AUDITOR"},
            action="AUDIT_VERIFY",
            target=f"tenant:{tenant_id}",
            category="security",
        )
        return verify_audit_chain(conn, tenant_id=tenant_id)
