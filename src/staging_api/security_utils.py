"""Cryptographic, RFC 6238 TOTP MFA, RBAC permission, and manifest signing utilities.

Uses Python standard library primitives only (no extra runtime dependencies).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import struct
import time
from typing import Any
from urllib.parse import quote
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

_IANA_FALLBACK_RE = re.compile(
    r"^(UTC|Etc/UTC|Etc/GMT([+-]\d{1,2})?|"
    r"(Africa|America|Antarctica|Arctic|Asia|Atlantic|Australia|Europe|Indian|Pacific)"
    r"/[A-Za-z0-9_+-]+(/[A-Za-z0-9_+-]+)?)$"
)

PBKDF2_ITERATIONS = 210_000
GENESIS_AUDIT_HASH = "0" * 64

ROLE_CATALOG: list[dict[str, Any]] = [
    {
        "name": "ADMIN",
        "description": (
            "System and policy administrator; can manage roles, users, assets, "
            "dimming, content, emergency overrides, and audit logs. "
            "Self-approval of authored LED content remains strictly prohibited (DSP 03)."
        ),
        "permissions": [
            "asset:read",
            "control:lighting:dim",
            "content:create",
            "content:read",
            "content:update",
            "content:validate",
            "approval:submit",
            "approval:read",
            "approval:decide",
            "publication:create",
            "publication:revoke",
            "publication:read",
            "emergency:broadcast",
            "emergency:cancel",
            "emergency:read",
            "role:read",
            "user:manage",
            "user:role:assign",
            "audit:read",
        ],
    },
    {
        "name": "OPERATOR",
        "description": (
            "Operations console operator; controls lighting dimming, publishes "
            "and revokes approved LED playlists, and triggers 2FA emergency broadcasts."
        ),
        "permissions": [
            "asset:read",
            "control:lighting:dim",
            "content:read",
            "publication:create",
            "publication:revoke",
            "publication:read",
            "emergency:broadcast",
            "emergency:cancel",
            "emergency:read",
        ],
    },
    {
        "name": "CONTENT_AUTHOR",
        "description": (
            "LED content author; creates, edits, validates, and submits drafts "
            "for independent review. Cannot self-approve or publish."
        ),
        "permissions": [
            "asset:read",
            "content:create",
            "content:read",
            "content:update",
            "content:validate",
            "approval:submit",
            "approval:read",
        ],
    },
    {
        "name": "CONTENT_APPROVER",
        "description": (
            "Independent LED content approver; reviews and approves/rejects "
            "submitted drafts from distinct authors and can revoke published content."
        ),
        "permissions": [
            "asset:read",
            "content:read",
            "approval:read",
            "approval:decide",
            "publication:read",
            "publication:revoke",
        ],
    },
    {
        "name": "CONTENT_PUBLISHER",
        "description": (
            "Dedicated LED content publisher; schedules, distributes, and revokes "
            "only validly approved manifests."
        ),
        "permissions": [
            "asset:read",
            "content:read",
            "publication:create",
            "publication:revoke",
            "publication:read",
        ],
    },
    {
        "name": "AUDITOR",
        "description": (
            "Read-only compliance auditor; inspects append-only audit logs, "
            "chain integrity, approvals, publications, and emergency events."
        ),
        "permissions": [
            "asset:read",
            "audit:read",
            "content:read",
            "approval:read",
            "publication:read",
            "emergency:read",
        ],
    },
]

ROLE_PERMISSIONS: dict[str, set[str]] = {
    item["name"]: set(item["permissions"]) for item in ROLE_CATALOG
}
VALID_ROLES: frozenset[str] = frozenset(ROLE_PERMISSIONS.keys())


def permissions_for_roles(roles: list[str] | set[str]) -> list[str]:
    perms: set[str] = set()
    for role in roles:
        perms.update(ROLE_PERMISSIONS.get(role, set()))
    return sorted(perms)


def canonical_json(data: Any) -> str:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def sha256_hex(text: str | bytes) -> str:
    raw = text.encode("utf-8") if isinstance(text, str) else text
    return hashlib.sha256(raw).hexdigest()


def hash_password(password: str) -> str:
    if not password:
        raise ValueError("Password must not be empty")
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    salt_b64 = base64.b64encode(salt).decode("ascii")
    dk_b64 = base64.b64encode(dk).decode("ascii")
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt_b64}${dk_b64}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, iter_s, salt_b64, expected_b64 = stored_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        iterations = int(iter_s)
        salt = base64.b64decode(salt_b64.encode("ascii"))
        expected = base64.b64decode(expected_b64.encode("ascii"))
    except (ValueError, TypeError):
        return False
    actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(actual, expected)


def generate_totp_secret(num_bytes: int = 20) -> str:
    return base64.b32encode(secrets.token_bytes(num_bytes)).decode("ascii").rstrip("=")


def _decode_base32_secret(secret_b32: str) -> bytes:
    cleaned = secret_b32.strip().replace(" ", "").upper()
    pad = (-len(cleaned)) % 8
    return base64.b32decode(cleaned + ("=" * pad), casefold=True)


def totp_code(
    secret_b32: str,
    for_time: float | None = None,
    step: int = 30,
    digits: int = 6,
) -> str:
    """Compute an RFC 6238 TOTP code using HMAC-SHA1."""
    key = _decode_base32_secret(secret_b32)
    counter = int((time.time() if for_time is None else for_time) // step)
    msg = struct.pack(">Q", counter)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code_int = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(code_int % (10**digits)).zfill(digits)


def verify_totp(
    secret_b32: str | None,
    code: str | None,
    window: int = 1,
    step: int = 30,
    digits: int = 6,
    for_time: float | None = None,
) -> bool:
    """Verify a 6-digit RFC 6238 TOTP code within [-window, +window] steps."""
    if not secret_b32 or not code:
        return False
    candidate = code.strip().replace(" ", "")
    if len(candidate) != digits or not candidate.isdigit():
        return False
    now = time.time() if for_time is None else for_time
    try:
        for delta in range(-window, window + 1):
            expected = totp_code(secret_b32, for_time=now + delta * step, step=step, digits=digits)
            if hmac.compare_digest(candidate, expected):
                return True
    except (ValueError, TypeError):
        return False
    return False


def build_otpauth_uri(secret_b32: str, username: str, issuer: str = "PCCOM-Staging") -> str:
    label = quote(f"{issuer}:{username}")
    return f"otpauth://totp/{label}?secret={secret_b32}&issuer={quote(issuer)}&algorithm=SHA1&digits=6&period=30"


def bootstrap_mfa_secret() -> str:
    """Return configured Staging bootstrap operator MFA TOTP secret, if any."""
    path = os.getenv("MFA_TOTP_SECRET_FILE", "").strip()
    if path and os.path.isfile(path):
        with open(path, encoding="utf-8") as handle:
            return handle.read().strip()
    return os.getenv("MFA_TOTP_SECRET", "").strip()


def compute_content_hash(
    media_uri: str,
    media_type: str,
    file_size_bytes: int,
    width_px: int,
    height_px: int,
    duration_sec: int,
    playlist_items: list[dict[str, Any]],
) -> str:
    """Deterministic SHA-256 over LED media and ordered playlist items."""
    material = {
        "media_uri": media_uri,
        "media_type": media_type,
        "file_size_bytes": file_size_bytes,
        "width_px": width_px,
        "height_px": height_px,
        "duration_sec": duration_sec,
        "playlist_items": playlist_items,
    }
    return sha256_hex(canonical_json(material))


def compute_manifest_digest(
    *,
    content_hash: str,
    version: int,
    target_ids: list[str],
    start_at: str,
    end_at: str,
    time_zone: str,
    brightness_policy_id: str,
    fallback_policy_id: str,
) -> str:
    """PUB 01 approval-binding digest: any change invalidates prior approval."""
    material = {
        "content_hash": content_hash,
        "version": int(version),
        "target_ids": sorted(str(t) for t in target_ids),
        "start_at": str(start_at),
        "end_at": str(end_at),
        "time_zone": time_zone,
        "brightness_policy_id": brightness_policy_id,
        "fallback_policy_id": fallback_policy_id,
    }
    return sha256_hex(canonical_json(material))


def sign_manifest(signing_secret: str, manifest_body: dict[str, Any]) -> str:
    """HMAC-SHA256 integrity proof over canonical content manifest."""
    body = {k: v for k, v in manifest_body.items() if k != "signature"}
    return hmac.new(
        signing_secret.encode("utf-8"),
        canonical_json(body).encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def verify_manifest_signature(signing_secret: str, manifest_body: dict[str, Any], signature: str) -> bool:
    expected = sign_manifest(signing_secret, manifest_body)
    return hmac.compare_digest(expected, signature or "")


def validate_iana_timezone(tz_name: str) -> str:
    if not isinstance(tz_name, str) or not tz_name.strip():
        raise ValueError(f"Invalid IANA time zone: {tz_name!r}")
    if available_timezones():
        try:
            ZoneInfo(tz_name)
        except (ZoneInfoNotFoundError, KeyError, ValueError) as exc:
            raise ValueError(f"Invalid IANA time zone: {tz_name!r}") from exc
        return tz_name
    # Fallback when OS tzdata database is absent (e.g. bare Windows without tzdata package)
    if not _IANA_FALLBACK_RE.fullmatch(tz_name):
        raise ValueError(f"Invalid IANA time zone: {tz_name!r}")
    return tz_name
