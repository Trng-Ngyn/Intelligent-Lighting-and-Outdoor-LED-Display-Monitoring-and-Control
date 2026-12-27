import hashlib
import hmac
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from jose import JWTError, jwt
from pydantic import BaseModel, Field, field_validator

SRC_ROOT = Path(__file__).resolve().parents[3]
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from app.core.config import settings
from app.core.security import ALLOWED_ROLES, create_token, current_user
from app.db import (
    create_auth_session,
    get_auth_session,
    get_user_by_id,
    get_user_by_username,
    get_user_roles,
    get_user_scopes,
    revoke_auth_session,
    rotate_auth_session,
    upsert_user_mfa,
)
from staging_api.audit import record_user_security_audit
from staging_api.security_utils import (
    bootstrap_mfa_secret,
    build_otpauth_uri,
    generate_totp_secret,
    hash_password,
    permissions_for_roles,
    verify_password,
    verify_totp,
)

router = APIRouter()


class LoginRequest(BaseModel):
    username: str = Field(min_length=1)
    password: str = Field(min_length=1)
    mfa_code: str | None = None

    @field_validator("username", mode="before")
    @classmethod
    def _clean_username(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("mfa_code", mode="before")
    @classmethod
    def _clean_login_mfa(cls, value):
        if isinstance(value, str):
            cleaned = value.strip().replace(" ", "")
            return cleaned if cleaned else None
        return value


class RefreshRequest(BaseModel):
    refresh_token: str


class MfaVerifyRequest(BaseModel):
    mfa_code: str = Field(min_length=6, max_length=12)

    @field_validator("mfa_code", mode="before")
    @classmethod
    def _clean_verify_mfa(cls, value):
        return value.strip().replace(" ", "") if isinstance(value, str) else value


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _decode_refresh_token(token: str) -> dict:
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
        )
        if payload.get("type") != "refresh" or not payload.get("sub"):
            raise ValueError("Invalid refresh token")
        if not payload.get("sid"):
            raise ValueError("Missing session ID")
        return payload
    except (JWTError, ValueError, TypeError):
        raise HTTPException(
            status_code=401,
            detail="Refresh token không hợp lệ hoặc đã hết hạn",
        )


async def _parse_login_body(request: Request) -> LoginRequest:
    content_type = (request.headers.get("content-type") or "").lower()
    if "application/x-www-form-urlencoded" in content_type or "multipart/form-data" in content_type:
        try:
            form = await request.form()
        except Exception:
            raise HTTPException(status_code=422, detail="Form đăng nhập không hợp lệ")
        data = {
            "username": str(form.get("username", "")),
            "password": str(form.get("password", "")),
            "mfa_code": form.get("mfa_code"),
        }
    else:
        try:
            data = await request.json()
        except Exception:
            raise HTTPException(status_code=422, detail="Body đăng nhập không hợp lệ")
    if not isinstance(data, dict):
        raise HTTPException(status_code=422, detail="Body đăng nhập phải là JSON object")
    try:
        return LoginRequest(**data)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.post("/login")
async def login(request: Request):
    body = await _parse_login_body(request)

    user_id: str | None = None
    roles: list[str] = []

    db_user = get_user_by_username(body.username)
    if db_user is not None:
        if not db_user.get("is_active") or not verify_password(body.password, db_user["password_hash"]):
            raise HTTPException(status_code=401, detail="Sai tài khoản hoặc mật khẩu")
        if body.mfa_code and db_user.get("mfa_secret"):
            if not verify_totp(db_user["mfa_secret"], body.mfa_code):
                raise HTTPException(status_code=401, detail="Mã xác thực 2 lớp (MFA) không đúng")
        user_id = str(db_user["user_id"])
        db_roles = [r for r in get_user_roles(user_id) if r in ALLOWED_ROLES]
        roles = db_roles
    elif (
        hmac.compare_digest(body.username, settings.dev_username)
        and hmac.compare_digest(body.password, settings.dev_password)
    ):
        user_id = settings.dev_user_id
        db_roles = [r for r in get_user_roles(user_id) if r in ALLOWED_ROLES]
        default_roles = [
            role.strip()
            for role in settings.dev_roles.split(",")
            if role.strip() in ALLOWED_ROLES
        ]
        roles = sorted(set(db_roles) | set(default_roles))
    else:
        raise HTTPException(
            status_code=401,
            detail="Sai tài khoản hoặc mật khẩu",
        )

    session_id = str(uuid.uuid4())

    access_expires = timedelta(minutes=settings.access_token_minutes)
    refresh_expires = timedelta(days=settings.refresh_token_days)
    expires_at = datetime.now(timezone.utc) + refresh_expires

    access = create_token(
        user_id,
        roles,
        "access",
        access_expires,
        session_id,
    )

    refresh = create_token(
        user_id,
        roles,
        "refresh",
        refresh_expires,
        session_id,
    )

    create_auth_session(
        session_id,
        user_id,
        roles,
        _token_hash(refresh),
        expires_at,
    )

    return {
        "access_token": access,
        "refresh_token": refresh,
        "token_type": "bearer",
        "expires_in": int(access_expires.total_seconds()),
    }


@router.post("/refresh")
def refresh_token(body: RefreshRequest):
    payload = _decode_refresh_token(body.refresh_token)

    session_id = payload["sid"]
    old_hash = _token_hash(body.refresh_token)
    session = get_auth_session(session_id)

    if (
        not session
        or session["user_id"] != payload["sub"]
        or session["revoked_at"] is not None
        or _as_utc(session["expires_at"]) <= datetime.now(timezone.utc)
        or session["refresh_token_hash"] != old_hash
    ):
        raise HTTPException(
            status_code=401,
            detail="Refresh token không hợp lệ hoặc đã được sử dụng",
        )

    db_user = get_user_by_id(payload["sub"])
    if db_user is not None and not db_user.get("is_active"):
        raise HTTPException(
            status_code=401,
            detail="Tài khoản đã bị vô hiệu hóa; phiên đăng nhập không còn hiệu lực",
        )

    roles = payload.get("roles", [])
    if not isinstance(roles, list):
        raise HTTPException(
            status_code=401,
            detail="Thông tin vai trò không hợp lệ",
        )
    db_roles = [r for r in get_user_roles(payload["sub"]) if r in ALLOWED_ROLES]
    if db_roles:
        roles = db_roles

    access_expires = timedelta(minutes=settings.access_token_minutes)
    refresh_expires = timedelta(days=settings.refresh_token_days)
    expires_at = datetime.now(timezone.utc) + refresh_expires

    access = create_token(
        payload["sub"],
        roles,
        "access",
        access_expires,
        session_id,
    )

    refresh = create_token(
        payload["sub"],
        roles,
        "refresh",
        refresh_expires,
        session_id,
    )

    rotated = rotate_auth_session(
        session_id,
        old_hash,
        _token_hash(refresh),
        expires_at,
    )

    if not rotated:
        raise HTTPException(
            status_code=401,
            detail="Refresh token đã được sử dụng",
        )

    return {
        "access_token": access,
        "refresh_token": refresh,
        "token_type": "bearer",
        "expires_in": int(access_expires.total_seconds()),
    }


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(body: RefreshRequest):
    payload = _decode_refresh_token(body.refresh_token)

    session_id = payload["sid"]
    session = get_auth_session(session_id)

    if (
        not session
        or session["user_id"] != payload["sub"]
        or session["revoked_at"] is not None
        or _as_utc(session["expires_at"]) <= datetime.now(timezone.utc)
        or session["refresh_token_hash"] != _token_hash(body.refresh_token)
    ):
        raise HTTPException(
            status_code=401,
            detail="Refresh token không hợp lệ hoặc phiên đã hết hiệu lực",
        )

    revoked = revoke_auth_session(session_id)

    if not revoked:
        raise HTTPException(
            status_code=401,
            detail="Không thể thu hồi phiên đăng nhập",
        )

    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me")
def me(user: dict = Depends(current_user)):
    db_user = get_user_by_id(user["user_id"])
    scopes = get_user_scopes(user["user_id"])
    primary_tenant = scopes[0]["tenant_id"] if scopes else None
    site_ids = sorted({s["site_id"] for s in scopes})
    has_bootstrap_mfa = (
        user["user_id"] == settings.dev_user_id and bool(bootstrap_mfa_secret())
    )
    return {
        "user_id": user["user_id"],
        "username": db_user["username"] if db_user else settings.dev_username,
        "display_name": db_user["display_name"] if db_user else settings.dev_username,
        "tenant_id": primary_tenant,
        "site_ids": site_ids,
        "scopes": scopes,
        "roles": user["roles"],
        "permissions": permissions_for_roles(user["roles"]),
        "mfa_enabled": bool((db_user and db_user.get("mfa_enabled")) or has_bootstrap_mfa),
        "session_id": user["session_id"],
    }


@router.post("/mfa/enroll")
def enroll_mfa(user: dict = Depends(current_user)):
    """Provision a new RFC 6238 TOTP secret for the authenticated user."""
    db_user = get_user_by_id(user["user_id"])
    username = db_user["username"] if db_user else settings.dev_username
    display_name = db_user["display_name"] if db_user else settings.dev_username
    pwd_hash = db_user["password_hash"] if db_user else hash_password(settings.dev_password)
    secret_b32 = generate_totp_secret()
    upsert_user_mfa(user["user_id"], username, display_name, pwd_hash, secret_b32, False)
    record_user_security_audit(
        user_id=user["user_id"],
        action="MFA_ENROLLED",
        policy_outcome="allowed",
        final_state="mfa_pending",
        reason="Provisioned new RFC 6238 TOTP MFA secret awaiting verification",
        details={"username": username},
    )
    return {
        "user_id": user["user_id"],
        "mfa_secret": secret_b32,
        "otpauth_uri": build_otpauth_uri(secret_b32, username),
        "mfa_enabled": False,
        "message": "Quét mã QR hoặc nhập secret vào ứng dụng Authenticator, sau đó gọi /api/v1/auth/mfa/verify để kích hoạt.",
    }


@router.post("/mfa/verify")
def verify_and_enable_mfa(body: MfaVerifyRequest, user: dict = Depends(current_user)):
    """Confirm a live 6-digit TOTP code and activate 2FA on the account."""
    db_user = get_user_by_id(user["user_id"])
    secret_b32 = db_user.get("mfa_secret") if db_user else None
    if not secret_b32 and user["user_id"] == settings.dev_user_id:
        secret_b32 = bootstrap_mfa_secret()
    if not secret_b32:
        raise HTTPException(status_code=400, detail="Tài khoản chưa đăng ký secret MFA; hãy gọi /mfa/enroll trước")
    if not verify_totp(secret_b32, body.mfa_code):
        record_user_security_audit(
            user_id=user["user_id"],
            action="MFA_VERIFY_FAILED",
            policy_outcome="denied",
            final_state="denied",
            reason="Invalid or expired TOTP code during MFA verification",
        )
        raise HTTPException(status_code=401, detail="Mã TOTP không hợp lệ hoặc đã hết hạn")
    username = db_user["username"] if db_user else settings.dev_username
    display_name = db_user["display_name"] if db_user else settings.dev_username
    pwd_hash = db_user["password_hash"] if db_user else hash_password(settings.dev_password)
    upsert_user_mfa(user["user_id"], username, display_name, pwd_hash, secret_b32, True)
    record_user_security_audit(
        user_id=user["user_id"],
        action="MFA_VERIFIED",
        policy_outcome="allowed",
        final_state="mfa_enabled",
        reason="Verified live TOTP code and enabled 2FA on account",
        details={"username": username},
    )
    return {"user_id": user["user_id"], "mfa_enabled": True, "verified": True}
