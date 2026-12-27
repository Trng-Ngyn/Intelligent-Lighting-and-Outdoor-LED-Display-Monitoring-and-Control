"""Week 08 End-to-End Integration & SEC 04 Audit Integrity Test Suite.

Exercises the REAL FastAPI routers (`auth`, `controls_api`, `led_workflow`, `emergency`,
`admin_audit`), REAL HTTP runtime middleware (CORS, X-Correlation-Id, zero-5xx exception
handling), REAL MQTT 5 signed `Dispatcher`, and REAL SHA-256 hash-chained `audit` engine
over genuine ASGI HTTP calls — with zero external PostgreSQL or Mosquitto required so it
runs deterministically in both local Windows dev and GitHub Actions CI.
"""

from __future__ import annotations

import asyncio
import base64
import copy
import hashlib
import hmac
import json
import os
import re
import sys
import threading
import time
import types
import unittest
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from urllib.parse import urlencode
from uuid import UUID, uuid4

import anyio
from fastapi import FastAPI

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_ROOT = REPO_ROOT / "src"
BACKEND_ROOT = SRC_ROOT / "backend"
for p in (str(REPO_ROOT), str(BACKEND_ROOT), str(SRC_ROOT)):
    if p in sys.path:
        sys.path.remove(p)
    sys.path.insert(0, p)

os.environ.setdefault("JWT_SECRET", "test-only-jwt-secret-never-use-on-a-real-server")
os.environ.setdefault("DEV_PASSWORD", "test-only-operator-password-for-test-session")
os.environ.setdefault("SIGNING_SECRET", "test-only-signing-secret-for-offline-tests")
os.environ.setdefault("DEV_USERNAME", "staging-operator")
os.environ.setdefault("DEV_USER_ID", "00000000-0000-4000-8000-000000000001")

# Allow importing app.core.security / app.routers.auth in CI (requirements-dev.txt does
# not bundle python-jose) and on Windows environments where SQLAlchemy's compiled Cython
# DLL is blocked by OS Application Control.
try:
    import jose  # noqa: F401
except Exception:
    class _FallbackJWTError(Exception):
        pass

    def _b64url_encode(raw: bytes) -> str:
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")

    def _b64url_decode(text: str) -> bytes:
        pad = (-len(text)) % 4
        return base64.urlsafe_b64decode(text + ("=" * pad))

    class _FallbackJwt:
        @staticmethod
        def encode(claims: dict[str, Any], key: str, algorithm: str = "HS256") -> str:
            if algorithm != "HS256":
                raise _FallbackJWTError(f"Unsupported algorithm: {algorithm}")
            normalized = {
                k: int(v.timestamp()) if isinstance(v, datetime) else v
                for k, v in claims.items()
            }
            head = _b64url_encode(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode("utf-8"))
            body = _b64url_encode(json.dumps(normalized, separators=(",", ":")).encode("utf-8"))
            sig = _b64url_encode(hmac.new(key.encode("utf-8"), f"{head}.{body}".encode("ascii"), hashlib.sha256).digest())
            return f"{head}.{body}.{sig}"

        @staticmethod
        def decode(token: str, key: str, algorithms: list[str] | None = None) -> dict[str, Any]:
            try:
                head, body, sig = token.split(".")
            except ValueError as exc:
                raise _FallbackJWTError("Malformed token") from exc
            expected = _b64url_encode(
                hmac.new(key.encode("utf-8"), f"{head}.{body}".encode("ascii"), hashlib.sha256).digest()
            )
            if not hmac.compare_digest(sig, expected):
                raise _FallbackJWTError("Invalid signature")
            try:
                payload = json.loads(_b64url_decode(body).decode("utf-8"))
            except Exception as exc:
                raise _FallbackJWTError("Invalid payload") from exc
            exp = payload.get("exp")
            if exp is not None and time.time() >= float(exp):
                raise _FallbackJWTError("Token expired")
            return payload

    jose_mod = types.ModuleType("jose")
    jose_mod.JWTError = _FallbackJWTError
    jose_mod.jwt = _FallbackJwt
    sys.modules["jose"] = jose_mod

# Guard against sys.modules["app"] collision when unittest discovery imports tests/test_api.py
# (which loads ai-inference/app) before this backend test module.
_existing_app = sys.modules.get("app")
_existing_app_path = str(getattr(_existing_app, "__file__", "") or "")
_saved_foreign_app: dict[str, Any] = {}
if _existing_app is not None and str(BACKEND_ROOT).lower() not in _existing_app_path.lower():
    for _mod_name in [k for k in list(sys.modules) if k == "app" or k.startswith("app.")]:
        _saved_foreign_app[_mod_name] = sys.modules.pop(_mod_name)

try:
    if "app.db" not in sys.modules:
        try:
            import app.db  # noqa: F401
        except Exception:
            stub_db = types.ModuleType("app.db")
            for fn_name in (
                "create_auth_session",
                "get_auth_session",
                "rotate_auth_session",
                "revoke_auth_session",
                "get_user_by_username",
                "get_user_by_id",
                "get_user_roles",
                "get_user_scopes",
                "upsert_user_mfa",
            ):
                setattr(stub_db, fn_name, lambda *a, **kw: None)
            sys.modules["app.db"] = stub_db

    from app.core import security as sec_mod
    from app.core.config import settings
    from app.routers import auth as auth_router
    from iot_protocol.headers import build_headers, verify_envelope
    from iot_protocol.signing import derive_device_key
    from staging_api import admin_audit, audit, controls_api, dispatcher as dispatcher_mod, emergency, led_workflow
    from staging_api.db import Jsonb, secret as db_secret
    from staging_api.http_runtime import install_runtime_middleware
    from staging_api.security_utils import totp_code
finally:
    if _saved_foreign_app:
        for _mod_name in [k for k in list(sys.modules) if k == "app" or k.startswith("app.")]:
            sys.modules.pop(_mod_name, None)
        sys.modules.update(_saved_foreign_app)

def _has_module(name: str) -> bool:
    try:
        __import__(name)
        return True
    except Exception:
        return False


HAS_MULTIPART = _has_module("python_multipart") or _has_module("multipart")

TENANT_ID = UUID("11111111-1111-4111-8111-111111111111")
SITE_ID = UUID("22222222-2222-4222-8222-222222222222")
OTHER_TENANT_ID = UUID("99999999-9999-4999-8999-999999999999")
LIGHT_ID = UUID("44444444-4444-4444-8444-444444444444")
LIGHT_DEVICE_ID = UUID("66666666-6666-4666-8666-666666666666")
LED_ID = UUID("55555555-5555-4555-8555-555555555555")
LED_DEVICE_ID = UUID("77777777-7777-4777-8777-777777777777")
ADMIN_USER_ID = UUID(settings.dev_user_id)


def _unwrap_json(val: Any) -> Any:
    if isinstance(val, Jsonb):
        return copy.deepcopy(val.obj)
    return copy.deepcopy(val)


def _as_uuid(val: Any) -> UUID | None:
    if val is None:
        return None
    return val if isinstance(val, UUID) else UUID(str(val))


def _norm_sql(query: str) -> str:
    return re.sub(r"\s+", " ", query).strip()


class _FakeResult:
    def __init__(self, rows: list[dict[str, Any]] | None = None):
        self._rows = copy.deepcopy(rows or [])

    def fetchone(self) -> dict[str, Any] | None:
        return self._rows[0] if self._rows else None

    def fetchall(self) -> list[dict[str, Any]]:
        return list(self._rows)


class _CheckViolation(Exception):
    sqlstate = "23514"


class InMemoryStagingDB:
    """Relational in-memory PostgreSQL emulator enforcing Staging 001..005 invariants."""

    def __init__(self):
        now = datetime.now(timezone.utc)
        self.tables: dict[str, list[dict[str, Any]]] = {
            "users": [],
            "users_roles": [
                {"tenant_id": TENANT_ID, "site_id": SITE_ID, "user_id": ADMIN_USER_ID, "role_code": "ADMIN"},
            ],
            "auth_sessions": [],
            "assets": [
                {
                    "tenant_id": TENANT_ID,
                    "site_id": SITE_ID,
                    "asset_id": LIGHT_ID,
                    "asset_code": "W5_LIGHT_001",
                    "device_id": LIGHT_DEVICE_ID,
                    "kind": "lighting",
                    "parent_id": None,
                    "location_id": None,
                    "location_name": "Khu Cong nghe cao D1",
                    "circuit_id": None,
                    "circuit_code": "CIRCUIT-A",
                    "latitude": 10.8412,
                    "longitude": 106.8099,
                    "model": "PCCOM-LGT-150W",
                    "firmware": "1.0.0",
                    "energy_mode": "adaptive",
                    "heartbeat_s": 30,
                    "commissioned_at": now - timedelta(days=5),
                    "retired_at": None,
                },
                {
                    "tenant_id": TENANT_ID,
                    "site_id": SITE_ID,
                    "asset_id": LED_ID,
                    "asset_code": "W5_LED_001",
                    "device_id": LED_DEVICE_ID,
                    "kind": "led",
                    "parent_id": None,
                    "location_id": None,
                    "location_name": "Cau Rong Da Nang",
                    "circuit_id": None,
                    "circuit_code": "LED-ZONE-1",
                    "latitude": 16.0611,
                    "longitude": 108.2277,
                    "model": "PCCOM-LED-P4",
                    "firmware": "1.2.0",
                    "energy_mode": "schedule",
                    "heartbeat_s": 30,
                    "commissioned_at": now - timedelta(days=5),
                    "retired_at": None,
                },
            ],
            "ingestion_bindings": [
                {
                    "tenant_id": TENANT_ID,
                    "site_id": SITE_ID,
                    "asset_id": LIGHT_ID,
                    "field_site": "W5_DEMO",
                    "device_type": "light",
                    "device_code": "W5_LIGHT_001",
                    "command_mode": "southbound",
                    "tenant_code": "t1",
                    "cloud_site": "s01",
                    "gateway_code": "gw-001",
                    "is_demo": True,
                },
                {
                    "tenant_id": TENANT_ID,
                    "site_id": SITE_ID,
                    "asset_id": LED_ID,
                    "field_site": "W5_DEMO",
                    "device_type": "led_display",
                    "device_code": "W5_LED_001",
                    "command_mode": "southbound",
                    "tenant_code": "t1",
                    "cloud_site": "s01",
                    "gateway_code": "gw-001",
                    "is_demo": True,
                },
            ],
            "telemetry_lighting": [
                {
                    "tenant_id": TENANT_ID,
                    "site_id": SITE_ID,
                    "asset_id": LIGHT_ID,
                    "source_time": now - timedelta(seconds=10),
                    "received_time": now - timedelta(seconds=9),
                    "power_w": 120.0,
                    "energy_interval_wh": 10.0,
                    "clock_quality": "synced",
                    "metric_quality": {"power_w": "measured"},
                    "details": {"metrics": {"dimming_pct": {"value": 60, "quality": "measured"}}},
                },
            ],
            "telemetry_led": [],
            "staging_commands": [],
            "staging_requests": [],
            "staging_audit": [],
            "led_contents": [],
            "led_approvals": [],
            "led_publications": [],
            "led_publication_targets": [],
            "emergency_challenges": [],
            "emergency_broadcasts": [],
            "emergency_broadcast_targets": [],
            "led_commands": [],
            "audit_events": [],
        }
        self._audit_seq = 0

    def _snapshot(self) -> dict[str, list[dict[str, Any]]]:
        # Separate transactions (like record_denied_audit) commit independently in PostgreSQL,
        # so only snapshot non-audit tables and track audit appends per transaction.
        return {k: copy.deepcopy(v) for k, v in self.tables.items() if k != "audit_events"}

    def _restore(self, snap: dict[str, list[dict[str, Any]]], own_audit_ids: set[UUID]) -> None:
        for k, v in snap.items():
            self.tables[k] = v
        if own_audit_ids:
            self.tables["audit_events"] = [
                ev for ev in self.tables["audit_events"] if ev["event_id"] not in own_audit_ids
            ]

    @contextmanager
    def connection(self, dicts: bool = True):
        yield _FakeConnection(self)

    # Auth DB adapter helpers (used by app.routers.auth & app.core.security)
    def create_auth_session(self, session_id, user_id, roles, refresh_token_hash, expires_at):
        self.tables["auth_sessions"].append({
            "session_id": str(session_id),
            "user_id": str(user_id),
            "roles": list(roles),
            "refresh_token_hash": refresh_token_hash,
            "expires_at": expires_at,
            "revoked_at": None,
        })

    def get_auth_session(self, session_id):
        for row in self.tables["auth_sessions"]:
            if row["session_id"] == str(session_id):
                return copy.deepcopy(row)
        return None

    def rotate_auth_session(self, session_id, old_hash, new_hash, expires_at):
        now = datetime.now(timezone.utc)
        for row in self.tables["auth_sessions"]:
            if (
                row["session_id"] == str(session_id)
                and row["refresh_token_hash"] == old_hash
                and row["revoked_at"] is None
                and row["expires_at"] > now
            ):
                row["refresh_token_hash"] = new_hash
                row["expires_at"] = expires_at
                return True
        return False

    def revoke_auth_session(self, session_id):
        for row in self.tables["auth_sessions"]:
            if row["session_id"] == str(session_id) and row["revoked_at"] is None:
                row["revoked_at"] = datetime.now(timezone.utc)
                return True
        return False

    def get_user_by_username(self, username):
        for u in self.tables["users"]:
            if u["username"] == username:
                return copy.deepcopy(u)
        return None

    def get_user_by_id(self, user_id):
        uid = _as_uuid(user_id)
        for u in self.tables["users"]:
            if u["user_id"] == uid:
                return copy.deepcopy(u)
        return None

    def get_user_roles(self, user_id):
        uid = _as_uuid(user_id)
        return sorted({r["role_code"] for r in self.tables["users_roles"] if r["user_id"] == uid})

    def get_user_scopes(self, user_id):
        uid = _as_uuid(user_id)
        grouped: dict[tuple[str, str], set[str]] = {}
        for r in self.tables["users_roles"]:
            if r["user_id"] == uid:
                grouped.setdefault((str(r["tenant_id"]), str(r["site_id"])), set()).add(r["role_code"])
        return [
            {"tenant_id": tid, "site_id": sid, "roles": sorted(roles)}
            for (tid, sid), roles in sorted(grouped.items())
        ]

    def upsert_user_mfa(self, user_id, username, display_name, password_hash, mfa_secret, mfa_enabled):
        uid = _as_uuid(user_id)
        for u in self.tables["users"]:
            if u["user_id"] == uid:
                u["mfa_secret"] = mfa_secret
                u["mfa_enabled"] = mfa_enabled
                u["updated_at"] = datetime.now(timezone.utc)
                return
        now = datetime.now(timezone.utc)
        self.tables["users"].append({
            "user_id": uid,
            "username": username,
            "display_name": display_name,
            "password_hash": password_hash,
            "mfa_secret": mfa_secret,
            "mfa_enabled": mfa_enabled,
            "is_active": True,
            "created_at": now,
            "updated_at": now,
        })


class _FakeConnection:
    def __init__(self, db: InMemoryStagingDB):
        self.db = db
        self._tx_audit_ids: set[UUID] | None = None

    @contextmanager
    def transaction(self):
        snap = self.db._snapshot()
        self._tx_audit_ids = set()
        try:
            yield self
        except Exception:
            self.db._restore(snap, self._tx_audit_ids)
            raise
        finally:
            self._tx_audit_ids = None

    def execute(self, query: str, params: Any = ()) -> _FakeResult:
        sql = _norm_sql(query)
        p = list(params) if params is not None else []
        now = datetime.now(timezone.utc)
        t = self.db.tables

        if sql.startswith("SELECT pg_advisory_xact_lock"):
            return _FakeResult([{"pg_advisory_xact_lock": None}])
        if sql == "SELECT clock_timestamp() AS ts":
            return _FakeResult([{"ts": now}])
        if sql == "SELECT 1":
            return _FakeResult([{"?column?": 1}])

        # --- AUDIT EVENTS ---
        if sql == "SELECT event_hash FROM lighting.audit_events ORDER BY seq DESC LIMIT 1":
            rows = sorted(t["audit_events"], key=lambda r: r["seq"], reverse=True)[:1]
            return _FakeResult([{"event_hash": rows[0]["event_hash"]}] if rows else [])

        if sql.startswith("INSERT INTO lighting.audit_events"):
            self.db._audit_seq += 1
            row = {
                "seq": self.db._audit_seq,
                "event_id": _as_uuid(p[0]),
                "tenant_id": _as_uuid(p[1]),
                "site_id": _as_uuid(p[2]),
                "category": p[3],
                "action": p[4],
                "actor_id": _as_uuid(p[5]),
                "requested_by": _as_uuid(p[6]),
                "approved_by": _as_uuid(p[7]),
                "executed_by": _as_uuid(p[8]),
                "target": p[9],
                "policy_outcome": p[10],
                "final_state": p[11],
                "reason": p[12],
                "correlation_id": _as_uuid(p[13]),
                "details": _unwrap_json(p[14]),
                "prev_hash": p[15],
                "event_hash": p[16],
                "created_at": p[17],
            }
            t["audit_events"].append(row)
            if self._tx_audit_ids is not None:
                self._tx_audit_ids.add(row["event_id"])
            return _FakeResult([row])

        if "FROM lighting.audit_events ORDER BY seq ASC" in sql:
            return _FakeResult(sorted(t["audit_events"], key=lambda r: r["seq"]))

        if "FROM lighting.audit_events WHERE " in sql:
            where_part = sql.split("WHERE ", 1)[1].split(" ORDER BY", 1)[0]
            conds = [c.strip() for c in where_part.split(" AND ")]
            limit = p[-1]
            vals = p[:-1]
            rows = list(t["audit_events"])
            for cond, val in zip(conds, vals):
                if cond == "tenant_id = %s":
                    rows = [r for r in rows if r["tenant_id"] == _as_uuid(val)]
                elif cond == "site_id = %s":
                    rows = [r for r in rows if r["site_id"] == _as_uuid(val)]
                elif cond == "category = %s":
                    rows = [r for r in rows if r["category"] == val]
                elif cond == "action = %s":
                    rows = [r for r in rows if r["action"] == val]
                elif cond == "target = %s":
                    rows = [r for r in rows if r["target"] == val]
                elif cond == "actor_id = %s":
                    rows = [r for r in rows if r["actor_id"] == _as_uuid(val)]
                elif cond == "policy_outcome = %s":
                    rows = [r for r in rows if r["policy_outcome"] == val]
                elif cond == "correlation_id = %s":
                    rows = [r for r in rows if r["correlation_id"] == _as_uuid(val)]
                elif cond == "created_at >= %s":
                    rows = [r for r in rows if r["created_at"] >= val]
                elif cond == "created_at <= %s":
                    rows = [r for r in rows if r["created_at"] <= val]
            rows.sort(key=lambda r: r["seq"], reverse=True)
            return _FakeResult(rows[:limit])

        if sql.startswith("UPDATE lighting.audit_events") or sql.startswith("DELETE FROM lighting.audit_events"):
            raise _CheckViolation("Audit log is append-only; UPDATE or DELETE is prohibited (SEC 04)")

        # --- USERS & ROLES ---
        if "FROM lighting.users_roles WHERE user_id = %s AND tenant_id = %s AND site_id = %s" in sql:
            uid, tid, sid = _as_uuid(p[0]), _as_uuid(p[1]), _as_uuid(p[2])
            return _FakeResult([
                {"role_code": r["role_code"]}
                for r in t["users_roles"]
                if r["user_id"] == uid and r["tenant_id"] == tid and r["site_id"] == sid
            ])

        if "SELECT DISTINCT role_code FROM lighting.users_roles WHERE user_id = %s AND tenant_id = %s" in sql:
            uid, tid = _as_uuid(p[0]), _as_uuid(p[1])
            roles = sorted({r["role_code"] for r in t["users_roles"] if r["user_id"] == uid and r["tenant_id"] == tid})
            return _FakeResult([{"role_code": rc} for rc in roles])

        if "SELECT tenant_id, site_id FROM lighting.users_roles WHERE user_id = %s" in sql:
            uid = _as_uuid(p[0])
            rows = [r for r in t["users_roles"] if r["user_id"] == uid]
            rows.sort(key=lambda r: (str(r["tenant_id"]), str(r["site_id"])))
            return _FakeResult([{"tenant_id": rows[0]["tenant_id"], "site_id": rows[0]["site_id"]}] if rows else [])

        if sql == "SELECT 1 FROM lighting.users WHERE username = %s":
            found = any(u["username"] == p[0] for u in t["users"])
            return _FakeResult([{"?column?": 1}] if found else [])

        if sql == "SELECT user_id, username FROM lighting.users WHERE user_id = ANY(%s::uuid[])":
            wanted = {str(x) for x in p[0]}
            return _FakeResult([
                {"user_id": u["user_id"], "username": u["username"]}
                for u in t["users"]
                if str(u["user_id"]) in wanted
            ])

        if sql == "SELECT mfa_secret FROM lighting.users WHERE user_id = %s AND mfa_enabled = true":
            uid = _as_uuid(p[0])
            rows = [{"mfa_secret": u["mfa_secret"]} for u in t["users"] if u["user_id"] == uid and u["mfa_enabled"]]
            return _FakeResult(rows)

        if "SELECT user_id, password_hash, is_active FROM lighting.users WHERE username = %s" in sql:
            rows = [u for u in t["users"] if u["username"] == p[0]]
            return _FakeResult(rows[:1])

        if sql.startswith("INSERT INTO lighting.users "):
            if not str(p[1]).strip() or not str(p[2]).strip():
                raise _CheckViolation("users username/display_name must not be blank")
            row = {
                "user_id": _as_uuid(p[0]),
                "username": p[1],
                "display_name": p[2],
                "password_hash": p[3],
                "mfa_secret": p[4],
                "mfa_enabled": bool(p[5]),
                "is_active": True,
                "created_at": now,
                "updated_at": now,
            }
            t["users"].append(row)
            return _FakeResult([row])

        if sql.startswith("INSERT INTO lighting.users_roles"):
            entry = {
                "tenant_id": _as_uuid(p[0]),
                "site_id": _as_uuid(p[1]),
                "user_id": _as_uuid(p[2]),
                "role_code": p[3],
            }
            if entry not in t["users_roles"]:
                t["users_roles"].append(entry)
            return _FakeResult([entry])

        if "FROM lighting.users u JOIN lighting.users_roles ur ON ur.user_id = u.user_id AND ur.tenant_id = %s" in sql:
            tid = _as_uuid(p[0])
            out = []
            for u in sorted(t["users"], key=lambda x: x["created_at"], reverse=True):
                ur = [r for r in t["users_roles"] if r["user_id"] == u["user_id"] and r["tenant_id"] == tid]
                if ur:
                    out.append({
                        **u,
                        "roles": sorted({r["role_code"] for r in ur}),
                        "site_ids": sorted({str(r["site_id"]) for r in ur}),
                    })
            return _FakeResult(out)

        if "SELECT 1 FROM lighting.users WHERE user_id = %s UNION ALL SELECT 1 FROM lighting.users_roles" in sql:
            uid = _as_uuid(p[0])
            exists = any(u["user_id"] == uid for u in t["users"]) or any(r["user_id"] == uid for r in t["users_roles"])
            return _FakeResult([{"?column?": 1}] if exists else [])

        if sql == "DELETE FROM lighting.users_roles WHERE tenant_id = %s AND user_id = %s":
            tid, uid = _as_uuid(p[0]), _as_uuid(p[1])
            t["users_roles"] = [r for r in t["users_roles"] if not (r["tenant_id"] == tid and r["user_id"] == uid)]
            return _FakeResult([])

        # --- ASSETS & TELEMETRY ---
        if "FROM lighting.assets WHERE tenant_id = %s AND site_id = %s AND asset_id = ANY(%s::uuid[])" in sql:
            tid, sid, wanted = _as_uuid(p[0]), _as_uuid(p[1]), {str(x) for x in p[2]}
            rows = [
                a for a in t["assets"]
                if a["tenant_id"] == tid and a["site_id"] == sid and str(a["asset_id"]) in wanted and a["retired_at"] is None
            ]
            return _FakeResult(rows)

        if sql.startswith("SELECT asset_id, asset_code, kind FROM lighting.assets WHERE asset_id = %s"):
            aid, tid, sid = _as_uuid(p[0]), _as_uuid(p[1]), _as_uuid(p[2])
            rows = [
                a for a in t["assets"]
                if a["asset_id"] == aid and a["tenant_id"] == tid and a["site_id"] == sid and a["retired_at"] is None
            ]
            return _FakeResult(rows[:1])

        if "FROM lighting.assets a LEFT JOIN lighting.ingestion_bindings b" in sql and "LEFT JOIN lighting.locations l" in sql:
            where_part = sql.rsplit("WHERE ", 1)[1].split(" ORDER BY", 1)[0]
            uid = _as_uuid(p[0])
            user_scopes = {(r["tenant_id"], r["site_id"]) for r in t["users_roles"] if r["user_id"] == uid}
            rows = [a for a in t["assets"] if a["retired_at"] is None and (a["tenant_id"], a["site_id"]) in user_scopes]
            idx = 1
            if "a.tenant_id = %s" in where_part:
                tid = _as_uuid(p[idx]); idx += 1
                rows = [a for a in rows if a["tenant_id"] == tid]
            if "a.site_id = %s" in where_part:
                sid = _as_uuid(p[idx]); idx += 1
                rows = [a for a in rows if a["site_id"] == sid]
            if "a.kind = %s" in where_part:
                kind = p[idx]; idx += 1
                rows = [a for a in rows if a["kind"] == kind]
            enriched = []
            for a in rows:
                b = next((x for x in t["ingestion_bindings"] if x["asset_id"] == a["asset_id"]), {})
                tel_rows = [
                    x for x in (t["telemetry_lighting"] + t["telemetry_led"])
                    if x["asset_id"] == a["asset_id"]
                ]
                tel_rows.sort(key=lambda x: x["source_time"], reverse=True)
                latest = tel_rows[0] if tel_rows else {}
                enriched.append({
                    **a,
                    "is_demo": b.get("is_demo"),
                    "source_time": latest.get("source_time"),
                    "received_time": latest.get("received_time"),
                    "power_w": latest.get("power_w"),
                    "metric_quality": latest.get("metric_quality"),
                    "details": latest.get("details"),
                })
            return _FakeResult(enriched)

        if "FROM lighting.assets a LEFT JOIN lighting.ingestion_bindings b" in sql and "WHERE a.asset_id = %s AND a.retired_at IS NULL" in sql and "EXISTS" not in sql:
            aid = _as_uuid(p[0])
            for a in t["assets"]:
                if a["asset_id"] == aid and a["retired_at"] is None:
                    b = next((x for x in t["ingestion_bindings"] if x["asset_id"] == aid), {})
                    return _FakeResult([{**a, **b}])
            return _FakeResult([])

        if sql.startswith("SELECT a.*, b.is_demo FROM lighting.assets a ") or sql.startswith("SELECT a.* FROM lighting.assets a WHERE "):
            aid = _as_uuid(p[0])
            uid = _as_uuid(p[1])
            user_scopes = {(r["tenant_id"], r["site_id"]) for r in t["users_roles"] if r["user_id"] == uid}
            rows = [
                {**a, "is_demo": next((x.get("is_demo") for x in t["ingestion_bindings"] if x["asset_id"] == a["asset_id"]), None)}
                for a in t["assets"]
                if a["asset_id"] == aid and a["retired_at"] is None and (a["tenant_id"], a["site_id"]) in user_scopes
            ]
            idx = 2
            if "a.tenant_id = %s" in sql:
                tid = _as_uuid(p[idx]); idx += 1
                rows = [a for a in rows if a["tenant_id"] == tid]
            if "a.site_id = %s" in sql:
                sid = _as_uuid(p[idx]); idx += 1
                rows = [a for a in rows if a["site_id"] == sid]
            return _FakeResult(rows[:1])

        if sql.startswith("WITH per_asset AS"):
            bucket_s, tid, sid, start_t, end_t = int(p[0]), _as_uuid(p[1]), _as_uuid(p[2]), p[3], p[4]
            filter_asset = _as_uuid(p[5]) if len(p) > 5 else None
            per_bucket: dict[datetime, dict[UUID, list[dict[str, Any]]]] = {}
            for row in t["telemetry_lighting"]:
                if row["tenant_id"] != tid or row["site_id"] != sid:
                    continue
                if filter_asset is not None and row["asset_id"] != filter_asset:
                    continue
                st = row["source_time"]
                if not (start_t <= st <= end_t):
                    continue
                epoch = int(st.timestamp())
                b_dt = datetime.fromtimestamp((epoch // bucket_s) * bucket_s, tz=timezone.utc)
                per_bucket.setdefault(b_dt, {}).setdefault(row["asset_id"], []).append(row)
            out = []
            for b_dt in sorted(per_bucket):
                power_vals, energy_vals = [], []
                for samples in per_bucket[b_dt].values():
                    pws = [x["power_w"] for x in samples if x.get("power_w") is not None]
                    ews = [x["energy_interval_wh"] for x in samples if x.get("energy_interval_wh") is not None]
                    if pws:
                        power_vals.append(sum(pws) / len(pws))
                    if ews:
                        energy_vals.append(sum(ews))
                out.append({
                    "bucket": b_dt,
                    "power_kw": sum(power_vals) / 1000.0 if power_vals else None,
                    "energy_kwh": sum(energy_vals) / 1000.0 if energy_vals else None,
                    "power_assets": len(power_vals),
                    "energy_assets": len(energy_vals),
                })
            return _FakeResult(out)

        # --- LED CONTENTS ---
        if "UPDATE lighting.led_contents SET status = 'expired'" in sql:
            expired = []
            for c in t["led_contents"]:
                if c["status"] in ("draft", "review", "approved", "scheduled", "active") and c["end_at"] <= now:
                    c["status"] = "expired"
                    c["updated_at"] = now
                    expired.append(c)
            return _FakeResult(expired)

        if sql.startswith("INSERT INTO lighting.led_contents"):
            if not str(p[3]).strip() or not str(p[6]).strip() or not str(p[7]).strip():
                raise _CheckViolation("led_contents required text cannot be blank")
            row = {
                "content_id": _as_uuid(p[0]),
                "tenant_id": _as_uuid(p[1]),
                "site_id": _as_uuid(p[2]),
                "title": p[3],
                "description": p[4],
                "version": 1,
                "status": "draft",
                "author_id": _as_uuid(p[5]),
                "media_uri": p[6],
                "media_type": p[7],
                "file_size_bytes": p[8],
                "width_px": p[9],
                "height_px": p[10],
                "duration_sec": p[11],
                "playlist_items": _unwrap_json(p[12]),
                "content_hash": p[13],
                "manifest_digest": p[14],
                "target_ids": _unwrap_json(p[15]),
                "start_at": p[16],
                "end_at": p[17],
                "time_zone": p[18],
                "brightness_policy_id": p[19],
                "fallback_policy_id": p[20],
                "content_rights_reference": p[21],
                "malware_scan_status": p[22],
                "validation_status": "pending",
                "validation_result": None,
                "validated_at": None,
                "approved_by": None,
                "approved_at": None,
                "active_approval_id": None,
                "approved_manifest_digest": None,
                "revocation_version": 0,
                "last_rejection_reason": None,
                "created_at": now,
                "updated_at": now,
            }
            t["led_contents"].append(row)
            return _FakeResult([row])

        if sql in (
            "SELECT * FROM lighting.led_contents WHERE content_id = %s AND tenant_id = %s AND site_id = %s",
            "SELECT * FROM lighting.led_contents WHERE content_id = %s AND tenant_id = %s AND site_id = %s FOR UPDATE",
        ):
            cid, tid, sid = _as_uuid(p[0]), _as_uuid(p[1]), _as_uuid(p[2])
            return _FakeResult([c for c in t["led_contents"] if c["content_id"] == cid and c["tenant_id"] == tid and c["site_id"] == sid][:1])

        if sql == "SELECT content_id, author_id, approved_by FROM lighting.led_contents WHERE content_id = %s":
            cid = _as_uuid(p[0])
            return _FakeResult([c for c in t["led_contents"] if c["content_id"] == cid][:1])

        if sql.startswith("SELECT count(*) AS cnt FROM lighting.led_contents WHERE ") or (
            sql.startswith("SELECT * FROM lighting.led_contents WHERE ") and "ORDER BY updated_at DESC" in sql
        ):
            tid, sid = _as_uuid(p[0]), _as_uuid(p[1])
            rows = [c for c in t["led_contents"] if c["tenant_id"] == tid and c["site_id"] == sid]
            idx = 2
            if "AND status = %s" in sql:
                rows = [c for c in rows if c["status"] == p[idx]]; idx += 1
            if "AND title ILIKE %s" in sql:
                needle = str(p[idx]).strip("%").lower(); idx += 1
                rows = [c for c in rows if needle in c["title"].lower()]
            if "count(*)" in sql:
                return _FakeResult([{"cnt": len(rows)}])
            limit, offset = p[idx], p[idx + 1]
            rows.sort(key=lambda c: c["updated_at"], reverse=True)
            return _FakeResult(rows[offset : offset + limit])

        if sql.startswith("UPDATE lighting.led_contents SET title=%s"):
            cid = _as_uuid(p[20])
            for c in t["led_contents"]:
                if c["content_id"] == cid:
                    if not str(p[0]).strip():
                        raise _CheckViolation("title must not be blank")
                    c.update({
                        "title": p[0], "description": p[1], "version": p[2], "status": "draft",
                        "media_uri": p[3], "media_type": p[4], "file_size_bytes": p[5],
                        "width_px": p[6], "height_px": p[7], "duration_sec": p[8],
                        "playlist_items": _unwrap_json(p[9]), "content_hash": p[10],
                        "manifest_digest": p[11], "target_ids": _unwrap_json(p[12]),
                        "start_at": p[13], "end_at": p[14], "time_zone": p[15],
                        "brightness_policy_id": p[16], "fallback_policy_id": p[17],
                        "content_rights_reference": p[18], "malware_scan_status": p[19],
                        "validation_status": "pending", "validation_result": None, "validated_at": None,
                        "approved_by": None, "approved_at": None, "active_approval_id": None,
                        "approved_manifest_digest": None, "updated_at": now,
                    })
                    return _FakeResult([c])
            return _FakeResult([])

        if sql.startswith("UPDATE lighting.led_contents SET validation_status=%s"):
            cid = _as_uuid(p[4])
            for c in t["led_contents"]:
                if c["content_id"] == cid:
                    c.update({
                        "validation_status": p[0], "validation_result": _unwrap_json(p[1]),
                        "malware_scan_status": p[2], "validated_at": p[3], "updated_at": now,
                    })
            return _FakeResult([])

        if sql.startswith("UPDATE lighting.led_contents SET status = 'review'"):
            aid, cid = _as_uuid(p[0]), _as_uuid(p[1])
            for c in t["led_contents"]:
                if c["content_id"] == cid:
                    c.update({"status": "review", "active_approval_id": aid, "updated_at": now})
            return _FakeResult([])

        if sql.startswith("UPDATE lighting.led_contents SET status = 'approved'"):
            approver_id, aid, digest, cid = _as_uuid(p[0]), _as_uuid(p[1]), p[2], _as_uuid(p[3])
            for c in t["led_contents"]:
                if c["content_id"] == cid:
                    if approver_id == c["author_id"]:
                        raise _CheckViolation("DSP 03: approved_by cannot equal author_id")
                    c.update({
                        "status": "approved", "approved_by": approver_id, "approved_at": now,
                        "active_approval_id": aid, "approved_manifest_digest": digest,
                        "last_rejection_reason": None, "updated_at": now,
                    })
            return _FakeResult([])

        if sql.startswith("UPDATE lighting.led_contents SET status = 'draft'"):
            reason, cid = p[0], _as_uuid(p[1])
            for c in t["led_contents"]:
                if c["content_id"] == cid:
                    c.update({
                        "status": "draft", "approved_by": None, "approved_at": None,
                        "approved_manifest_digest": None, "last_rejection_reason": reason,
                        "updated_at": now,
                    })
            return _FakeResult([])

        if sql.startswith("UPDATE lighting.led_contents SET status = 'scheduled'"):
            cid = _as_uuid(p[0])
            for c in t["led_contents"]:
                if c["content_id"] == cid:
                    c.update({"status": "scheduled", "updated_at": now})
            return _FakeResult([])

        if sql.startswith("UPDATE lighting.led_contents SET status = 'revoked'"):
            rev, cid = p[0], _as_uuid(p[1])
            for c in t["led_contents"]:
                if c["content_id"] == cid:
                    c.update({"status": "revoked", "revocation_version": rev, "updated_at": now})
            return _FakeResult([])

        if "UPDATE lighting.led_contents c SET status='active'" in sql:
            pub_id = _as_uuid(p[0])
            pub = next((x for x in t["led_publications"] if x["publication_id"] == pub_id), None)
            if pub:
                for c in t["led_contents"]:
                    if c["content_id"] == pub["content_id"] and c["status"] == "scheduled":
                        c.update({"status": "active", "updated_at": now})
            return _FakeResult([])

        # --- LED APPROVALS ---
        if sql.startswith("UPDATE lighting.led_approvals SET status = 'invalidated'"):
            cid = _as_uuid(p[0])
            statuses = ("pending", "approved") if "IN ('pending', 'approved')" in sql else ("pending",)
            for a in t["led_approvals"]:
                if a["content_id"] == cid and a["status"] in statuses:
                    a["status"] = "invalidated"
                    a["decided_at"] = now
            return _FakeResult([])

        if sql.startswith("INSERT INTO lighting.led_approvals"):
            row = {
                "approval_id": _as_uuid(p[0]),
                "content_id": _as_uuid(p[1]),
                "tenant_id": _as_uuid(p[2]),
                "site_id": _as_uuid(p[3]),
                "content_version": p[4],
                "content_hash": p[5],
                "manifest_digest": p[6],
                "author_id": _as_uuid(p[7]),
                "approver_id": None,
                "status": "pending",
                "note": p[8],
                "comment": None,
                "created_at": now,
                "decided_at": None,
            }
            t["led_approvals"].append(row)
            return _FakeResult([row])

        if "SELECT * FROM lighting.led_approvals WHERE content_id = %s ORDER BY created_at DESC" in sql:
            cid = _as_uuid(p[0])
            rows = [a for a in t["led_approvals"] if a["content_id"] == cid]
            rows.sort(key=lambda a: a["created_at"], reverse=True)
            return _FakeResult(rows[:20])

        if "SELECT * FROM lighting.led_approvals WHERE approval_id = %s AND tenant_id = %s AND site_id = %s" in sql:
            aid, tid, sid = _as_uuid(p[0]), _as_uuid(p[1]), _as_uuid(p[2])
            return _FakeResult([a for a in t["led_approvals"] if a["approval_id"] == aid and a["tenant_id"] == tid and a["site_id"] == sid][:1])

        if "SELECT * FROM lighting.led_approvals WHERE approval_id = %s AND content_id = %s AND status = 'approved'" in sql:
            aid, cid = _as_uuid(p[0]), _as_uuid(p[1])
            return _FakeResult([a for a in t["led_approvals"] if a["approval_id"] == aid and a["content_id"] == cid and a["status"] == "approved"][:1])

        if "FROM lighting.led_approvals a JOIN lighting.led_contents c USING (content_id)" in sql:
            rows = []
            for a in t["led_approvals"]:
                c = next((x for x in t["led_contents"] if x["content_id"] == a["content_id"]), None)
                if not c:
                    continue
                if "WHERE a.approval_id = %s" in sql:
                    if a["approval_id"] != _as_uuid(p[0]) or a["tenant_id"] != _as_uuid(p[1]) or a["site_id"] != _as_uuid(p[2]):
                        continue
                else:
                    if a["tenant_id"] != _as_uuid(p[0]) or a["site_id"] != _as_uuid(p[1]):
                        continue
                    if "AND a.status = %s" in sql and a["status"] != p[2]:
                        continue
                rows.append({
                    **a,
                    "content_status": c["status"],
                    "content_title": c["title"],
                    "media_uri": c["media_uri"],
                    "media_type": c["media_type"],
                    "target_ids": c["target_ids"],
                    "start_at": c["start_at"],
                    "end_at": c["end_at"],
                    "time_zone": c["time_zone"],
                })
            rows.sort(key=lambda r: r["created_at"], reverse=True)
            return _FakeResult(rows)

        if sql.startswith("UPDATE lighting.led_approvals SET status = 'approved'") or sql.startswith("UPDATE lighting.led_approvals SET status = 'rejected'"):
            new_st = "approved" if "'approved'" in sql else "rejected"
            approver_id, comment, aid = _as_uuid(p[0]), p[1], _as_uuid(p[2])
            for a in t["led_approvals"]:
                if a["approval_id"] == aid:
                    if approver_id == a["author_id"]:
                        raise _CheckViolation("DSP 03: approver_id cannot equal author_id")
                    a.update({"status": new_st, "approver_id": approver_id, "comment": comment, "decided_at": now})
                    return _FakeResult([a])
            return _FakeResult([])

        # --- LED PUBLICATIONS & TARGETS ---
        if "UPDATE lighting.led_publications SET status = 'expired'" in sql:
            cid = _as_uuid(p[0])
            out = []
            for pub in t["led_publications"]:
                if pub["content_id"] == cid and pub["status"] in ("requested", "distributing", "ready", "active"):
                    pub.update({"status": "expired", "completed_at": now})
                    out.append(pub)
            return _FakeResult(out)

        if "UPDATE lighting.led_publications SET status = 'revoked'" in sql:
            reason, actor, cid = p[0], _as_uuid(p[1]), _as_uuid(p[2])
            out = []
            for pub in t["led_publications"]:
                if pub["content_id"] == cid and pub["status"] in ("requested", "distributing", "ready", "active"):
                    pub.update({"status": "revoked", "revoke_reason": reason, "revoked_by": actor, "revoked_at": now, "completed_at": now})
                    out.append(pub)
            return _FakeResult(out)

        if sql.startswith("INSERT INTO lighting.led_publications"):
            row = {
                "publication_id": _as_uuid(p[0]), "content_id": _as_uuid(p[1]),
                "approval_id": _as_uuid(p[2]), "tenant_id": _as_uuid(p[3]),
                "site_id": _as_uuid(p[4]), "manifest_id": _as_uuid(p[5]),
                "content_version": p[6], "content_hash": p[7], "manifest_signature": p[8],
                "manifest_json": _unwrap_json(p[9]), "schedule_mode": p[10],
                "requested_start_at": p[11], "expires_at": p[12],
                "status": "distributing", "publisher_id": _as_uuid(p[13]),
                "idempotency_key": p[14], "note": p[15],
                "revoke_reason": None, "revoked_by": None, "revoked_at": None,
                "requested_at": now, "completed_at": None,
            }
            t["led_publications"].append(row)
            return _FakeResult([row])

        if "SELECT * FROM lighting.led_publications WHERE content_id = %s ORDER BY requested_at DESC LIMIT 1" in sql:
            cid = _as_uuid(p[0])
            rows = [x for x in t["led_publications"] if x["content_id"] == cid]
            rows.sort(key=lambda x: x["requested_at"], reverse=True)
            return _FakeResult(rows[:1])

        if "SELECT * FROM lighting.led_publications WHERE tenant_id = %s AND site_id = %s AND publisher_id = %s AND idempotency_key = %s" in sql:
            tid, sid, pub_uid, ikey = _as_uuid(p[0]), _as_uuid(p[1]), _as_uuid(p[2]), p[3]
            return _FakeResult([
                x for x in t["led_publications"]
                if x["tenant_id"] == tid and x["site_id"] == sid and x["publisher_id"] == pub_uid and x["idempotency_key"] == ikey
            ][:1])

        if "SELECT p.publication_id, p.content_id, p.manifest_id" in sql:
            tid, sid, aid, check_now = _as_uuid(p[0]), _as_uuid(p[1]), _as_uuid(p[2]), p[3]
            matches = []
            for pub in t["led_publications"]:
                if pub["tenant_id"] != tid or pub["site_id"] != sid:
                    continue
                if pub["status"] not in ("requested", "distributing", "ready", "active"):
                    continue
                c = next((x for x in t["led_contents"] if x["content_id"] == pub["content_id"]), None)
                if not c or c["status"] not in ("scheduled", "active") or c["end_at"] <= check_now:
                    continue
                tgt = next((x for x in t["led_publication_targets"] if x["publication_id"] == pub["publication_id"] and x["asset_id"] == aid), None)
                if not tgt or tgt["status"] in ("revoked", "expired", "failed"):
                    continue
                matches.append({
                    "publication_id": pub["publication_id"], "content_id": pub["content_id"],
                    "manifest_id": pub["manifest_id"], "manifest_json": pub["manifest_json"],
                    "requested_start_at": pub["requested_start_at"], "expires_at": pub["expires_at"],
                    "title": c["title"], "version": c["version"], "content_hash": c["content_hash"],
                    "fallback_policy_id": c["fallback_policy_id"], "content_status": c["status"],
                    "requested_at": pub["requested_at"],
                })
            matches.sort(key=lambda x: x["requested_at"], reverse=True)
            return _FakeResult(matches[:1])

        if "SELECT p.content_id, p.publisher_id, c.author_id, c.approved_by FROM lighting.led_publications p" in sql:
            pub_id = _as_uuid(p[0])
            pub = next((x for x in t["led_publications"] if x["publication_id"] == pub_id), None)
            if not pub:
                return _FakeResult([])
            c = next((x for x in t["led_contents"] if x["content_id"] == pub["content_id"]), None)
            if not c:
                return _FakeResult([])
            return _FakeResult([{"content_id": c["content_id"], "publisher_id": pub["publisher_id"], "author_id": c["author_id"], "approved_by": c["approved_by"]}])

        if "SELECT p.*, c.status AS content_status FROM lighting.led_publications p" in sql:
            rows = []
            for pub in t["led_publications"]:
                c = next((x for x in t["led_contents"] if x["content_id"] == pub["content_id"]), None)
                if not c:
                    continue
                if "WHERE p.publication_id = %s" in sql:
                    if pub["publication_id"] != _as_uuid(p[0]) or pub["tenant_id"] != _as_uuid(p[1]) or pub["site_id"] != _as_uuid(p[2]):
                        continue
                else:
                    if pub["tenant_id"] != _as_uuid(p[0]) or pub["site_id"] != _as_uuid(p[1]):
                        continue
                rows.append({**pub, "content_status": c["status"]})
            rows.sort(key=lambda r: r["requested_at"], reverse=True)
            return _FakeResult(rows)

        if sql.startswith("UPDATE lighting.led_publications SET status=%s"):
            pub_st, _, pub_id = p[0], p[1], _as_uuid(p[2])
            for pub in t["led_publications"]:
                if pub["publication_id"] == pub_id and pub["status"] not in ("revoked", "expired"):
                    pub["status"] = pub_st
                    if pub_st in ("active", "failed"):
                        pub["completed_at"] = now
            return _FakeResult([])

        if sql.startswith("INSERT INTO lighting.led_publication_targets"):
            row = {
                "publication_id": _as_uuid(p[0]), "asset_id": _as_uuid(p[1]),
                "command_id": _as_uuid(p[2]), "status": "pending",
                "message": "Queued for signed MQTT distribution", "updated_at": now,
            }
            t["led_publication_targets"].append(row)
            return _FakeResult([row])

        if sql == "SELECT * FROM lighting.led_publication_targets WHERE publication_id = %s ORDER BY asset_id":
            pub_id = _as_uuid(p[0])
            rows = [x for x in t["led_publication_targets"] if x["publication_id"] == pub_id]
            rows.sort(key=lambda x: str(x["asset_id"]))
            return _FakeResult(rows)

        if sql == "SELECT status FROM lighting.led_publication_targets WHERE publication_id=%s":
            pub_id = _as_uuid(p[0])
            return _FakeResult([{"status": x["status"]} for x in t["led_publication_targets"] if x["publication_id"] == pub_id])

        if sql.startswith("UPDATE lighting.led_publication_targets SET status = 'expired'"):
            pub_id = _as_uuid(p[0])
            for x in t["led_publication_targets"]:
                if x["publication_id"] == pub_id and x["status"] not in ("revoked", "failed"):
                    x.update({"status": "expired", "message": "Content expired; switching to approved fallback", "updated_at": now})
            return _FakeResult([])

        if sql.startswith("UPDATE lighting.led_publication_targets SET status = 'revoked'"):
            cmd_id, msg, pub_id, aid = _as_uuid(p[0]), p[1], _as_uuid(p[2]), _as_uuid(p[3])
            for x in t["led_publication_targets"]:
                if x["publication_id"] == pub_id and x["asset_id"] == aid:
                    x.update({"status": "revoked", "command_id": cmd_id, "message": msg, "updated_at": now})
                    return _FakeResult([x])
            return _FakeResult([])

        if sql.startswith("UPDATE lighting.led_publication_targets SET status='transferring'"):
            pub_id, aid = _as_uuid(p[0]), _as_uuid(p[1])
            for x in t["led_publication_targets"]:
                if x["publication_id"] == pub_id and x["asset_id"] == aid and x["status"] == "pending":
                    x.update({"status": "transferring", "message": "Signed manifest dispatched over MQTT 5", "updated_at": now})
            return _FakeResult([])

        if sql.startswith("UPDATE lighting.led_publication_targets SET status=%s"):
            st, msg, pub_id, aid = p[0], p[1], _as_uuid(p[2]), _as_uuid(p[3])
            for x in t["led_publication_targets"]:
                if x["publication_id"] == pub_id and x["asset_id"] == aid:
                    x.update({"status": st, "message": msg, "updated_at": now})
            return _FakeResult([])

        if sql.startswith("UPDATE lighting.led_publication_targets SET message=%s"):
            msg, pub_id, aid = p[0], _as_uuid(p[1]), _as_uuid(p[2])
            for x in t["led_publication_targets"]:
                if x["publication_id"] == pub_id and x["asset_id"] == aid:
                    x.update({"message": msg, "updated_at": now})
            return _FakeResult([])

        # --- EMERGENCY CHALLENGES, BROADCASTS & TARGETS ---
        if sql.startswith("INSERT INTO lighting.emergency_challenges"):
            row = {
                "challenge_id": _as_uuid(p[0]), "tenant_id": _as_uuid(p[1]), "site_id": _as_uuid(p[2]),
                "requested_by": _as_uuid(p[3]), "payload_hash": p[4], "payload_json": _unwrap_json(p[5]),
                "created_at": p[6], "expires_at": p[7], "used_at": None, "verified_by": None, "verification_method": None,
            }
            t["emergency_challenges"].append(row)
            return _FakeResult([row])

        if "SELECT * FROM lighting.emergency_challenges WHERE challenge_id = %s" in sql:
            cid, tid, sid = _as_uuid(p[0]), _as_uuid(p[1]), _as_uuid(p[2])
            return _FakeResult([x for x in t["emergency_challenges"] if x["challenge_id"] == cid and x["tenant_id"] == tid and x["site_id"] == sid][:1])

        if sql.startswith("UPDATE lighting.emergency_challenges SET used_at"):
            ver, method, cid = _as_uuid(p[0]), p[1], _as_uuid(p[2])
            for x in t["emergency_challenges"]:
                if x["challenge_id"] == cid:
                    x.update({"used_at": now, "verified_by": ver, "verification_method": method})
            return _FakeResult([])

        if "UPDATE lighting.emergency_broadcasts SET status = 'expired'" in sql:
            out = []
            for b in t["emergency_broadcasts"]:
                if b["status"] == "active" and b["expires_at"] <= now:
                    b.update({"status": "expired", "ended_at": now, "end_reason": "TTL_EXPIRED"})
                    out.append(b)
            return _FakeResult(out)

        if sql.startswith("INSERT INTO lighting.emergency_broadcasts"):
            if not str(p[4]).strip() or not str(p[5]).strip():
                raise _CheckViolation("emergency title/message must not be blank")
            row = {
                "broadcast_id": _as_uuid(p[0]), "challenge_id": _as_uuid(p[1]),
                "tenant_id": _as_uuid(p[2]), "site_id": _as_uuid(p[3]),
                "title": p[4], "message": p[5], "severity": p[6], "priority": "emergency",
                "authority_name": p[7], "reason": p[8], "requested_by": _as_uuid(p[9]),
                "verified_by": _as_uuid(p[10]), "auth_method": p[11], "ttl_seconds": p[12],
                "status": "active", "activated_at": p[13], "expires_at": p[14],
                "ended_at": None, "ended_by": None, "end_reason": None, "idempotency_key": p[15],
            }
            t["emergency_broadcasts"].append(row)
            return _FakeResult([row])

        if "SELECT 1 FROM lighting.emergency_broadcasts b JOIN lighting.emergency_broadcast_targets t" in sql:
            aid, bid, check_now = _as_uuid(p[0]), _as_uuid(p[1]), p[2]
            active_states = ("queued", "sent", "acknowledged", "active")
            filter_target_state = "t.state IN ('queued', 'sent', 'acknowledged', 'active')" in sql
            for b in t["emergency_broadcasts"]:
                if b["broadcast_id"] != bid and b["status"] == "active" and b["expires_at"] > check_now:
                    if any(
                        x["broadcast_id"] == b["broadcast_id"]
                        and x["asset_id"] == aid
                        and (not filter_target_state or x["state"] in active_states)
                        for x in t["emergency_broadcast_targets"]
                    ):
                        return _FakeResult([{"?column?": 1}])
            return _FakeResult([])

        if "SELECT b.broadcast_id, t.previous_content_id" in sql:
            aid, bid, check_now = _as_uuid(p[0]), _as_uuid(p[1]), p[2]
            active_states = ("queued", "sent", "acknowledged", "active")
            filter_target_state = "t.state IN ('queued', 'sent', 'acknowledged', 'active')" in sql
            rows = []
            for b in t["emergency_broadcasts"]:
                if b["broadcast_id"] != bid and b["status"] == "active" and b["expires_at"] > check_now:
                    for tg in t["emergency_broadcast_targets"]:
                        if (
                            tg["broadcast_id"] == b["broadcast_id"]
                            and tg["asset_id"] == aid
                            and (not filter_target_state or tg["state"] in active_states)
                        ):
                            rows.append({**tg, "broadcast_id": b["broadcast_id"], "activated_at": b["activated_at"]})
            rows.sort(key=lambda r: r["activated_at"], reverse=True)
            return _FakeResult(rows[:1])

        if "SELECT b.*, t.state AS target_state, t.override_command_id FROM lighting.emergency_broadcasts b" in sql:
            tid, sid, aid, check_now = _as_uuid(p[0]), _as_uuid(p[1]), _as_uuid(p[2]), p[3]
            active_states = ("queued", "sent", "acknowledged", "active")
            filter_target_state = "t.state IN ('queued', 'sent', 'acknowledged', 'active')" in sql
            rows = []
            for b in t["emergency_broadcasts"]:
                if b["tenant_id"] == tid and b["site_id"] == sid and b["status"] == "active" and b["expires_at"] > check_now:
                    for tg in t["emergency_broadcast_targets"]:
                        if (
                            tg["broadcast_id"] == b["broadcast_id"]
                            and tg["asset_id"] == aid
                            and (not filter_target_state or tg["state"] in active_states)
                        ):
                            rows.append({**b, "target_state": tg["state"], "override_command_id": tg["override_command_id"]})
            rows.sort(key=lambda r: r["activated_at"], reverse=True)
            return _FakeResult(rows[:1])

        if sql.startswith("UPDATE lighting.emergency_broadcasts SET status = 'superseded'"):
            reason, bid = p[0], _as_uuid(p[1])
            for b in t["emergency_broadcasts"]:
                if b["broadcast_id"] == bid and b["status"] == "active":
                    b.update({"status": "superseded", "ended_at": now, "end_reason": reason})
            return _FakeResult([])

        if sql.startswith("UPDATE lighting.emergency_broadcasts SET status = 'cancelled'"):
            ended_by, reason, bid = _as_uuid(p[0]), p[1], _as_uuid(p[2])
            for b in t["emergency_broadcasts"]:
                if b["broadcast_id"] == bid:
                    b.update({"status": "cancelled", "ended_at": now, "ended_by": ended_by, "end_reason": reason})
                    return _FakeResult([b])
            return _FakeResult([])

        if sql == "SELECT requested_by, verified_by FROM lighting.emergency_broadcasts WHERE broadcast_id = %s":
            bid = _as_uuid(p[0])
            return _FakeResult([b for b in t["emergency_broadcasts"] if b["broadcast_id"] == bid][:1])

        if sql == "SELECT * FROM lighting.emergency_broadcasts WHERE broadcast_id = %s":
            bid = _as_uuid(p[0])
            return _FakeResult([b for b in t["emergency_broadcasts"] if b["broadcast_id"] == bid][:1])

        if "SELECT * FROM lighting.emergency_broadcasts WHERE challenge_id = %s" in sql:
            cid, tid, sid, ikey, uid = _as_uuid(p[0]), _as_uuid(p[1]), _as_uuid(p[2]), p[3], _as_uuid(p[4])
            return _FakeResult([
                b for b in t["emergency_broadcasts"]
                if b["challenge_id"] == cid and b["tenant_id"] == tid and b["site_id"] == sid
                and b["idempotency_key"] == ikey and (b["verified_by"] == uid or b["requested_by"] == uid)
            ][:1])

        if "SELECT * FROM lighting.emergency_broadcasts WHERE tenant_id = %s AND site_id = %s AND requested_by = %s AND idempotency_key = %s" in sql:
            tid, sid, req_by, ikey = _as_uuid(p[0]), _as_uuid(p[1]), _as_uuid(p[2]), p[3]
            rows = [
                b for b in t["emergency_broadcasts"]
                if b["tenant_id"] == tid and b["site_id"] == sid and b["requested_by"] == req_by and b["idempotency_key"] == ikey
            ]
            rows.sort(key=lambda r: r["activated_at"], reverse=True)
            return _FakeResult(rows[:1])

        if "SELECT * FROM lighting.emergency_broadcasts WHERE broadcast_id = %s AND tenant_id = %s AND site_id = %s" in sql:
            bid, tid, sid = _as_uuid(p[0]), _as_uuid(p[1]), _as_uuid(p[2])
            return _FakeResult([b for b in t["emergency_broadcasts"] if b["broadcast_id"] == bid and b["tenant_id"] == tid and b["site_id"] == sid][:1])

        if sql.startswith("SELECT * FROM lighting.emergency_broadcasts WHERE tenant_id = %s AND site_id = %s"):
            tid, sid = _as_uuid(p[0]), _as_uuid(p[1])
            rows = [b for b in t["emergency_broadcasts"] if b["tenant_id"] == tid and b["site_id"] == sid]
            if "AND status = %s" in sql:
                rows = [b for b in rows if b["status"] == p[2]]
            rows.sort(key=lambda r: r["activated_at"], reverse=True)
            return _FakeResult(rows[:100])

        if sql.startswith("INSERT INTO lighting.emergency_broadcast_targets"):
            row = {
                "broadcast_id": _as_uuid(p[0]), "asset_id": _as_uuid(p[1]),
                "previous_content_id": _as_uuid(p[2]), "previous_publication_id": _as_uuid(p[3]),
                "previous_manifest_id": _as_uuid(p[4]), "override_command_id": _as_uuid(p[5]),
                "restore_command_id": None, "state": "queued", "sent_at": None, "ack_at": None,
                "restored_at": None, "reason": "Emergency override queued for MQTT dispatch",
            }
            t["emergency_broadcast_targets"].append(row)
            return _FakeResult([row])

        if sql == "SELECT * FROM lighting.emergency_broadcast_targets WHERE broadcast_id = %s ORDER BY asset_id":
            bid = _as_uuid(p[0])
            rows = [x for x in t["emergency_broadcast_targets"] if x["broadcast_id"] == bid]
            rows.sort(key=lambda x: str(x["asset_id"]))
            return _FakeResult(rows)

        if "SELECT count(*) AS cnt FROM lighting.emergency_broadcast_targets WHERE broadcast_id = %s" in sql:
            bid = _as_uuid(p[0])
            cnt = sum(1 for x in t["emergency_broadcast_targets"] if x["broadcast_id"] == bid and x["state"] in ("queued", "sent", "acknowledged", "active"))
            return _FakeResult([{"cnt": cnt}])

        if sql.startswith("UPDATE lighting.emergency_broadcast_targets SET state = 'restored'"):
            cmd_id, reason, bid, aid = _as_uuid(p[0]), p[1], _as_uuid(p[2]), _as_uuid(p[3])
            for x in t["emergency_broadcast_targets"]:
                if x["broadcast_id"] == bid and x["asset_id"] == aid:
                    x.update({"state": "restored", "restore_command_id": cmd_id, "restored_at": now, "reason": reason})
            return _FakeResult([])

        if sql.startswith("UPDATE lighting.emergency_broadcast_targets SET state='failed'"):
            reason, bid, aid = p[0], _as_uuid(p[1]), _as_uuid(p[2])
            for x in t["emergency_broadcast_targets"]:
                if x["broadcast_id"] == bid and x["asset_id"] == aid:
                    x.update({"state": "failed", "reason": reason})
            return _FakeResult([])

        if sql.startswith("UPDATE lighting.emergency_broadcast_targets SET state='restored'"):
            reason, bid, aid = p[0], _as_uuid(p[1]), _as_uuid(p[2])
            for x in t["emergency_broadcast_targets"]:
                if x["broadcast_id"] == bid and x["asset_id"] == aid:
                    x.update({"state": "restored", "restored_at": now, "reason": reason})
            return _FakeResult([])

        if sql.startswith("UPDATE lighting.emergency_broadcast_targets SET state = 'expired'"):
            if len(p) == 3:
                reason, bid, aid = p[0], _as_uuid(p[1]), _as_uuid(p[2])
            else:
                reason, bid, aid = "Superseded by newer active emergency broadcast", _as_uuid(p[0]), _as_uuid(p[1])
            for x in t["emergency_broadcast_targets"]:
                if x["broadcast_id"] == bid and x["asset_id"] == aid:
                    x.update({"state": "expired", "restored_at": now, "reason": reason})
            return _FakeResult([])

        if sql.startswith("UPDATE lighting.emergency_broadcast_targets SET state='sent'"):
            bid, aid = _as_uuid(p[0]), _as_uuid(p[1])
            for x in t["emergency_broadcast_targets"]:
                if x["broadcast_id"] == bid and x["asset_id"] == aid and x["state"] == "queued":
                    x.update({"state": "sent", "sent_at": now, "reason": "Signed emergency override dispatched over MQTT 5"})
            return _FakeResult([])

        if sql.startswith("UPDATE lighting.emergency_broadcast_targets SET state=%s"):
            st, reason, bid, aid = p[0], p[1], _as_uuid(p[2]), _as_uuid(p[3])
            for x in t["emergency_broadcast_targets"]:
                if x["broadcast_id"] == bid and x["asset_id"] == aid and x["state"] in ("queued", "sent", "acknowledged"):
                    x.update({"state": st, "ack_at": now, "reason": reason})
            return _FakeResult([])

        # --- LED COMMANDS OUTBOX ---
        if sql.startswith("INSERT INTO lighting.led_commands"):
            cmd_type = next(
                ct for ct in ("activate_manifest", "revoke_manifest", "expire_manifest", "emergency_override", "emergency_clear")
                if f"'{ct}'" in sql
            )
            prio = next(
                pr for pr in ("emergency", "approved_override", "schedule", "operator")
                if f"'{pr}'" in sql
            )
            exp = p[7] if len(p) > 7 else (now + timedelta(seconds=120))
            row = {
                "command_id": _as_uuid(p[0]), "tenant_id": _as_uuid(p[1]), "site_id": _as_uuid(p[2]),
                "asset_id": _as_uuid(p[3]), "user_id": _as_uuid(p[4]), "command_type": cmd_type,
                "priority": prio, "reference_id": _as_uuid(p[5]), "payload": _unwrap_json(p[6]),
                "state": "queued", "created_at": now, "expires_at": exp, "sent_at": None,
                "ack_at": None, "updated_at": now, "attempts": 0, "reason": None, "result": None,
            }
            t["led_commands"].append(row)
            return _FakeResult([row])

        if "FROM lighting.led_commands c JOIN lighting.ingestion_bindings b" in sql and "WHERE c.command_id = %s" in sql:
            cid = _as_uuid(p[0])
            for c in t["led_commands"]:
                if c["command_id"] == cid:
                    b = next((x for x in t["ingestion_bindings"] if x["asset_id"] == c["asset_id"]), None)
                    if b:
                        return _FakeResult([{**c, **b}])
            return _FakeResult([])

        if "FROM lighting.led_commands c JOIN lighting.ingestion_bindings b" in sql and "WHERE c.state='queued'" in sql:
            prio_order = {"emergency": 0, "approved_override": 1, "schedule": 2, "operator": 2}
            rows = []
            for c in t["led_commands"]:
                if c["state"] == "queued" and c["expires_at"] > now:
                    b = next((x for x in t["ingestion_bindings"] if x["asset_id"] == c["asset_id"]), None)
                    if b:
                        rows.append({**c, **b})
            rows.sort(key=lambda r: (prio_order.get(r["priority"], 2), r["created_at"]))
            return _FakeResult(rows[:50])

        if sql.startswith("UPDATE lighting.led_commands SET state='sent'"):
            sent_at, cid = p[0], _as_uuid(p[1])
            for c in t["led_commands"]:
                if c["command_id"] == cid:
                    c.update({"state": "sent", "sent_at": sent_at, "attempts": c["attempts"] + 1, "updated_at": now})
            return _FakeResult([])

        if sql.startswith("UPDATE lighting.led_commands SET state='expired'"):
            out = []
            for c in t["led_commands"]:
                if c["state"] in ("queued", "sent") and c["expires_at"] < now:
                    c.update({"state": "expired", "reason": "LED command expired before acknowledgement", "updated_at": now})
                    out.append(c)
            return _FakeResult(out)

        if sql.startswith("UPDATE lighting.led_commands SET state=%s"):
            st, res, reason, cid = p[0], _unwrap_json(p[1]), p[2], _as_uuid(p[3])
            for c in t["led_commands"]:
                if c["command_id"] == cid and c["state"] in ("queued", "sent", "acknowledged", "executed"):
                    c.update({"state": st, "ack_at": now, "result": res, "reason": reason, "updated_at": now})
                    return _FakeResult([{"command_id": c["command_id"]}])
            return _FakeResult([])

        # --- STAGING DIMMING COMMANDS & REQUESTS ---
        if "SELECT request_hash, response FROM lighting.staging_requests" in sql:
            uid, ikey = _as_uuid(p[0]), p[1]
            return _FakeResult([r for r in t["staging_requests"] if r["user_id"] == uid and r["idempotency_key"] == ikey][:1])

        if sql.startswith("INSERT INTO lighting.staging_requests"):
            t["staging_requests"].append({
                "user_id": _as_uuid(p[0]), "idempotency_key": p[1],
                "request_hash": p[2], "response": _unwrap_json(p[3]), "created_at": now,
            })
            return _FakeResult([])

        if sql.startswith("INSERT INTO lighting.staging_audit"):
            t["staging_audit"].append({"user_id": _as_uuid(p[0]), "batch_id": _as_uuid(p[1]), "details": _unwrap_json(p[2])})
            return _FakeResult([])

        if sql.startswith("INSERT INTO lighting.staging_commands"):
            row = {
                "command_id": _as_uuid(p[0]), "batch_id": _as_uuid(p[1]), "tenant_id": _as_uuid(p[2]),
                "site_id": _as_uuid(p[3]), "asset_id": _as_uuid(p[4]), "user_id": _as_uuid(p[5]),
                "brightness": p[6], "state": "queued", "created_at": now, "expires_at": p[7],
                "priority": p[8], "approval_ref": _as_uuid(p[9]), "policy_version": p[10],
                "requested_reason": p[11], "sent_at": None, "ack_at": None, "verified_at": None,
                "updated_at": now, "attempts": 0, "reason": None, "result": None,
            }
            t["staging_commands"].append(row)
            return _FakeResult([row])

        if "FROM lighting.staging_commands c JOIN lighting.assets a" in sql:
            cid, uid = _as_uuid(p[0]), _as_uuid(p[1])
            user_scopes = {(r["tenant_id"], r["site_id"]) for r in t["users_roles"] if r["user_id"] == uid}
            for c in t["staging_commands"]:
                if c["command_id"] == cid:
                    a = next((x for x in t["assets"] if x["asset_id"] == c["asset_id"]), None)
                    if a and (a["tenant_id"], a["site_id"]) in user_scopes:
                        return _FakeResult([{**c, "asset_code": a["asset_code"], "device_id": a["device_id"]}])
            return _FakeResult([])

        if "FROM lighting.staging_commands c JOIN lighting.ingestion_bindings b" in sql and "WHERE command_id=%s" in sql:
            cid = _as_uuid(p[0])
            for c in t["staging_commands"]:
                if c["command_id"] == cid:
                    b = next((x for x in t["ingestion_bindings"] if x["asset_id"] == c["asset_id"]), None)
                    if b:
                        return _FakeResult([{**c, **b}])
            return _FakeResult([])

        if "FROM lighting.staging_commands c JOIN lighting.ingestion_bindings b" in sql and "WHERE c.state='queued'" in sql:
            rows = []
            for c in t["staging_commands"]:
                if c["state"] == "queued" and c["expires_at"] > now:
                    b = next((x for x in t["ingestion_bindings"] if x["asset_id"] == c["asset_id"]), None)
                    if b:
                        rows.append({**c, **b})
            return _FakeResult(rows[:50])

        if sql.startswith("UPDATE lighting.staging_commands SET state='sent'"):
            sent_at, cid = p[0], _as_uuid(p[1])
            for c in t["staging_commands"]:
                if c["command_id"] == cid:
                    c.update({"state": "sent", "sent_at": sent_at, "attempts": c["attempts"] + 1, "updated_at": now})
            return _FakeResult([])

        if sql.startswith("UPDATE lighting.staging_commands SET state=%s"):
            st, res_json, reason, cid = p[0], p[1], p[2], _as_uuid(p[3])
            for c in t["staging_commands"]:
                if c["command_id"] == cid and c["state"] in ("queued", "sent", "acknowledged", "executed"):
                    c.update({"state": st, "ack_at": now, "result": json.loads(res_json), "reason": reason, "updated_at": now})
                    return _FakeResult([{"command_id": c["command_id"]}])
            return _FakeResult([])

        if sql.startswith("UPDATE lighting.staging_commands c SET state='verified'"):
            verified = []
            for c in t["staging_commands"]:
                if c["state"] not in ("sent", "acknowledged", "executed") or c["sent_at"] is None:
                    continue
                for tel in t["telemetry_lighting"]:
                    if tel["asset_id"] != c["asset_id"] or tel.get("clock_quality") != "synced":
                        continue
                    if not (c["sent_at"] <= tel["source_time"] <= c["expires_at"] and c["sent_at"] <= tel["received_time"] <= c["expires_at"]):
                        continue
                    dim = ((tel.get("details") or {}).get("metrics") or {}).get("dimming_pct") or {}
                    if dim.get("quality") == "measured" and int(dim.get("value", -1)) == int(c["brightness"]):
                        c.update({
                            "state": "verified",
                            "verified_at": tel["received_time"],
                            "updated_at": now,
                            "reason": "Matched a newer synced measured telemetry report",
                        })
                        verified.append(c)
                        break
            return _FakeResult(verified)

        if sql.startswith("UPDATE lighting.staging_commands SET state='expired'"):
            expired = []
            for c in t["staging_commands"]:
                if c["state"] in ("queued", "sent", "acknowledged", "executed") and c["expires_at"] < now:
                    c.update({"state": "expired", "reason": "No matching telemetry before deadline", "updated_at": now})
                    expired.append(c)
            return _FakeResult(expired)

        raise AssertionError(f"Unhandled SQL in InMemoryStagingDB: {sql}")


class _EventSelector:
    def __init__(self):
        self._ev = threading.Event()

    def select(self, timeout=None):
        self._ev.wait(timeout=0.05 if timeout is None else min(timeout, 0.05))
        self._ev.clear()
        return []

    def close(self):
        self._ev.set()


class _InProcessEventLoop(asyncio.BaseEventLoop):
    """Socketless asyncio event loop for deterministic in-process ASGI tests on all platforms."""

    def __init__(self):
        self._selector = _EventSelector()
        super().__init__()

    def _write_to_self(self):
        self._selector._ev.set()

    def _process_events(self, event_list):
        pass

    def _make_self_pipe(self):
        pass

    def _close_self_pipe(self):
        pass

    def close(self):
        super().close()
        self._selector.close()


class AsgiClient:
    """Minimal stdlib+anyio ASGI HTTP client (zero sockets, zero httpx dependency)."""

    def __init__(self, app: FastAPI):
        self.app = app

    def request(
        self,
        method: str,
        path: str,
        *,
        headers: dict[str, str] | None = None,
        json_body: Any = None,
        form_body: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
    ) -> SimpleNamespace:
        req_headers = {k.lower(): v for k, v in (headers or {}).items()}
        body = b""
        if json_body is not None:
            body = json.dumps(json_body).encode("utf-8")
            req_headers.setdefault("content-type", "application/json")
        elif form_body is not None:
            body = urlencode(form_body).encode("utf-8")
            req_headers.setdefault("content-type", "application/x-www-form-urlencoded")

        query_string = urlencode({k: v for k, v in (params or {}).items() if v is not None}).encode("utf-8")
        if "?" in path:
            path, extra_qs = path.split("?", 1)
            query_string = (extra_qs.encode("utf-8") + (b"&" + query_string if query_string else b""))

        raw_headers = [(k.encode("latin-1"), v.encode("latin-1")) for k, v in req_headers.items()]
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": method.upper(),
            "scheme": "http",
            "path": path,
            "raw_path": path.encode("ascii"),
            "query_string": query_string,
            "headers": raw_headers,
            "client": ("127.0.0.1", 50000),
            "server": ("testserver", 80),
        }

        status_holder: dict[str, Any] = {"status": 500, "headers": {}, "chunks": []}

        async def _call():
            sent = False

            async def receive():
                nonlocal sent
                if not sent:
                    sent = True
                    return {"type": "http.request", "body": body, "more_body": False}
                return {"type": "http.disconnect"}

            async def send(event):
                if event["type"] == "http.response.start":
                    status_holder["status"] = event["status"]
                    status_holder["headers"] = {
                        k.decode("latin-1").lower(): v.decode("latin-1")
                        for k, v in event.get("headers", [])
                    }
                elif event["type"] == "http.response.body":
                    status_holder["chunks"].append(event.get("body", b""))

            await self.app(scope, receive, send)

        if sys.platform == "win32":
            anyio.run(_call, backend_options={"loop_factory": _InProcessEventLoop})
        else:
            anyio.run(_call)
        raw_text = b"".join(status_holder["chunks"]).decode("utf-8", errors="replace")

        def _json():
            return json.loads(raw_text) if raw_text else None

        return SimpleNamespace(
            status_code=status_holder["status"],
            headers=status_holder["headers"],
            text=raw_text,
            json=_json,
        )


class Week08E2EIntegrationAndAuditTests(unittest.TestCase):
    """Full End-to-End API tests for LED Workflow, Revoke, Emergency 2FA, FE contracts, and SEC 04 Audit."""

    def setUp(self) -> None:
        self.db = InMemoryStagingDB()
        self._originals: list[tuple[Any, str, Any]] = []

        def _patch(obj: Any, attr: str, value: Any) -> None:
            self._originals.append((obj, attr, getattr(obj, attr)))
            setattr(obj, attr, value)

        for mod in (audit, led_workflow, emergency, admin_audit, controls_api, dispatcher_mod):
            _patch(mod, "connection", self.db.connection)

        _patch(sec_mod, "get_auth_session", self.db.get_auth_session)
        for fn_name in (
            "create_auth_session",
            "get_auth_session",
            "rotate_auth_session",
            "revoke_auth_session",
            "get_user_by_username",
            "get_user_by_id",
            "get_user_roles",
            "get_user_scopes",
            "upsert_user_mfa",
        ):
            _patch(auth_router, fn_name, getattr(self.db, fn_name))

        app = FastAPI(title="W8 E2E Test App")
        install_runtime_middleware(app)
        app.include_router(auth_router.router, prefix="/api/v1/auth")
        app.include_router(controls_api.router, prefix="/api/v1")
        app.include_router(led_workflow.router, prefix="/api/v1")
        app.include_router(emergency.router, prefix="/api/v1")
        app.include_router(admin_audit.router, prefix="/api/v1")
        self.client = AsgiClient(app)

    def tearDown(self) -> None:
        for obj, attr, orig in reversed(self._originals):
            setattr(obj, attr, orig)

    def _headers(self, token: str, tenant_id: UUID = TENANT_ID, site_id: UUID = SITE_ID, **extra: str) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {token}",
            "X-Tenant-Id": str(tenant_id),
            "X-Site-Id": str(site_id),
            **extra,
        }

    def _login(self, username: str, password: str, *, form: bool = False) -> dict[str, Any]:
        if form:
            res = self.client.request("POST", "/api/v1/auth/login", form_body={"username": username, "password": password})
        else:
            res = self.client.request("POST", "/api/v1/auth/login", json_body={"username": username, "password": password})
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()

    def _provision_users(self) -> dict[str, dict[str, Any]]:
        admin_tok = self._login(settings.dev_username, settings.dev_password, form=HAS_MULTIPART)["access_token"]
        users: dict[str, dict[str, Any]] = {"ADMIN": {"token": admin_tok, "user_id": str(ADMIN_USER_ID), "username": settings.dev_username}}
        for role, enable_mfa in [
            ("CONTENT_AUTHOR", False),
            ("CONTENT_APPROVER", False),
            ("CONTENT_PUBLISHER", False),
            ("OPERATOR", True),
            ("AUDITOR", False),
        ]:
            uname = f"demo_{role.lower()}"
            pwd = f"DemoPass!{role}2026"
            res = self.client.request(
                "POST",
                "/api/v1/users",
                headers={"Authorization": f"Bearer {admin_tok}", "X-Tenant-Id": str(TENANT_ID)},
                json_body={
                    "username": uname,
                    "password": pwd,
                    "display_name": f"Demo {role}",
                    "roles": [role],
                    "site_ids": [str(SITE_ID)],
                    "enable_mfa": enable_mfa,
                },
            )
            self.assertEqual(res.status_code, 201, res.text)
            info = res.json()
            info["password"] = pwd
            info["token"] = self._login(uname, pwd)["access_token"]
            users[role] = info
        return users

    def _make_dispatcher(self, *, player_status: str = "ACTIVE"):
        d = dispatcher_mod.Dispatcher()
        published: list[tuple[str, dict[str, Any]]] = []
        signing_secret = db_secret("SIGNING_SECRET")

        def fake_publish(topic: str, payload: str, **kwargs):
            body = json.loads(payload)
            published.append((topic, body))
            parts = topic.split("/")
            key = derive_device_key(signing_secret, parts[2], parts[3], parts[4])
            verified_cid, _, _ = verify_envelope(key, topic, payload, kwargs["properties"].UserProperty)
            self.assertEqual(verified_cid, body["command_id"])
            if topic.endswith("/dim"):
                reply = json.dumps({"command_id": verified_cid, "status": "EXECUTED", "observed_value": body["requested_value"]})
            elif body.get("action") == "EMERGENCY_CLEAR":
                reply = json.dumps({"command_id": verified_cid, "status": "RESTORED", "reason": "Restored normal playlist"})
            else:
                reply = json.dumps({"command_id": verified_cid, "status": player_status, "reason": f"Confirmed {body.get('action')}"})
            rtopic = topic + "/result"
            rheaders, _, _ = build_headers(key, rtopic, reply, correlation_id=verified_cid)
            d.on_message(
                None,
                None,
                SimpleNamespace(
                    topic=rtopic,
                    payload=reply.encode("utf-8"),
                    retain=False,
                    qos=1,
                    mid=1,
                    properties=SimpleNamespace(UserProperty=list(rheaders.items())),
                ),
            )
            return SimpleNamespace(wait_for_publish=lambda timeout: None, is_published=lambda: True)

        d.client = SimpleNamespace(publish=fake_publish, ack=lambda mid, qos: None)
        d.connected.set()
        return d, published

    def test_01_full_e2e_led_workflow_revoke_and_sec04_audit_integrity(self) -> None:
        """Draft -> Validate -> Review -> Reject -> Re-submit -> Approve -> Edit (PUB 01) -> Re-approve -> Schedule -> Active -> Revoke + SEC 04 Audit."""
        users = self._provision_users()
        now = datetime.now(timezone.utc)

        # 1. Create Draft Playlist (deriving mediaUri/mediaType from playlistItems[0] & stripping whitespace)
        create_res = self.client.request(
            "POST",
            "/api/v1/content",
            headers=self._headers(users["CONTENT_AUTHOR"]["token"]),
            json_body={
                "title": "  Festival Da Nang 2026  ",
                "description": "Demo playlist W8",
                "playlistItems": [
                    {
                        "title": "Intro Video",
                        "mediaUri": "https://cdn.pccom.vn/led/intro.mp4",
                        "mediaType": "video/mp4",
                        "sha256": "",  # React form blank optional string must NOT trigger 422
                        "fileSizeBytes": 5_000_000,
                        "widthPx": 1920,
                        "heightPx": 1080,
                        "durationSec": 15,
                        "orderIndex": 0,
                    },
                    {
                        "title": "Traffic Safety Banner",
                        "mediaUri": "https://cdn.pccom.vn/led/safety.png",
                        "mediaType": "image/png",
                        "fileSizeBytes": 1_200_000,
                        "widthPx": 1920,
                        "heightPx": 1080,
                        "durationSec": 15,
                        "orderIndex": 1,
                    },
                ],
                "targetIds": [str(LED_ID)],
                "startAt": (now - timedelta(seconds=10)).isoformat(),
                "endAt": (now + timedelta(hours=2)).isoformat(),
                "timeZone": "Asia/Ho_Chi_Minh",
                "contentRightsReference": "PCCOM-LIC-W8-001",
            },
        )
        self.assertEqual(create_res.status_code, 201, create_res.text)
        cid = create_res.json()["contentId"]
        self.assertEqual(create_res.json()["title"], "Festival Da Nang 2026")
        self.assertEqual(create_res.json()["authorUsername"], users["CONTENT_AUTHOR"]["username"])
        self.assertIn("x-correlation-id", create_res.headers)

        # 2. Negative checks: RBAC & unapproved publish blocked + audited
        self.assertEqual(
            self.client.request(
                "POST", f"/api/v1/content/{cid}/publish",
                headers=self._headers(users["CONTENT_AUTHOR"]["token"]),
                json_body={"scheduleMode": "immediate"},
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.request(
                "POST", f"/api/v1/content/{cid}/publish",
                headers=self._headers(users["CONTENT_PUBLISHER"]["token"]),
                json_body={"scheduleMode": "immediate"},
            ).status_code,
            409,
        )
        self.assertEqual(
            self.client.request(
                "GET", f"/api/v1/content/{cid}",
                headers=self._headers(users["CONTENT_AUTHOR"]["token"], tenant_id=OTHER_TENANT_ID),
            ).status_code,
            403,
        )

        # 3. Validate -> Submit -> Review
        val_res = self.client.request("POST", f"/api/v1/content/{cid}/validate", headers=self._headers(users["CONTENT_AUTHOR"]["token"]))
        self.assertEqual(val_res.status_code, 200)
        self.assertTrue(val_res.json()["passed"])

        sub1 = self.client.request(
            "POST", f"/api/v1/content/{cid}/submit-approval",
            headers=self._headers(users["CONTENT_AUTHOR"]["token"]),
            json_body={"note": "Ready for tier-2 review"},
        )
        self.assertEqual(sub1.status_code, 202, sub1.text)
        aid1 = sub1.json()["approvalId"]

        # Enriched GET /approvals returns contentTitle & authorUsername for FE queue table
        queue = self.client.request(
            "GET", "/api/v1/approvals",
            headers=self._headers(users["CONTENT_APPROVER"]["token"]),
            params={"status": "pending"},
        )
        self.assertEqual(queue.status_code, 200, queue.text)
        self.assertEqual(queue.json()["items"][0]["contentTitle"], "Festival Da Nang 2026")
        self.assertEqual(queue.json()["items"][0]["authorUsername"], users["CONTENT_AUTHOR"]["username"])

        # 4. DSP 03 Anti-Self-Approval even when Author also holds CONTENT_APPROVER
        self.db.tables["users_roles"].append({
            "tenant_id": TENANT_ID, "site_id": SITE_ID,
            "user_id": UUID(users["CONTENT_AUTHOR"]["user_id"]), "role_code": "CONTENT_APPROVER",
        })
        self_appr = self.client.request(
            "POST", f"/api/v1/approvals/{aid1}/decision",
            headers=self._headers(users["CONTENT_AUTHOR"]["token"]),
            json_body={"decision": "approve"},
        )
        self.assertEqual(self_appr.status_code, 403)

        # 5. Distinct Approver rejects -> Draft; Author re-submits -> Approve -> Edit (PUB 01 invalidation) -> Re-approve
        rej = self.client.request(
            "POST", f"/api/v1/approvals/{aid1}/decision",
            headers=self._headers(users["CONTENT_APPROVER"]["token"]),
            json_body={"decision": "reject", "comment": "Need dimmer night policy"},
        )
        self.assertEqual(rej.status_code, 200)
        self.assertEqual(rej.json()["contentStatus"], "draft")

        sub2 = self.client.request("POST", f"/api/v1/content/{cid}/submit-approval", headers=self._headers(users["CONTENT_AUTHOR"]["token"]))
        aid2 = sub2.json()["approvalId"]
        appr2 = self.client.request(
            "POST", f"/api/v1/approvals/{aid2}/decision",
            headers=self._headers(users["CONTENT_APPROVER"]["token"]),
            json_body={"decision": "approve", "comment": "Approved v1"},
        )
        self.assertEqual(appr2.status_code, 200)
        self.assertEqual(appr2.json()["contentStatus"], "approved")

        # PUB 01: Edit after approval invalidates approval -> draft v2
        patch_res = self.client.request(
            "PATCH", f"/api/v1/content/{cid}",
            headers=self._headers(users["CONTENT_AUTHOR"]["token"]),
            json_body={"title": None, "brightnessPolicyId": "night-safe-cap"},
        )
        self.assertEqual(patch_res.status_code, 200, patch_res.text)
        self.assertEqual(patch_res.json()["status"], "draft")
        self.assertEqual(patch_res.json()["version"], 2)

        sub3 = self.client.request("POST", f"/api/v1/content/{cid}/submit-approval", headers=self._headers(users["CONTENT_AUTHOR"]["token"]))
        aid3 = sub3.json()["approvalId"]
        appr3 = self.client.request(
            "POST", f"/api/v1/approvals/{aid3}/decision",
            headers=self._headers(users["CONTENT_APPROVER"]["token"]),
            json_body={"decision": "approve", "comment": "Approved v2"},
        )
        self.assertEqual(appr3.status_code, 200)
        self.assertEqual(appr3.json()["contentStatus"], "approved")

        # 6. Publish (Scheduled) with idempotency + MQTT Dispatcher dispatch & player ACK -> Active
        idem_key = str(uuid4())
        pub_res = self.client.request(
            "POST", f"/api/v1/content/{cid}/publish",
            headers=self._headers(users["CONTENT_PUBLISHER"]["token"], **{"Idempotency-Key": idem_key}),
            json_body={"scheduleMode": "immediate", "note": "Live demo publish"},
        )
        self.assertEqual(pub_res.status_code, 202, pub_res.text)
        self.assertEqual(pub_res.json()["contentStatus"], "scheduled")
        pub_id = pub_res.json()["publicationId"]
        # Replay returns exact same publicationId
        pub_replay = self.client.request(
            "POST", f"/api/v1/content/{cid}/publish",
            headers=self._headers(users["CONTENT_PUBLISHER"]["token"], **{"Idempotency-Key": idem_key}),
            json_body={"scheduleMode": "immediate"},
        )
        self.assertEqual(pub_replay.json()["publicationId"], pub_id)

        d, published_mqtt = self._make_dispatcher(player_status="ACTIVE")
        d.tick()  # dispatch ACTIVATE_MANIFEST -> fake player sends signed ACTIVE ACK
        d.tick()  # process inbound ACK -> publication active + content active + audit logged
        self.assertTrue(any(body.get("action") == "ACTIVATE_MANIFEST" for _, body in published_mqtt))

        detail = self.client.request("GET", f"/api/v1/content/{cid}", headers=self._headers(users["CONTENT_AUTHOR"]["token"])).json()
        self.assertEqual(detail["status"], "active")
        self.assertEqual(len(detail["approvalHistory"]), 3)

        pb_active = self.client.request("GET", f"/api/v1/led/displays/{LED_ID}/playback", headers=self._headers(users["OPERATOR"]["token"])).json()
        self.assertEqual(pb_active["mode"], "active_playlist")
        self.assertEqual(pb_active["activePlaylist"]["contentId"], cid)

        # 7. Revoke active content (DSP 04) -> MQTT REVOKE_MANIFEST + ACK -> Playback returns to fallback
        rev_res = self.client.request(
            "POST", f"/api/v1/content/{cid}/revoke",
            headers=self._headers(users["CONTENT_APPROVER"]["token"]),
            json_body={"reason": "Emergency compliance takedown"},
        )
        self.assertEqual(rev_res.status_code, 202, rev_res.text)
        self.assertEqual(rev_res.json()["contentStatus"], "revoked")
        self.assertEqual(rev_res.json()["revokedPublicationCount"], 1)

        d.tick()  # dispatch REVOKE_MANIFEST
        d.tick()  # process player revoke ACK
        self.assertTrue(any(body.get("action") == "REVOKE_MANIFEST" for _, body in published_mqtt))

        pb_fallback = self.client.request("GET", f"/api/v1/led/displays/{LED_ID}/playback", headers=self._headers(users["OPERATOR"]["token"])).json()
        self.assertEqual(pb_fallback["mode"], "fallback")
        # Cannot revoke again -> 409 + audited
        self.assertEqual(
            self.client.request(
                "POST", f"/api/v1/content/{cid}/revoke",
                headers=self._headers(users["CONTENT_APPROVER"]["token"]),
                json_body={"reason": "Duplicate revoke"},
            ).status_code,
            409,
        )

        # 8. SEC 04 Audit completeness check (requester, approver, executor, finalState, usernames & hash chain!)
        audit_res = self.client.request(
            "GET", "/api/v1/audit-events",
            headers={"Authorization": f"Bearer {users['AUDITOR']['token']}", "X-Tenant-Id": str(TENANT_ID)},
            params={"target": f"content:{cid}", "limit": 100},
        )
        self.assertEqual(audit_res.status_code, 200, audit_res.text)
        events = audit_res.json()
        by_action = {e["action"]: e for e in events}
        expected_actions = {
            "CONTENT_CREATED",
            "CONTENT_PUBLISH",  # denied RBAC from author
            "CONTENT_PUBLISH_BLOCKED",  # blocked unapproved draft
            "CONTENT_READ",  # denied cross-tenant
            "CONTENT_VALIDATED",
            "APPROVAL_SUBMITTED",
            "SELF_APPROVAL_PROHIBITED",
            "APPROVAL_REJECTED",
            "APPROVAL_APPROVED",
            "APPROVAL_INVALIDATED",
            "CONTENT_PUBLISHED",
            "CONTENT_DELIVERY_UPDATED",
            "CONTENT_REVOKED",
            "CONTENT_REVOKE_DELIVERY_UPDATED",
            "CONTENT_REVOKE_BLOCKED",
        }
        # Note: cross-tenant CONTENT_READ was audited under OTHER_TENANT_ID, so check tenant-scoped ones
        expected_actions.remove("CONTENT_READ")
        self.assertTrue(expected_actions <= set(by_action.keys()), f"Missing audit actions: {expected_actions - set(by_action.keys())}")

        # Verify exact requester / approver / executor / finalState on key milestones
        pub_ev = by_action["CONTENT_PUBLISHED"]
        self.assertEqual(pub_ev["requestedBy"], users["CONTENT_AUTHOR"]["user_id"])
        self.assertEqual(pub_ev["requestedByUsername"], users["CONTENT_AUTHOR"]["username"])
        self.assertEqual(pub_ev["approvedBy"], users["CONTENT_APPROVER"]["user_id"])
        self.assertEqual(pub_ev["approvedByUsername"], users["CONTENT_APPROVER"]["username"])
        self.assertEqual(pub_ev["executedBy"], users["CONTENT_PUBLISHER"]["user_id"])
        self.assertEqual(pub_ev["executedByUsername"], users["CONTENT_PUBLISHER"]["username"])
        self.assertEqual(pub_ev["finalState"], "scheduled")

        deliv_ev = by_action["CONTENT_DELIVERY_UPDATED"]
        self.assertEqual(deliv_ev["requestedBy"], users["CONTENT_AUTHOR"]["user_id"])
        self.assertEqual(deliv_ev["approvedBy"], users["CONTENT_APPROVER"]["user_id"])
        self.assertEqual(deliv_ev["executedBy"], users["CONTENT_PUBLISHER"]["user_id"])
        self.assertEqual(deliv_ev["finalState"], "active")

        rej_ev = by_action["APPROVAL_REJECTED"]
        self.assertIsNone(rej_ev["approvedBy"])  # Rejected content was NOT approved
        self.assertEqual(rej_ev["executedBy"], users["CONTENT_APPROVER"]["user_id"])
        self.assertEqual(rej_ev["finalState"], "draft")

        rev_ev = by_action["CONTENT_REVOKED"]
        self.assertEqual(rev_ev["requestedBy"], users["CONTENT_AUTHOR"]["user_id"])
        self.assertEqual(rev_ev["approvedBy"], users["CONTENT_APPROVER"]["user_id"])
        self.assertEqual(rev_ev["executedBy"], users["CONTENT_APPROVER"]["user_id"])
        self.assertEqual(rev_ev["finalState"], "revoked")

        verify = self.client.request(
            "GET", "/api/v1/audit-events/verify",
            headers={"Authorization": f"Bearer {users['AUDITOR']['token']}", "X-Tenant-Id": str(TENANT_ID)},
        )
        self.assertEqual(verify.status_code, 200)
        self.assertTrue(verify.json()["valid"])
        self.assertGreaterEqual(verify.json()["checked_events"], 15)

    def test_02_full_e2e_emergency_2fa_totp_dual_control_ttl_restore_and_cancel(self) -> None:
        """Challenge + TOTP (with spaces/empty sibling inputs) -> Override -> TTL Restore; Dual-Control + Cancel + Audit."""
        users = self._provision_users()
        now = datetime.now(timezone.utc)

        # Schedule a normal approved playlist on LED_ID
        c = self.client.request(
            "POST", "/api/v1/content",
            headers=self._headers(users["CONTENT_AUTHOR"]["token"]),
            json_body={
                "title": "Normal City Schedule",
                "mediaUri": "https://cdn.pccom.vn/normal.mp4",
                "mediaType": "video/mp4",
                "targetIds": [str(LED_ID)],
                "startAt": (now - timedelta(seconds=5)).isoformat(),
                "endAt": (now + timedelta(hours=3)).isoformat(),
                "timeZone": "Asia/Ho_Chi_Minh",
                "contentRightsReference": "PCCOM-NORMAL-W8",
            },
        ).json()
        aid = self.client.request("POST", f"/api/v1/content/{c['contentId']}/submit-approval", headers=self._headers(users["CONTENT_AUTHOR"]["token"])).json()["approvalId"]
        self.client.request("POST", f"/api/v1/approvals/{aid}/decision", headers=self._headers(users["CONTENT_APPROVER"]["token"]), json_body={"decision": "approve"})
        self.client.request("POST", f"/api/v1/content/{c['contentId']}/publish", headers=self._headers(users["CONTENT_PUBLISHER"]["token"]), json_body={"scheduleMode": "immediate"})

        # Step 1: Create Challenge
        chal_res = self.client.request(
            "POST", "/api/v1/emergency/broadcast/challenge",
            headers=self._headers(users["OPERATOR"]["token"]),
            json_body={
                "title": "CANH BAO BAO SO 9",
                "message": "Di chuyen den noi tru an an toan ngay lap tuc.",
                "severity": "CRITICAL",
                "authorityName": "Ban Chi huy Phong chong Thien tai",
                "reason": "Bao cap 12 do bo truc tiep",
                "targetIds": [str(LED_ID)],
                "ttlSeconds": 10,
            },
        )
        self.assertEqual(chal_res.status_code, 201, chal_res.text)
        chal_id = chal_res.json()["challengeId"]

        # Negative 2FA checks: confirmOverride=false (422), missing 2FA (403), bad TOTP (403)
        self.assertEqual(
            self.client.request(
                "POST", f"/api/v1/emergency/broadcast/{chal_id}/confirm",
                headers=self._headers(users["OPERATOR"]["token"]),
                json_body={"confirmOverride": False},
            ).status_code,
            422,
        )
        self.assertEqual(
            self.client.request(
                "POST", f"/api/v1/emergency/broadcast/{chal_id}/confirm",
                headers=self._headers(users["OPERATOR"]["token"]),
                json_body={"confirmOverride": True, "mfaCode": "", "secondaryUsername": "", "secondaryPassword": ""},
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.request(
                "POST", f"/api/v1/emergency/broadcast/{chal_id}/confirm",
                headers=self._headers(users["OPERATOR"]["token"]),
                json_body={"confirmOverride": True, "mfaCode": "000000"},
            ).status_code,
            403,
        )

        # Positive TOTP with space formatting + blank dual-control fields (classic React form state!) + Idempotency-Key
        live_code = totp_code(users["OPERATOR"]["mfa_secret"])
        spaced_code = f"{live_code[:3]} {live_code[3:]}"
        emg_idem = str(uuid4())
        confirm_res = self.client.request(
            "POST", f"/api/v1/emergency/broadcast/{chal_id}/confirm",
            headers=self._headers(users["OPERATOR"]["token"], **{"Idempotency-Key": emg_idem}),
            json_body={
                "confirmOverride": True,
                "mfaCode": spaced_code,
                "secondaryUsername": "",
                "secondaryPassword": "",
                "idempotencyKey": "",
            },
        )
        self.assertEqual(confirm_res.status_code, 202, confirm_res.text)
        bid = confirm_res.json()["broadcastId"]
        self.assertEqual(confirm_res.json()["authMethod"], "challenge_totp")

        # Network retry with SAME Idempotency-Key returns same broadcast cleanly (202)
        retry_res = self.client.request(
            "POST", f"/api/v1/emergency/broadcast/{chal_id}/confirm",
            headers=self._headers(users["OPERATOR"]["token"], **{"Idempotency-Key": emg_idem}),
            json_body={"confirmOverride": True, "mfaCode": live_code},
        )
        self.assertEqual(retry_res.status_code, 202)
        self.assertEqual(retry_res.json()["broadcastId"], bid)

        # Replay WITHOUT matching Idempotency-Key MUST be blocked (409) and audited!
        replay_res = self.client.request(
            "POST", f"/api/v1/emergency/broadcast/{chal_id}/confirm",
            headers=self._headers(users["OPERATOR"]["token"]),
            json_body={"confirmOverride": True, "mfaCode": live_code},
        )
        self.assertEqual(replay_res.status_code, 409)

        # Dispatch EMERGENCY_OVERRIDE -> player ACK -> verify CTL 03 precedence
        d, sent = self._make_dispatcher(player_status="ACTIVE")
        d.tick()
        d.tick()
        self.assertTrue(any(body.get("action") == "EMERGENCY_OVERRIDE" for _, body in sent))
        pb1 = self.client.request("GET", f"/api/v1/led/displays/{LED_ID}/playback", headers=self._headers(users["OPERATOR"]["token"])).json()
        self.assertEqual(pb1["mode"], "emergency_override")
        self.assertEqual(pb1["preemptedPlaylist"]["contentId"], c["contentId"])

        # Force TTL expiry -> Dispatcher restores normal playlist via EMERGENCY_CLEAR + audits
        for b in self.db.tables["emergency_broadcasts"]:
            if str(b["broadcast_id"]) == bid:
                b["expires_at"] = datetime.now(timezone.utc) - timedelta(seconds=1)
        d.tick()  # expire & enqueue EMERGENCY_CLEAR + dispatch
        d.tick()  # process RESTORED ACK
        self.assertTrue(any(body.get("action") == "EMERGENCY_CLEAR" and body.get("restore_mode") == "playlist" for _, body in sent))
        pb2 = self.client.request("GET", f"/api/v1/led/displays/{LED_ID}/playback", headers=self._headers(users["OPERATOR"]["token"])).json()
        self.assertEqual(pb2["mode"], "active_playlist")
        self.assertEqual(pb2["activePlaylist"]["contentId"], c["contentId"])

        # Inline Dual-Control with bootstrap staging-operator + Direct Emergency + Cancel
        direct_idem = str(uuid4())
        direct_res = self.client.request(
            "POST", "/api/v1/emergency/broadcast",
            headers=self._headers(users["OPERATOR"]["token"], **{"Idempotency-Key": direct_idem}),
            json_body={
                "title": "DUAL CONTROL BOOTSTRAP TEST",
                "message": "Confirmed by bootstrap staging-operator.",
                "severity": "HIGH",
                "authorityName": "NOC Supervisor",
                "reason": "Demo inline dual-control with staging-operator",
                "targetIds": [str(LED_ID)],
                "ttlSeconds": 60,
                "confirmOverride": True,
                "mfaCode": "",
                "secondaryUsername": settings.dev_username,
                "secondaryPassword": settings.dev_password,
            },
        )
        self.assertEqual(direct_res.status_code, 202, direct_res.text)
        bid2 = direct_res.json()["broadcastId"]
        self.assertEqual(direct_res.json()["authMethod"], "dual_control")
        self.assertEqual(direct_res.json()["requestedBy"], users["OPERATOR"]["user_id"])
        self.assertEqual(direct_res.json()["verifiedBy"], str(ADMIN_USER_ID))

        # Idempotency conflict with different payload -> 409
        self.assertEqual(
            self.client.request(
                "POST", "/api/v1/emergency/broadcast",
                headers=self._headers(users["OPERATOR"]["token"], **{"Idempotency-Key": direct_idem}),
                json_body={
                    "title": "DIFFERENT PAYLOAD",
                    "message": "Mismatch.",
                    "severity": "HIGH",
                    "authorityName": "NOC",
                    "reason": "Conflict check",
                    "targetIds": [str(LED_ID)],
                    "ttlSeconds": 60,
                    "confirmOverride": True,
                    "mfaCode": live_code,
                },
            ).status_code,
            409,
        )

        # Cancel with bad MFA -> 403 + denied audit; Cancel with empty mfaCode "" -> 200 cancelled
        self.assertEqual(
            self.client.request(
                "POST", f"/api/v1/emergency/broadcasts/{bid2}/cancel",
                headers=self._headers(users["OPERATOR"]["token"]),
                json_body={"reason": "Wrong MFA test", "mfaCode": "000000"},
            ).status_code,
            403,
        )
        cancel_res = self.client.request(
            "POST", f"/api/v1/emergency/broadcasts/{bid2}/cancel",
            headers=self._headers(users["OPERATOR"]["token"]),
            json_body={"reason": "Emergency cleared by NOC", "mfaCode": ""},
        )
        self.assertEqual(cancel_res.status_code, 200, cancel_res.text)
        self.assertEqual(cancel_res.json()["status"], "cancelled")

        # Audit completeness for Emergency category
        emg_audits = self.client.request(
            "GET", "/api/v1/audit-events",
            headers={"Authorization": f"Bearer {users['AUDITOR']['token']}", "X-Tenant-Id": str(TENANT_ID)},
            params={"category": "emergency", "limit": 100},
        ).json()
        emg_actions = {e["action"] for e in emg_audits}
        for req_act in (
            "EMERGENCY_CHALLENGE_CREATED",
            "EMERGENCY_2FA_DENIED",
            "EMERGENCY_2FA_REQUIRED",
            "EMERGENCY_BROADCAST_ACTIVATED",
            "EMERGENCY_CHALLENGE_REPLAY",
            "EMERGENCY_DELIVERY_UPDATED",
            "EMERGENCY_BROADCAST_EXPIRED",
            "EMERGENCY_RESTORE_DELIVERY_UPDATED",
            "EMERGENCY_CANCEL_2FA_DENIED",
            "EMERGENCY_BROADCAST_CANCELLED",
        ):
            self.assertIn(req_act, emg_actions, f"Missing emergency audit action: {req_act}")

        # Verify Dual-Control audit recorded requester=OPERATOR, approver=ADMIN, executor=ADMIN!
        dual_act_ev = next(e for e in emg_audits if e["action"] == "EMERGENCY_BROADCAST_ACTIVATED" and e["target"] == f"emergency:{bid2}")
        self.assertEqual(dual_act_ev["requestedBy"], users["OPERATOR"]["user_id"])
        self.assertEqual(dual_act_ev["approvedBy"], str(ADMIN_USER_ID))
        self.assertEqual(dual_act_ev["approvedByUsername"], settings.dev_username)
        self.assertEqual(dual_act_ev["executedBy"], str(ADMIN_USER_ID))
        self.assertEqual(dual_act_ev["finalState"], "active")

    def test_03_zero_5xx_hardening_fe_contracts_cors_dimming_audit_and_tamper_detection(self) -> None:
        """Zero-5xx edge cases, CORS preflight, /auth/me scopes, operations-series, Dimming E2E audit, and hash-chain tamper detection."""
        users = self._provision_users()
        now = datetime.now(timezone.utc)

        # 1. CORS preflight OPTIONS with all FE headers
        cors = self.client.request(
            "OPTIONS", "/api/v1/content",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "Authorization,Content-Type,X-Tenant-Id,X-Site-Id,X-MFA-Code,Idempotency-Key",
            },
        )
        self.assertEqual(cors.status_code, 200, cors.text)
        self.assertEqual(cors.headers.get("access-control-allow-origin"), "http://localhost:5173")

        # 2. /auth/me returns tenant_id, site_ids, scopes, permissions, mfa_enabled
        me = self.client.request("GET", "/api/v1/auth/me", headers={"Authorization": f"Bearer {users['OPERATOR']['token']}"}).json()
        self.assertEqual(me["tenant_id"], str(TENANT_ID))
        self.assertEqual(me["site_ids"], [str(SITE_ID)])
        self.assertEqual(me["scopes"][0]["roles"], ["OPERATOR"])
        self.assertTrue(me["mfa_enabled"])

        # 3. MFA enroll & verify audit logging
        enr = self.client.request("POST", "/api/v1/auth/mfa/enroll", headers={"Authorization": f"Bearer {users['CONTENT_PUBLISHER']['token']}"})
        self.assertEqual(enr.status_code, 200)
        new_sec = enr.json()["mfa_secret"]
        self.assertEqual(
            self.client.request(
                "POST", "/api/v1/auth/mfa/verify",
                headers={"Authorization": f"Bearer {users['CONTENT_PUBLISHER']['token']}"},
                json_body={"mfa_code": "000000"},
            ).status_code,
            401,
        )
        ver = self.client.request(
            "POST", "/api/v1/auth/mfa/verify",
            headers={"Authorization": f"Bearer {users['CONTENT_PUBLISHER']['token']}"},
            json_body={"mfa_code": f"{totp_code(new_sec)[:3]} {totp_code(new_sec)[3:]}"},
        )
        self.assertEqual(ver.status_code, 200)
        self.assertTrue(ver.json()["mfa_enabled"])

        # 4. Whitespace-only payloads MUST return 422 (NEVER 500 CheckViolation!)
        for method, path, body, role in [
            ("POST", "/api/v1/content", {
                "title": "   ", "mediaUri": "https://cdn.pccom.vn/a.mp4", "mediaType": "video/mp4",
                "targetIds": [str(LED_ID)], "startAt": now.isoformat(),
                "endAt": (now + timedelta(hours=1)).isoformat(), "timeZone": "Asia/Ho_Chi_Minh",
            }, "CONTENT_AUTHOR"),
            ("POST", "/api/v1/emergency/broadcast/challenge", {
                "title": "   ", "message": "Valid", "authorityName": "NOC", "reason": "     ",
                "targetIds": [str(LED_ID)], "ttlSeconds": 30,
            }, "OPERATOR"),
            ("POST", "/api/v1/users", {
                "username": "wsuser", "password": "StrongPassword!2026", "display_name": "   ",
                "roles": ["AUDITOR"], "site_ids": [str(SITE_ID)],
            }, "ADMIN"),
        ]:
            res = self.client.request(method, path, headers=self._headers(users[role]["token"]), json_body=body)
            self.assertEqual(res.status_code, 422, f"{method} {path} returned {res.status_code}: {res.text}")

        # 5. Assets endpoint resilient to null telemetry metrics / heartbeat_s + supports status=fault alias
        self.db.tables["assets"][1]["heartbeat_s"] = None
        self.db.tables["telemetry_led"].append({
            "tenant_id": TENANT_ID, "site_id": SITE_ID, "asset_id": LED_ID,
            "source_time": now - timedelta(seconds=2), "received_time": now - timedelta(seconds=1),
            "power_w": 300.0, "metric_quality": {"power_w": "measured"},
            "details": {"metrics": None},
        })
        led_assets = self.client.request(
            "GET", "/api/v1/assets",
            headers=self._headers(users["OPERATOR"]["token"]),
            params={"kind": "led"},
        )
        self.assertEqual(led_assets.status_code, 200, led_assets.text)
        self.assertEqual(led_assets.json()["items"][0]["asset_code"], "W5_LED_001")
        self.assertIn("fault_code", led_assets.json()["items"][0])
        fault_filter = self.client.request(
            "GET", "/api/v1/assets",
            headers=self._headers(users["OPERATOR"]["token"]),
            params={"status": "fault"},
        )
        self.assertEqual(fault_filter.status_code, 200)

        # 6. Analytics operations-series endpoint used by Frontend Energy charts
        series_res = self.client.request(
            "GET", "/api/v1/analytics/telemetry/operations-series",
            headers=self._headers(users["OPERATOR"]["token"]),
            params={
                "tenant_id": str(TENANT_ID),
                "site_id": str(SITE_ID),
                "start_time": (now - timedelta(hours=1)).isoformat(),
                "end_time": (now + timedelta(minutes=5)).isoformat(),
                "bucket_s": 300,
            },
        )
        self.assertEqual(series_res.status_code, 200, series_res.text)
        self.assertGreaterEqual(len(series_res.json()["items"]), 1)
        sample = series_res.json()["items"][0]
        self.assertAlmostEqual(sample["power_kw"], 0.12, places=4)
        self.assertAlmostEqual(sample["energy_kwh"], 0.01, places=4)

        # 7. OpenAPI Lighting Dimming E2E -> MQTT ACK -> Telemetry Verified -> full SEC 04 audit trail
        dim_res = self.client.request(
            "POST", "/api/v1/controls/lighting/dim",
            headers=self._headers(users["OPERATOR"]["token"], **{"Idempotency-Key": str(uuid4())}),
            json_body={"asset_id": str(LIGHT_ID), "brightness_pct": 85, "priority": "operator", "expires_in_seconds": 60},
        )
        self.assertEqual(dim_res.status_code, 202, dim_res.text)
        cmd_id = dim_res.json()["command_id"]

        d, _ = self._make_dispatcher()
        d.tick()  # publish DIM -> fake light sends EXECUTED ACK
        d.tick()  # apply EXECUTED ACK + audit LIGHTING_DIM_EXECUTED
        # Ingest matching synced measured telemetry -> Dispatcher verifies physical readback + audits LIGHTING_DIM_VERIFIED
        self.db.tables["telemetry_lighting"].append({
            "tenant_id": TENANT_ID, "site_id": SITE_ID, "asset_id": LIGHT_ID,
            "source_time": datetime.now(timezone.utc) + timedelta(milliseconds=50),
            "received_time": datetime.now(timezone.utc) + timedelta(milliseconds=60),
            "power_w": 150.0, "energy_interval_wh": 12.0,
            "clock_quality": "synced", "metric_quality": {"power_w": "measured"},
            "details": {"metrics": {"dimming_pct": {"value": 85, "quality": "measured"}}},
        })
        d.tick()

        cmd_state = self.client.request(
            "GET", f"/api/v1/controls/lighting/commands/{cmd_id}",
            headers=self._headers(users["OPERATOR"]["token"]),
        ).json()
        self.assertEqual(cmd_state["status"], "verified")

        ctrl_audits = self.client.request(
            "GET", "/api/v1/audit-events",
            headers={"Authorization": f"Bearer {users['AUDITOR']['token']}", "X-Tenant-Id": str(TENANT_ID)},
            params={"correlationId": cmd_id},
        ).json()
        ctrl_actions = {e["action"]: e for e in ctrl_audits}
        self.assertEqual(set(ctrl_actions.keys()), {"LIGHTING_DIM_REQUESTED", "LIGHTING_DIM_EXECUTED", "LIGHTING_DIM_VERIFIED"})
        self.assertEqual(ctrl_actions["LIGHTING_DIM_VERIFIED"]["finalState"], "verified")
        self.assertEqual(ctrl_actions["LIGHTING_DIM_VERIFIED"]["requestedBy"], users["OPERATOR"]["user_id"])
        self.assertEqual(ctrl_actions["LIGHTING_DIM_VERIFIED"]["executedBy"], users["OPERATOR"]["user_id"])

        # 8. SEC 04 Hash-chain verification & tamper detection
        ok_verify = self.client.request(
            "GET", "/api/v1/audit-events/verify",
            headers={"Authorization": f"Bearer {users['AUDITOR']['token']}", "X-Tenant-Id": str(TENANT_ID)},
        ).json()
        self.assertTrue(ok_verify["valid"])

        # Simulate out-of-band DB tampering -> hash chain MUST catch exact tampered event!
        tampered = self.db.tables["audit_events"][0]
        tampered["reason"] = "FORGED_BY_ATTACKER"
        bad_verify = self.client.request(
            "GET", "/api/v1/audit-events/verify",
            headers={"Authorization": f"Bearer {users['AUDITOR']['token']}", "X-Tenant-Id": str(TENANT_ID)},
        ).json()
        self.assertFalse(bad_verify["valid"])
        self.assertEqual(bad_verify["tampered_event_id"], str(tampered["event_id"]))
        self.assertEqual(bad_verify["reason"], "Event payload hash mismatch")

    def test_04_expiry_dual_control_path1_refresh_roles_filters_and_error_handlers(self) -> None:
        """Content expiry E2E, Challenge Dual-Control Path 1, auth refresh/logout, audit filters, and global DB error mapping."""
        users = self._provision_users()
        now = datetime.now(timezone.utc)

        # 1. Challenge Dual-Control Path 1 (OPERATOR requests, distinct CONTENT_APPROVER confirms directly)
        #    Also verify case-insensitive severity, serverTime, and singular /emergency/broadcast aliases used by FE W7.
        chal = self.client.request(
            "POST", "/api/v1/emergency/broadcast/challenge",
            headers=self._headers(users["OPERATOR"]["token"]),
            json_body={
                "title": "DUAL CONTROL PATH 1 DRILL",
                "message": "Confirmed directly by distinct approver session.",
                "severity": "warning",
                "authorityName": "NOC Duty Lead",
                "reason": "Demo dual-control two-session test",
                "targetIds": [str(LED_ID)],
                "ttlSeconds": 30,
            },
        ).json()
        dual1 = self.client.request(
            "POST", f"/api/v1/emergency/broadcast/{chal['challengeId']}/confirm",
            headers=self._headers(users["CONTENT_APPROVER"]["token"]),
            json_body={"confirmOverride": True},
        )
        self.assertEqual(dual1.status_code, 202, dual1.text)
        dual1_data = dual1.json()
        self.assertEqual(dual1_data["severity"], "WARNING")
        self.assertEqual(dual1_data["authMethod"], "challenge_dual_control")
        self.assertEqual(dual1_data["requestedBy"], users["OPERATOR"]["user_id"])
        self.assertEqual(dual1_data["verifiedBy"], users["CONTENT_APPROVER"]["user_id"])
        self.assertIn("serverTime", dual1_data)
        bid = dual1_data["broadcastId"]
        # Singular route aliases (FE W7 compatibility)
        alias_list = self.client.request(
            "GET", "/api/v1/emergency/broadcast",
            headers=self._headers(users["OPERATOR"]["token"]),
        )
        self.assertEqual(alias_list.status_code, 200, alias_list.text)
        self.assertTrue(any(item["broadcastId"] == bid for item in alias_list.json()["items"]))
        alias_get = self.client.request(
            "GET", f"/api/v1/emergency/broadcast/{bid}",
            headers=self._headers(users["OPERATOR"]["token"]),
        )
        self.assertEqual(alias_get.status_code, 200, alias_get.text)
        self.assertEqual(alias_get.json()["broadcastId"], bid)
        alias_cancel = self.client.request(
            "POST", f"/api/v1/emergency/broadcast/{bid}/cancel",
            headers=self._headers(users["OPERATOR"]["token"]),
            json_body={"reason": "Cancel via singular FE alias verified"},
        )
        self.assertEqual(alias_cancel.status_code, 200, alias_cancel.text)
        self.assertEqual(alias_cancel.json()["status"], "cancelled")

        # 2. Content automatic expiry + video/hevc + pendingApprovalId -> MQTT EXPIRE_MANIFEST + ACK + blocked reactivation + SEC 04 audits
        short_c = self.client.request(
            "POST", "/api/v1/content",
            headers=self._headers(users["CONTENT_AUTHOR"]["token"]),
            json_body={
                "title": "Short Demo HEVC Banner",
                "mediaUri": "https://cdn.pccom.vn/led/short.hevc",
                "mediaType": "video/hevc",
                "targetIds": [str(LED_ID)],
                "startAt": (now - timedelta(seconds=5)).isoformat(),
                "endAt": (now + timedelta(minutes=5)).isoformat(),
                "timeZone": "Asia/Ho_Chi_Minh",
                "contentRightsReference": "PCCOM-SHORT-W8",
            },
        ).json()
        scid = short_c["contentId"]
        self.assertIsNone(short_c["pendingApprovalId"])
        said = self.client.request("POST", f"/api/v1/content/{scid}/submit-approval", headers=self._headers(users["CONTENT_AUTHOR"]["token"])).json()["approvalId"]
        review_item = self.client.request("GET", f"/api/v1/content/{scid}", headers=self._headers(users["CONTENT_APPROVER"]["token"])).json()
        self.assertEqual(review_item["pendingApprovalId"], said)
        self.client.request("POST", f"/api/v1/approvals/{said}/decision", headers=self._headers(users["CONTENT_APPROVER"]["token"]), json_body={"decision": "approve"})
        approved_item = self.client.request("GET", f"/api/v1/content/{scid}", headers=self._headers(users["CONTENT_PUBLISHER"]["token"])).json()
        self.assertIsNone(approved_item["pendingApprovalId"])
        self.assertEqual(approved_item["activeApprovalId"], said)
        self.assertEqual(
            self.client.request(
                "POST", f"/api/v1/content/{scid}/publish",
                headers=self._headers(users["CONTENT_PUBLISHER"]["token"]),
            ).status_code,  # Omitted body must default to scheduled cleanly (zero 422/500!)
            202,
        )
        # Expire content and run Dispatcher
        for c_row in self.db.tables["led_contents"]:
            if str(c_row["content_id"]) == scid:
                c_row["end_at"] = datetime.now(timezone.utc) - timedelta(seconds=1)
        d, sent = self._make_dispatcher()
        d.tick()
        d.tick()
        self.assertTrue(any(body.get("action") == "EXPIRE_MANIFEST" for _, body in sent))
        after_exp = self.client.request("GET", f"/api/v1/content/{scid}", headers=self._headers(users["CONTENT_AUTHOR"]["token"])).json()
        self.assertEqual(after_exp["status"], "expired")
        self.assertEqual(
            self.client.request(
                "POST", f"/api/v1/content/{scid}/publish",
                headers=self._headers(users["CONTENT_PUBLISHER"]["token"]),
                json_body={"scheduleMode": "immediate"},
            ).status_code,
            409,
        )
        exp_audits = self.client.request(
            "GET", "/api/v1/audit-events",
            headers={"Authorization": f"Bearer {users['AUDITOR']['token']}", "X-Tenant-Id": str(TENANT_ID)},
            params={"target": f"content:{scid}"},
        ).json()
        exp_map = {e["action"]: e for e in exp_audits}
        self.assertIn("CONTENT_EXPIRED", exp_map)
        self.assertEqual(exp_map["CONTENT_EXPIRED"]["requestedBy"], users["CONTENT_AUTHOR"]["user_id"])
        self.assertEqual(exp_map["CONTENT_EXPIRED"]["approvedBy"], users["CONTENT_APPROVER"]["user_id"])
        self.assertEqual(exp_map["CONTENT_EXPIRED"]["executedBy"], users["CONTENT_PUBLISHER"]["user_id"])
        self.assertEqual(exp_map["CONTENT_EXPIRED"]["finalState"], "expired")
        self.assertIn("CONTENT_EXPIRE_DELIVERY_UPDATED", exp_map)
        self.assertIn("CONTENT_PUBLISH_BLOCKED", exp_map)

        # 3. Auth refresh rotation, role update reload, and logout revocation
        tokens = self._login(users["CONTENT_AUTHOR"]["username"], users["CONTENT_AUTHOR"]["password"])
        role_upd = self.client.request(
            "PUT", f"/api/v1/users/{users['CONTENT_AUTHOR']['user_id']}/roles",
            headers={"Authorization": f"Bearer {users['ADMIN']['token']}", "X-Tenant-Id": str(TENANT_ID)},
            json_body={"roles": ["CONTENT_AUTHOR", "AUDITOR"], "site_ids": [str(SITE_ID)]},
        )
        self.assertEqual(role_upd.status_code, 200)
        refreshed = self.client.request(
            "POST", "/api/v1/auth/refresh",
            json_body={"refresh_token": tokens["refresh_token"]},
        )
        self.assertEqual(refreshed.status_code, 200)
        new_me = self.client.request("GET", "/api/v1/auth/me", headers={"Authorization": f"Bearer {refreshed.json()['access_token']}"}).json()
        self.assertIn("AUDITOR", new_me["roles"])
        # Old refresh token reuse MUST be 401
        self.assertEqual(
            self.client.request("POST", "/api/v1/auth/refresh", json_body={"refresh_token": tokens["refresh_token"]}).status_code,
            401,
        )
        # Logout revokes session
        self.assertEqual(
            self.client.request("POST", "/api/v1/auth/logout", json_body={"refresh_token": refreshed.json()["refresh_token"]}).status_code,
            204,
        )
        self.assertEqual(
            self.client.request("GET", "/api/v1/auth/me", headers={"Authorization": f"Bearer {refreshed.json()['access_token']}"}).status_code,
            401,
        )

        # 4. Audit query filters ("all" / "" normalization + policyOutcome=denied + unauthorized user 403)
        self.assertEqual(
            self.client.request(
                "GET", "/api/v1/audit-events",
                headers={"Authorization": f"Bearer {users['OPERATOR']['token']}", "X-Tenant-Id": str(TENANT_ID)},
            ).status_code,
            403,
        )
        denied_list = self.client.request(
            "GET", "/api/v1/audit-events",
            headers={"Authorization": f"Bearer {users['AUDITOR']['token']}", "X-Tenant-Id": str(TENANT_ID)},
            params={"category": "all", "action": "", "policyOutcome": "denied"},
        )
        self.assertEqual(denied_list.status_code, 200)
        self.assertGreaterEqual(len(denied_list.json()), 2)
        self.assertTrue(all(ev["policyOutcome"] == "denied" for ev in denied_list.json()))

        # 5. Global exception handler maps DB exceptions cleanly (never raw 500)
        class FakeOperationalError(Exception):
            sqlstate = "08006"

        class FakeUniqueViolation(Exception):
            sqlstate = "23505"

        err_app = FastAPI()
        install_runtime_middleware(err_app)

        @err_app.get("/boom-db")
        def _boom_db():
            raise FakeOperationalError("db down")

        @err_app.get("/boom-dup")
        def _boom_dup():
            raise FakeUniqueViolation("duplicate")

        @err_app.get("/boom-chk")
        def _boom_chk():
            raise _CheckViolation("constraint")

        err_client = AsgiClient(err_app)
        r503 = err_client.request("GET", "/boom-db", headers={"Origin": "http://localhost:5173"})
        self.assertEqual(r503.status_code, 503)
        self.assertEqual(r503.json()["code"], "SERVICE_UNAVAILABLE")
        self.assertIn("correlation_id", r503.json())
        self.assertEqual(r503.headers.get("access-control-allow-origin"), "http://localhost:5173")
        r409 = err_client.request("GET", "/boom-dup")
        self.assertEqual(r409.status_code, 409)
        self.assertEqual(r409.json()["code"], "CONFLICT")
        r422 = err_client.request("GET", "/boom-chk")
        self.assertEqual(r422.status_code, 422)
        self.assertEqual(r422.json()["code"], "VALIDATION_ERROR")

        # 6. Staging Nginx config never returns 503 on demo login switching
        nginx_cfg = (REPO_ROOT / "deploy" / "staging" / "nginx.conf").read_text(encoding="utf-8")
        self.assertIn("limit_req_status 429;", nginx_cfg)
        self.assertNotIn("rate=5r/m", nginx_cfg)

        # 7. Final hash-chain verification across all accumulated events
        final_verify = self.client.request(
            "GET", "/api/v1/audit-events/verify",
            headers={"Authorization": f"Bearer {users['AUDITOR']['token']}", "X-Tenant-Id": str(TENANT_ID)},
        ).json()
        self.assertTrue(final_verify["valid"])
        self.assertGreaterEqual(final_verify["checked_events"], 15)


if __name__ == "__main__":
    unittest.main()
