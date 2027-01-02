"""Week 09 Backend Operations, Edge-Case Hardening & Zero-5xx Audit Regression Suite.

Covers:
1. QA SCRUM-53 overlapping multi-target Emergency Override edge cases (E2 expires/cancels before E1).
2. Emergency Direct Idempotency targetIds conflicts, expired cancel races, partial Dual-Control,
   and DSP 08 display latencySeconds calculation.
3. LED Workflow DSP 02-04 edge cases: playlist PATCH root sync, case-insensitive MIME/URI & None JSONB
   guards, publish Idempotency schedule conflicts, and pagination overflow bounds.
4. Zero-5xx hardening: operations-series mixed naive/aware timestamps, /api/v1/assets is_demo parity
   for W9-FE Observation, deactivated-user refresh revocation, DB deadlock/lock mapping, and /metrics
   HTTP 5xx counters.
5. MQTT Dispatcher poison-pill immunity and failed emergency_clear state handling.
6. Observation tool (`tools/staging/observe_api_health.py`), Prometheus alerts, Grafana JSON,
   OpenAPI 3.0.3 parity, and AT 12 Handover documentation presence.
"""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import UUID, uuid4

from fastapi import FastAPI

TESTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TESTS_DIR.parent
SRC_ROOT = REPO_ROOT / "src"
BACKEND_ROOT = SRC_ROOT / "backend"
for _p in (str(REPO_ROOT), str(BACKEND_ROOT), str(SRC_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)
if str(TESTS_DIR) not in sys.path:
    sys.path.append(str(TESTS_DIR))

# Reuse the already-loaded Week 08 harness module regardless of whether unittest
# discovered it as top-level `test_w8_e2e_integration_and_audit` or package-qualified
# `tests.test_w8_e2e_integration_and_audit`. Re-executing it under a second module name
# after `test_api.py` loads `ai-inference/app` would create a fresh `app.core.security`
# module while cached `staging_api.*` routers remain bound to the original `current_user`.
_w8 = (
    sys.modules.get("test_w8_e2e_integration_and_audit")
    or sys.modules.get("tests.test_w8_e2e_integration_and_audit")
)
if _w8 is None:
    import test_w8_e2e_integration_and_audit as _w8
sys.modules.setdefault("test_w8_e2e_integration_and_audit", _w8)

ADMIN_USER_ID = _w8.ADMIN_USER_ID
LED_ID = _w8.LED_ID
SITE_ID = _w8.SITE_ID
TENANT_ID = _w8.TENANT_ID
AsgiClient = _w8.AsgiClient
InMemoryStagingDB = _w8.InMemoryStagingDB
admin_audit = _w8.admin_audit
audit = _w8.audit
auth_router = _w8.auth_router
controls_api = _w8.controls_api
db_secret = _w8.db_secret
dispatcher_mod = _w8.dispatcher_mod
emergency = _w8.emergency
led_workflow = _w8.led_workflow
sec_mod = _w8.sec_mod
settings = _w8.settings

from iot_protocol.headers import build_headers
from iot_protocol.signing import derive_device_key
from staging_api.domain import evaluate_content_validation
from staging_api.http_runtime import API_METRICS, install_runtime_middleware
from staging_api.security_utils import totp_code
from tools.staging import observe_api_health

LED_2_ID = UUID("55555555-5555-4555-8555-555555555556")
LED_2_DEVICE_ID = UUID("77777777-7777-4777-8777-777777777778")


class _ConvenienceClient(AsgiClient):
    def get(self, path: str, *, headers=None, params=None):
        return self.request("GET", path, headers=headers, params=params)

    def post(self, path: str, *, headers=None, json=None):
        return self.request("POST", path, headers=headers, json_body=json)

    def patch(self, path: str, *, headers=None, json=None):
        return self.request("PATCH", path, headers=headers, json_body=json)


class Week09BackendEdgeCasesAndOperationsTests(unittest.TestCase):
    """End-to-end ASGI & unit regression suite for W9-BE edge cases and AT 12 zero-5xx readiness."""

    def setUp(self):
        API_METRICS.reset()
        self.db = InMemoryStagingDB()
        now = datetime.now(timezone.utc)
        # Add a second LED display to verify overlapping multi-target Emergency Override scenarios.
        self.db.tables["assets"].append({
            "tenant_id": TENANT_ID,
            "site_id": SITE_ID,
            "asset_id": LED_2_ID,
            "asset_code": "W5_LED_002",
            "device_id": LED_2_DEVICE_ID,
            "kind": "led",
            "parent_id": None,
            "location_id": None,
            "location_name": "Nga tu Thu Duc",
            "circuit_id": None,
            "circuit_code": "LED-ZONE-2",
            "latitude": 10.8501,
            "longitude": 106.7717,
            "model": "PCCOM-LED-P4",
            "firmware": "1.2.0",
            "energy_mode": "schedule",
            "heartbeat_s": 30,
            "commissioned_at": now - timedelta(days=5),
            "retired_at": None,
        })
        self.db.tables["ingestion_bindings"].append({
            "tenant_id": TENANT_ID,
            "site_id": SITE_ID,
            "asset_id": LED_2_ID,
            "field_site": "W5_DEMO",
            "device_type": "led_display",
            "device_code": "W5_LED_002",
            "command_mode": "southbound",
            "tenant_code": "t1",
            "cloud_site": "s01",
            "gateway_code": "gw-001",
            "is_demo": False,
        })

        self.app = FastAPI()
        install_runtime_middleware(self.app)
        self.app.include_router(auth_router.router, prefix="/api/v1/auth")
        self.app.include_router(controls_api.router, prefix="/api/v1")
        self.app.include_router(led_workflow.router, prefix="/api/v1")
        self.app.include_router(emergency.router, prefix="/api/v1")
        self.app.include_router(admin_audit.router, prefix="/api/v1")

        self._patches = [
            patch.object(audit, "connection", self.db.connection),
            patch.object(controls_api, "connection", self.db.connection),
            patch.object(led_workflow, "connection", self.db.connection),
            patch.object(emergency, "connection", self.db.connection),
            patch.object(admin_audit, "connection", self.db.connection),
            patch.object(dispatcher_mod, "connection", self.db.connection),
            patch.object(sec_mod, "get_auth_session", self.db.get_auth_session),
            patch.object(auth_router, "create_auth_session", self.db.create_auth_session),
            patch.object(auth_router, "get_auth_session", self.db.get_auth_session),
            patch.object(auth_router, "rotate_auth_session", self.db.rotate_auth_session),
            patch.object(auth_router, "revoke_auth_session", self.db.revoke_auth_session),
            patch.object(auth_router, "get_user_by_username", self.db.get_user_by_username),
            patch.object(auth_router, "get_user_by_id", self.db.get_user_by_id),
            patch.object(auth_router, "get_user_roles", self.db.get_user_roles),
            patch.object(auth_router, "get_user_scopes", self.db.get_user_scopes),
            patch.object(auth_router, "upsert_user_mfa", self.db.upsert_user_mfa),
        ]
        for p in self._patches:
            p.start()
        self.client = _ConvenienceClient(self.app)

    def tearDown(self):
        for p in reversed(self._patches):
            p.stop()

    def _headers(self, token: str, **extra) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {token}",
            "X-Tenant-Id": str(TENANT_ID),
            "X-Site-Id": str(SITE_ID),
            **extra,
        }

    def _login(self, username: str, password: str) -> dict:
        res = self.client.post("/api/v1/auth/login", json={"username": username, "password": password})
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()

    def _provision_users(self) -> dict[str, dict]:
        admin_tok = self._login(settings.dev_username, settings.dev_password)["access_token"]
        users: dict[str, dict] = {
            "ADMIN": {"token": admin_tok, "user_id": str(ADMIN_USER_ID), "username": settings.dev_username}
        }
        for role, enable_mfa in [
            ("CONTENT_AUTHOR", False),
            ("CONTENT_APPROVER", False),
            ("CONTENT_PUBLISHER", False),
            ("OPERATOR", True),
            ("AUDITOR", False),
        ]:
            uname = f"demo_{role.lower().replace('content_', '')}"
            pwd = f"StrongPass!{role}2026"
            r = self.client.post(
                "/api/v1/users",
                headers={"Authorization": f"Bearer {admin_tok}", "X-Tenant-Id": str(TENANT_ID)},
                json={
                    "username": uname,
                    "password": pwd,
                    "display_name": f"W9 {role}",
                    "roles": [role],
                    "site_ids": [str(SITE_ID)],
                    "enable_mfa": enable_mfa,
                },
            )
            self.assertEqual(r.status_code, 201, r.text)
            info = r.json()
            info["password"] = pwd
            info["token"] = self._login(uname, pwd)["access_token"]
            users[role] = info
        return users

    def _publish_normal_playlist(self, users: dict[str, dict], target_ids: list[str], title: str = "Normal Playlist") -> str:
        now = datetime.now(timezone.utc)
        c = self.client.post(
            "/api/v1/content",
            headers=self._headers(users["CONTENT_AUTHOR"]["token"]),
            json={
                "title": title,
                "mediaUri": "https://cdn.pccom.vn/normal_w9.mp4",
                "mediaType": "video/mp4",
                "fileSizeBytes": 4_000_000,
                "widthPx": 1920,
                "heightPx": 1080,
                "durationSec": 20,
                "targetIds": target_ids,
                "startAt": (now - timedelta(seconds=10)).isoformat(),
                "endAt": (now + timedelta(hours=2)).isoformat(),
                "timeZone": "Asia/Ho_Chi_Minh",
                "contentRightsReference": "PCCOM-W9-NORMAL",
            },
        )
        self.assertEqual(c.status_code, 201, c.text)
        cid = c.json()["contentId"]
        sub = self.client.post(
            f"/api/v1/content/{cid}/submit-approval",
            headers=self._headers(users["CONTENT_AUTHOR"]["token"]),
        )
        self.assertEqual(sub.status_code, 202, sub.text)
        aid = sub.json()["approvalId"]
        dec = self.client.post(
            f"/api/v1/approvals/{aid}/decision",
            headers=self._headers(users["CONTENT_APPROVER"]["token"]),
            json={"decision": "approve", "comment": "OK"},
        )
        self.assertEqual(dec.status_code, 200, dec.text)
        pub = self.client.post(
            f"/api/v1/content/{cid}/publish",
            headers=self._headers(users["CONTENT_PUBLISHER"]["token"]),
            json={"scheduleMode": "immediate"},
        )
        self.assertEqual(pub.status_code, 202, pub.text)
        return cid

    def test_01_overlapping_multi_target_emergency_e2_expires_before_e1_restores_screen_a(self):
        """QA SCRUM-53 §3 fix: E2 supersedes E1 on LED_1, E2 expires before E1 -> LED_1 MUST restore while LED_2 stays on E1."""
        users = self._provision_users()
        op_tok = users["OPERATOR"]["token"]
        op_mfa = users["OPERATOR"]["mfa_secret"]
        normal_cid = self._publish_normal_playlist(users, [str(LED_ID), str(LED_2_ID)])

        # E1 overrides both LED_1 and LED_2 for 120s
        e1 = self.client.post(
            "/api/v1/emergency/broadcast",
            headers=self._headers(op_tok),
            json={
                "title": "CITYWIDE STORM ALERT (E1)",
                "message": "Stay indoors across zone 1 & 2.",
                "severity": "CRITICAL",
                "authorityName": "City Command",
                "reason": "Multi-display storm warning E1",
                "targetIds": [str(LED_ID), str(LED_2_ID)],
                "ttlSeconds": 120,
                "confirmOverride": True,
                "mfaCode": totp_code(op_mfa),
            },
        )
        self.assertEqual(e1.status_code, 202, e1.text)
        e1_id = e1.json()["broadcastId"]

        # E2 supersedes ONLY LED_1 for 10s (shorter TTL than E1)
        e2 = self.client.post(
            "/api/v1/emergency/broadcast",
            headers=self._headers(op_tok),
            json={
                "title": "LOCAL TRAFFIC DETOUR (E2)",
                "message": "Road A closed temporarily.",
                "severity": "HIGH",
                "authorityName": "Traffic Control",
                "reason": "Local override on screen A only",
                "targetIds": [str(LED_ID)],
                "ttlSeconds": 10,
                "confirmOverride": True,
                "mfaCode": totp_code(op_mfa),
            },
        )
        self.assertEqual(e2.status_code, 202, e2.text)
        e2_id = e2.json()["broadcastId"]

        # E1 must remain active (still owns LED_2), with LED_1 marked expired/superseded
        e1_mid = self.client.get(f"/api/v1/emergency/broadcasts/{e1_id}", headers=self._headers(op_tok)).json()
        self.assertEqual(e1_mid["status"], "active")
        e1_targets = {t["assetId"]: t["state"] for t in e1_mid["targets"]}
        self.assertEqual(e1_targets[str(LED_ID)], "expired")
        self.assertEqual(e1_targets[str(LED_2_ID)], "queued")

        # Expire E2 BEFORE E1
        past = datetime.now(timezone.utc) - timedelta(seconds=1)
        for b in self.db.tables["emergency_broadcasts"]:
            if str(b["broadcast_id"]) == e2_id:
                b["expires_at"] = past

        # Screen A (LED_1) MUST restore normal playlist and emit EMERGENCY_CLEAR — NOT be blocked by E1!
        pb_a = self.client.get(f"/api/v1/led/displays/{LED_ID}/playback", headers=self._headers(op_tok)).json()
        self.assertEqual(pb_a["mode"], "active_playlist")
        self.assertFalse(pb_a["overrideActive"])
        self.assertEqual(pb_a["activePlaylist"]["contentId"], normal_cid)

        # Screen B (LED_2) MUST still display E1
        pb_b = self.client.get(f"/api/v1/led/displays/{LED_2_ID}/playback", headers=self._headers(op_tok)).json()
        self.assertEqual(pb_b["mode"], "emergency_override")
        self.assertTrue(pb_b["overrideActive"])
        self.assertEqual(pb_b["activeEmergency"]["broadcastId"], e1_id)

        clears_a_before = [
            c for c in self.db.tables["led_commands"]
            if c["command_type"] == "emergency_clear" and c["asset_id"] == LED_ID
        ]
        self.assertEqual(len(clears_a_before), 1)
        self.assertEqual(clears_a_before[0]["payload"]["restore_mode"], "playlist")

        # Now expire E1 -> ONLY LED_2 gets EMERGENCY_CLEAR; LED_1 MUST NOT get a duplicate clear!
        for b in self.db.tables["emergency_broadcasts"]:
            if str(b["broadcast_id"]) == e1_id:
                b["expires_at"] = datetime.now(timezone.utc) - timedelta(seconds=1)

        pb_b_after = self.client.get(f"/api/v1/led/displays/{LED_2_ID}/playback", headers=self._headers(op_tok)).json()
        self.assertEqual(pb_b_after["mode"], "active_playlist")
        self.assertFalse(pb_b_after["overrideActive"])

        clears_a_after = [
            c for c in self.db.tables["led_commands"]
            if c["command_type"] == "emergency_clear" and c["asset_id"] == LED_ID
        ]
        clears_b_after = [
            c for c in self.db.tables["led_commands"]
            if c["command_type"] == "emergency_clear" and c["asset_id"] == LED_2_ID
        ]
        self.assertEqual(len(clears_a_after), 1, "Superseded LED_1 should not receive duplicate EMERGENCY_CLEAR")
        self.assertEqual(len(clears_b_after), 1, "LED_2 must receive exactly one EMERGENCY_CLEAR")
        self.assertEqual(API_METRICS.snapshot()["responses_5xx"], 0)

    def test_02_overlapping_emergency_cancel_early_and_third_override_e3(self):
        """Early cancel of E2 restores LED_1 while E1 holds LED_2; subsequent E3 on LED_1 stays isolated from E1."""
        users = self._provision_users()
        op_tok = users["OPERATOR"]["token"]
        op_mfa = users["OPERATOR"]["mfa_secret"]
        self._publish_normal_playlist(users, [str(LED_ID), str(LED_2_ID)])

        e1_id = self.client.post(
            "/api/v1/emergency/broadcast",
            headers=self._headers(op_tok),
            json={
                "title": "E1 DUAL SCREEN",
                "message": "Alert E1",
                "severity": "CRITICAL",
                "authorityName": "NOC",
                "reason": "Overlap cancel drill E1",
                "targetIds": [str(LED_ID), str(LED_2_ID)],
                "ttlSeconds": 180,
                "confirmOverride": True,
                "mfaCode": totp_code(op_mfa),
            },
        ).json()["broadcastId"]

        e2_id = self.client.post(
            "/api/v1/emergency/broadcast",
            headers=self._headers(op_tok),
            json={
                "title": "E2 SCREEN A",
                "message": "Alert E2",
                "severity": "WARNING",
                "authorityName": "NOC",
                "reason": "Overlap cancel drill E2",
                "targetIds": [str(LED_ID)],
                "ttlSeconds": 90,
                "confirmOverride": True,
                "mfaCode": totp_code(op_mfa),
            },
        ).json()["broadcastId"]

        # Cancel E2 early -> LED_1 restores, LED_2 stays on E1
        cancel_e2 = self.client.post(
            f"/api/v1/emergency/broadcasts/{e2_id}/cancel",
            headers=self._headers(op_tok),
            json={"reason": "E2 incident cleared early"},
        )
        self.assertEqual(cancel_e2.status_code, 200, cancel_e2.text)
        pb_a = self.client.get(f"/api/v1/led/displays/{LED_ID}/playback", headers=self._headers(op_tok)).json()
        self.assertEqual(pb_a["mode"], "active_playlist")

        # Activate E3 on LED_1 while E1 is still active on LED_2
        e3_id = self.client.post(
            "/api/v1/emergency/broadcast",
            headers=self._headers(op_tok),
            json={
                "title": "E3 SCREEN A",
                "message": "Alert E3",
                "severity": "HIGH",
                "authorityName": "NOC",
                "reason": "Third override on screen A",
                "targetIds": [str(LED_ID)],
                "ttlSeconds": 60,
                "confirmOverride": True,
                "mfaCode": totp_code(op_mfa),
            },
        ).json()["broadcastId"]

        # Cancel E1 -> ONLY LED_2 restores; LED_1 stays under E3!
        cancel_e1 = self.client.post(
            f"/api/v1/emergency/broadcasts/{e1_id}/cancel",
            headers=self._headers(op_tok),
            json={"reason": "E1 finished on screen B"},
        )
        self.assertEqual(cancel_e1.status_code, 200, cancel_e1.text)
        pb_a_e3 = self.client.get(f"/api/v1/led/displays/{LED_ID}/playback", headers=self._headers(op_tok)).json()
        self.assertEqual(pb_a_e3["mode"], "emergency_override")
        self.assertEqual(pb_a_e3["activeEmergency"]["broadcastId"], e3_id)
        pb_b_done = self.client.get(f"/api/v1/led/displays/{LED_2_ID}/playback", headers=self._headers(op_tok)).json()
        self.assertEqual(pb_b_done["mode"], "active_playlist")
        self.assertEqual(API_METRICS.snapshot()["responses_5xx"], 0)

    def test_03_emergency_idempotency_targets_conflict_expired_cancel_partial_dual_and_latency(self):
        """Verify direct idempotency targetIds conflict (409), partial Dual-Control (403), expired cancel race (409), and latencySeconds."""
        users = self._provision_users()
        op_tok = users["OPERATOR"]["token"]
        op_mfa = users["OPERATOR"]["mfa_secret"]

        # Partial Dual-Control (username without password, password without username) -> 403 + audit
        for partial in (
            {"secondaryUsername": "demo_approver"},
            {"secondaryPassword": "StrongPass!CONTENT_APPROVER2026"},
        ):
            r_partial = self.client.post(
                "/api/v1/emergency/broadcast",
                headers=self._headers(op_tok),
                json={
                    "title": "PARTIAL DUAL",
                    "message": "Must fail 403",
                    "severity": "CRITICAL",
                    "authorityName": "NOC",
                    "reason": "Partial credentials check",
                    "targetIds": [str(LED_ID)],
                    "ttlSeconds": 30,
                    "confirmOverride": True,
                    **partial,
                },
            )
            self.assertEqual(r_partial.status_code, 403, r_partial.text)

        # Direct emergency with Idempotency-Key targeting LED_1
        idem = str(uuid4())
        base_body = {
            "title": "IDEM TARGET TEST",
            "message": "Screen 1 emergency",
            "severity": "CRITICAL",
            "authorityName": "NOC",
            "reason": "Idempotency target verification",
            "targetIds": [str(LED_ID)],
            "ttlSeconds": 60,
            "confirmOverride": True,
            "mfaCode": totp_code(op_mfa),
        }
        r1 = self.client.post(
            "/api/v1/emergency/broadcast",
            headers=self._headers(op_tok, **{"Idempotency-Key": idem}),
            json=base_body,
        )
        self.assertEqual(r1.status_code, 202, r1.text)
        bid = r1.json()["broadcastId"]

        # Replay with identical targets -> 202 same broadcastId
        r_same = self.client.post(
            "/api/v1/emergency/broadcast",
            headers=self._headers(op_tok, **{"Idempotency-Key": idem}),
            json=base_body,
        )
        self.assertEqual(r_same.status_code, 202)
        self.assertEqual(r_same.json()["broadcastId"], bid)

        # Replay with same Idempotency-Key but DIFFERENT targetIds -> 409 Conflict!
        r_diff_target = self.client.post(
            "/api/v1/emergency/broadcast",
            headers=self._headers(op_tok, **{"Idempotency-Key": idem}),
            json={**base_body, "targetIds": [str(LED_2_ID)]},
        )
        self.assertEqual(r_diff_target.status_code, 409, r_diff_target.text)

        # Simulate player ACK and verify latencySeconds is computed accurately
        override_cmd_id = r1.json()["targets"][0]["overrideCommandId"]
        d = dispatcher_mod.Dispatcher()
        d.client = SimpleNamespace(
            publish=lambda *a, **kw: SimpleNamespace(wait_for_publish=lambda timeout: None, is_published=lambda: True),
            ack=lambda mid, qos: None,
        )
        d.connected.set()
        d.tick()
        key = derive_device_key(db_secret("SIGNING_SECRET"), "W5_DEMO", "led_display", "W5_LED_001")
        rtopic = "commands/v1/W5_DEMO/led_display/W5_LED_001/emergency/result"
        ack_body = json.dumps({"command_id": override_cmd_id, "status": "ACTIVE", "reason": "Displayed"})
        rheaders, _, _ = build_headers(key, rtopic, ack_body, correlation_id=override_cmd_id)
        d.on_message(None, None, SimpleNamespace(
            topic=rtopic, payload=ack_body.encode("utf-8"), retain=False, qos=1, mid=51,
            properties=SimpleNamespace(UserProperty=list(rheaders.items())),
        ))
        d.tick()

        detail = self.client.get(f"/api/v1/emergency/broadcasts/{bid}", headers=self._headers(op_tok)).json()
        self.assertEqual(detail["targets"][0]["state"], "active")
        self.assertIsNotNone(detail["targets"][0]["ackAt"])
        self.assertIsInstance(detail["targets"][0]["latencySeconds"], float)
        self.assertGreaterEqual(detail["targets"][0]["latencySeconds"], 0.0)
        self.assertLess(detail["targets"][0]["latencySeconds"], 15.0)

        # Race condition test: cancel when expires_at already elapsed even if run_sync_expired_emergencies is a no-op
        for b in self.db.tables["emergency_broadcasts"]:
            if str(b["broadcast_id"]) == bid:
                b["expires_at"] = datetime.now(timezone.utc) - timedelta(seconds=2)
        with patch.object(emergency, "run_sync_expired_emergencies", return_value=[]):
            r_race = self.client.post(
                f"/api/v1/emergency/broadcasts/{bid}/cancel",
                headers=self._headers(op_tok),
                json={"reason": "Late cancel attempt"},
            )
        self.assertEqual(r_race.status_code, 409, r_race.text)
        self.assertEqual(API_METRICS.snapshot()["responses_5xx"], 0)

    def test_04_led_workflow_playlist_sync_validation_case_insensitivity_publish_idempotency_and_page_bounds(self):
        """Verify playlist PATCH root sync, case-insensitive MIME/URI, None JSONB safety, publish idempotency, and page bounds."""
        users = self._provision_users()
        now = datetime.now(timezone.utc)

        # Create draft with bad root codec
        created = self.client.post(
            "/api/v1/content",
            headers=self._headers(users["CONTENT_AUTHOR"]["token"]),
            json={
                "title": "Fixable Playlist",
                "mediaUri": "ftp://bad.invalid/old.avi",
                "mediaType": "video/x-msvideo",
                "targetIds": [str(LED_ID)],
                "startAt": (now - timedelta(seconds=5)).isoformat(),
                "endAt": (now + timedelta(hours=1)).isoformat(),
                "timeZone": "Asia/Ho_Chi_Minh",
                "contentRightsReference": "PCCOM-LIC-W9",
            },
        )
        self.assertEqual(created.status_code, 201, created.text)
        cid = created.json()["contentId"]

        # PATCH ONLY playlistItems using mixed-case MIME & URI scheme -> root mediaUri/mediaType auto-sync!
        patched = self.client.patch(
            f"/api/v1/content/{cid}",
            headers=self._headers(users["CONTENT_AUTHOR"]["token"]),
            json={
                "playlistItems": [
                    {
                        "title": "Fixed Spot",
                        "mediaUri": "HTTPS://cdn.pccom.vn/led/fixed.mp4",
                        "mediaType": "VIDEO/MP4",
                        "fileSizeBytes": 2_000_000,
                        "widthPx": 1920,
                        "heightPx": 1080,
                        "durationSec": 15,
                        "orderIndex": 0,
                    }
                ]
            },
        )
        self.assertEqual(patched.status_code, 200, patched.text)
        self.assertEqual(patched.json()["mediaUri"], "HTTPS://cdn.pccom.vn/led/fixed.mp4")
        self.assertEqual(patched.json()["mediaType"], "VIDEO/MP4")

        val = self.client.post(
            f"/api/v1/content/{cid}/validate",
            headers=self._headers(users["CONTENT_AUTHOR"]["token"]),
        )
        self.assertEqual(val.status_code, 200, val.text)
        self.assertTrue(val.json()["passed"], val.json())

        # Direct unit check: None numeric values inside playlist_items JSONB must never throw TypeError (500)
        none_res = evaluate_content_validation(
            {
                "media_uri": "https://cdn.pccom.vn/ok.mp4",
                "media_type": "video/mp4",
                "file_size_bytes": 1024,
                "width_px": 1920,
                "height_px": 1080,
                "playlist_items": [{"mediaUri": "https://cdn.pccom.vn/ok.mp4", "mediaType": "video/mp4", "fileSizeBytes": None, "widthPx": None, "heightPx": None}],
                "target_ids": [str(LED_ID)],
                "start_at": now,
                "end_at": now + timedelta(hours=1),
                "time_zone": "UTC",
                "content_rights_reference": "LIC",
                "malware_scan_status": "clean",
            },
            {str(LED_ID)},
            now,
        )
        self.assertFalse(none_res["passed"])

        # Approve & Publish with Idempotency-Key -> replay with different scheduleMode must return 409!
        aid = self.client.post(
            f"/api/v1/content/{cid}/submit-approval",
            headers=self._headers(users["CONTENT_AUTHOR"]["token"]),
        ).json()["approvalId"]
        self.client.post(
            f"/api/v1/approvals/{aid}/decision",
            headers=self._headers(users["CONTENT_APPROVER"]["token"]),
            json={"decision": "approve"},
        )
        idem = str(uuid4())
        pub1 = self.client.post(
            f"/api/v1/content/{cid}/publish",
            headers=self._headers(users["CONTENT_PUBLISHER"]["token"], **{"Idempotency-Key": idem}),
            json={"scheduleMode": "immediate"},
        )
        self.assertEqual(pub1.status_code, 202, pub1.text)
        pub_conflict = self.client.post(
            f"/api/v1/content/{cid}/publish",
            headers=self._headers(users["CONTENT_PUBLISHER"]["token"], **{"Idempotency-Key": idem}),
            json={"scheduleMode": "scheduled", "requestedStartAt": (now + timedelta(minutes=10)).isoformat()},
        )
        self.assertEqual(pub_conflict.status_code, 409, pub_conflict.text)

        # Pagination overflow protection (no 500 OverflowError or DB bigint error)
        r_huge_content = self.client.get(
            "/api/v1/content?page=99999999999999999999",
            headers=self._headers(users["CONTENT_AUTHOR"]["token"]),
        )
        self.assertEqual(r_huge_content.status_code, 422)
        r_huge_assets = self.client.get(
            "/api/v1/assets?page=99999999999999999999",
            headers=self._headers(users["CONTENT_AUTHOR"]["token"]),
        )
        self.assertEqual(r_huge_assets.status_code, 422)
        self.assertEqual(API_METRICS.snapshot()["responses_5xx"], 0)

    def test_05_zero_5xx_hardening_assets_is_demo_operations_series_mixed_tz_auth_deactivation_and_metrics(self):
        """Verify is_demo parity, mixed naive/aware operations-series, deactivated user refresh block, and 5xx metrics."""
        users = self._provision_users()
        op_tok = users["OPERATOR"]["token"]

        # /api/v1/assets & /api/v1/assets/{id} expose authoritative is_demo boolean (W9-FE Observation parity)
        assets_res = self.client.get("/api/v1/assets", headers=self._headers(op_tok))
        self.assertEqual(assets_res.status_code, 200)
        by_id = {a["asset_id"]: a for a in assets_res.json()["items"]}
        self.assertIs(by_id[str(LED_ID)]["is_demo"], True)
        self.assertIs(by_id[str(LED_2_ID)]["is_demo"], False)

        single_asset = self.client.get(f"/api/v1/assets/{LED_2_ID}", headers=self._headers(op_tok))
        self.assertEqual(single_asset.status_code, 200)
        self.assertIs(single_asset.json()["is_demo"], False)

        # Mixed naive start_time + aware end_time must return 200 (never 500 TypeError)
        now = datetime.now(timezone.utc)
        naive_start = (now - timedelta(hours=1)).replace(tzinfo=None).isoformat()
        aware_end = (now + timedelta(minutes=5)).isoformat()
        series_res = self.client.get(
            "/api/v1/analytics/telemetry/operations-series",
            headers={"Authorization": f"Bearer {op_tok}"},
            params={
                "tenant_id": str(TENANT_ID),
                "site_id": str(SITE_ID),
                "start_time": naive_start,
                "end_time": aware_end,
                "bucket_s": 300,
            },
        )
        self.assertEqual(series_res.status_code, 200, series_res.text)
        self.assertGreaterEqual(len(series_res.json()["items"]), 1)

        # Deactivating a user blocks subsequent refresh token rotation immediately (AT 12 revocation)
        login_pair = self._login("demo_author", "StrongPass!CONTENT_AUTHOR2026")
        for u in self.db.tables["users"]:
            if u["username"] == "demo_author":
                u["is_active"] = False
        r_ref = self.client.post("/api/v1/auth/refresh", json={"refresh_token": login_pair["refresh_token"]})
        self.assertEqual(r_ref.status_code, 401, r_ref.text)

        # Verify 0 HTTP 5xx recorded across all normal + edge-case traffic above
        snap_before = API_METRICS.snapshot()
        self.assertGreater(snap_before["requests_total"], 0)
        self.assertEqual(snap_before["responses_5xx"], 0)
        self.assertIn("pccom_http_errors_5xx_total 0", API_METRICS.prometheus_lines())

        # Verify DeadlockDetected (40P01) -> 409 and LockNotAvailable (55P03) -> 503 via middleware
        err_app = FastAPI()
        install_runtime_middleware(err_app)

        class FakeDeadlock(Exception):
            sqlstate = "40P01"

        class FakeLockTimeout(Exception):
            sqlstate = "55P03"

        @err_app.get("/boom-deadlock")
        def _boom_deadlock():
            raise FakeDeadlock("deadlock detected")

        @err_app.get("/boom-lock")
        def _boom_lock():
            raise FakeLockTimeout("could not obtain lock")

        err_client = _ConvenienceClient(err_app)
        r_dl = err_client.get("/boom-deadlock")
        self.assertEqual(r_dl.status_code, 409)
        self.assertEqual(r_dl.json()["code"], "CONFLICT")
        r_lk = err_client.get("/boom-lock")
        self.assertEqual(r_lk.status_code, 503)
        self.assertEqual(r_lk.json()["code"], "SERVICE_UNAVAILABLE")
        self.assertEqual(API_METRICS.snapshot()["responses_5xx"], 1)

    def test_06_dispatcher_poison_pill_protection_and_failed_emergency_clear(self):
        """Malformed MQTT payloads must be safely dropped (return True), and failed emergency_clear must set state='failed'."""
        d = dispatcher_mod.Dispatcher()
        for bad_payload in (b"null", b"[1, 2, 3]", b'"ok"', b'{"command_id": "not-a-uuid", "status": "EXECUTED"}'):
            msg = SimpleNamespace(topic="commands/v1/W5_DEMO/light/W5_LIGHT_001/dim/result", payload=bad_payload, properties=None)
            self.assertTrue(d.apply_result(msg), f"Poison dimming payload was not dropped: {bad_payload!r}")
            led_msg = SimpleNamespace(topic="commands/v1/W5_DEMO/led_display/W5_LED_001/content/result", payload=bad_payload, properties=None)
            self.assertTrue(d.apply_led_result(led_msg), f"Poison LED payload was not dropped: {bad_payload!r}")

        # Failed emergency_clear ACK must mark target as 'failed' instead of falsely 'restored'
        users = self._provision_users()
        op_tok = users["OPERATOR"]["token"]
        op_mfa = users["OPERATOR"]["mfa_secret"]
        e_res = self.client.post(
            "/api/v1/emergency/broadcast",
            headers=self._headers(op_tok),
            json={
                "title": "CLEAR FAIL TEST",
                "message": "Check failed restore",
                "severity": "CRITICAL",
                "authorityName": "NOC",
                "reason": "Failed emergency_clear verification",
                "targetIds": [str(LED_ID)],
                "ttlSeconds": 30,
                "confirmOverride": True,
                "mfaCode": totp_code(op_mfa),
            },
        )
        bid = e_res.json()["broadcastId"]
        cancel_res = self.client.post(
            f"/api/v1/emergency/broadcasts/{bid}/cancel",
            headers=self._headers(op_tok),
            json={"reason": "Trigger emergency_clear command"},
        )
        clear_cmd_id = cancel_res.json()["targets"][0]["restoreCommandId"]
        key = derive_device_key(db_secret("SIGNING_SECRET"), "W5_DEMO", "led_display", "W5_LED_001")
        rtopic = "commands/v1/W5_DEMO/led_display/W5_LED_001/emergency/result"
        fail_body = json.dumps({"command_id": clear_cmd_id, "status": "FAILED", "reason": "Player display driver busy"})
        rheaders, _, _ = build_headers(key, rtopic, fail_body, correlation_id=clear_cmd_id)
        handled = d.apply_led_result(SimpleNamespace(
            topic=rtopic,
            payload=fail_body.encode("utf-8"),
            properties=SimpleNamespace(UserProperty=list(rheaders.items())),
        ))
        self.assertTrue(handled)
        after = self.client.get(f"/api/v1/emergency/broadcasts/{bid}", headers=self._headers(op_tok)).json()
        self.assertEqual(after["targets"][0]["state"], "failed")

    def test_07_observe_api_health_tool_and_at12_handover_deliverables(self):
        """Verify zero-5xx observation analyzer, secret redaction, monitoring configs, OpenAPI parity, and AT 12 runbook."""
        clean_metrics = (
            "# TYPE pccom_db_connected gauge\npccom_db_connected 1\n"
            "# TYPE pccom_mqtt_connected gauge\npccom_mqtt_connected 1\n"
            "# TYPE pccom_http_requests_total counter\npccom_http_requests_total 420\n"
            "# TYPE pccom_http_errors_5xx_total counter\npccom_http_errors_5xx_total 0\n"
        )
        parsed = observe_api_health.parse_prometheus_text(clean_metrics)
        self.assertEqual(parsed["pccom_http_errors_5xx_total"], 0.0)
        self.assertEqual(parsed["pccom_mqtt_connected"], 1.0)

        clean_logs = [
            'INFO: 127.0.0.1:44210 - "GET /api/v1/assets HTTP/1.1" 200 OK',
            '172.18.0.5 - - [27/Dec/2026:10:00:00 +0000] "GET /api/v1/content HTTP/1.1" 200 512 "https://pccom/" "Mozilla/5.0"',
            'INFO: 127.0.0.1:44211 - "POST /api/v1/approvals/123/decision HTTP/1.1" 403 Forbidden',
        ]
        clean_audit = observe_api_health.analyze_api_logs(clean_logs)
        self.assertTrue(clean_audit["zero_5xx"])
        self.assertEqual(clean_audit["errors_5xx"], 0)

        dirty_logs = [
            'ERROR: API_5XX status=500 method=POST path=/api/v1/content duration_ms=12.4 correlation_id=cid-999 Authorization=Bearer secretToken123',
            '172.18.0.5 - - [27/Dec/2026:10:01:00 +0000] "POST /api/v1/emergency/broadcast HTTP/1.1" 502 150 "-" "curl/8.0"',
            'Traceback (most recent call last):',
        ]
        dirty_audit = observe_api_health.analyze_api_logs(dirty_logs)
        self.assertFalse(dirty_audit["zero_5xx"])
        self.assertEqual(dirty_audit["errors_5xx"], 2)
        self.assertEqual(dirty_audit["errors_500"], 1)
        self.assertEqual(dirty_audit["errors_502_504"], 1)
        self.assertEqual(dirty_audit["traceback_count"], 1)
        self.assertIn("cid-999", dirty_audit["correlation_ids"])
        self.assertNotIn("secretToken123", dirty_audit["samples"][0]["excerpt"])
        self.assertIn("[REDACTED]", dirty_audit["samples"][0]["excerpt"])

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            m_ok = tmp_dir / "metrics_ok.prom"
            m_ok.write_text(clean_metrics, encoding="utf-8")
            l_ok = tmp_dir / "api_ok.log"
            l_ok.write_text("\n".join(clean_logs) + "\n", encoding="utf-8")
            out_json = tmp_dir / "report.json"
            out_md = tmp_dir / "report.md"

            rc_ok = observe_api_health.main([
                "--metrics-file", str(m_ok),
                "--log-file", str(l_ok),
                "--out-json", str(out_json),
                "--out-md", str(out_md),
            ])
            self.assertEqual(rc_ok, 0)
            rep = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertEqual(rep["overall_status"], "PASS")
            self.assertTrue(rep["zero_5xx_pass"])
            self.assertIn("0 errors 5xx", out_md.read_text(encoding="utf-8"))

            l_bad = tmp_dir / "api_bad.log"
            l_bad.write_text("\n".join(dirty_logs) + "\n", encoding="utf-8")
            rc_bad = observe_api_health.main(["--log-file", str(l_bad)])
            self.assertEqual(rc_bad, 1)

        # Verify AT 12 runbook, monitoring rules, Grafana overview JSON, and OpenAPI spec parity
        runbook = (REPO_ROOT / "docs/backend/BACKEND_OPERATIONS_AND_CREDENTIAL_ROTATION_AT12.md").read_text(encoding="utf-8")
        for section in ("AT 12", "DSP 02", "DSP 08", "JWT_SECRET", "SIGNING_SECRET", "observe_api_health.py", "pccom_http_errors_5xx_total"):
            self.assertIn(section, runbook)

        alerts_yml = (REPO_ROOT / "deploy/staging/monitoring/alerts.yml").read_text(encoding="utf-8")
        self.assertIn("CoreApi5xxDetected", alerts_yml)
        self.assertIn("pccom_http_errors_5xx_total", alerts_yml)

        overview = json.loads((REPO_ROOT / "deploy/staging/monitoring/overview.json").read_text(encoding="utf-8"))
        self.assertTrue(any(p.get("title") == "API 5xx errors" for p in overview["panels"]))

        spec_raw = (REPO_ROOT / "docs/backend/SCRUM-19/CoreAPIOpenAPI_3.0.3.yaml").read_text(encoding="utf-8")
        self.assertIn("is_demo:", spec_raw)
        self.assertIn("latencySeconds:", spec_raw)
        if importlib.util.find_spec("yaml") is not None:
            import yaml
            spec = yaml.safe_load(spec_raw)
            self.assertEqual(spec["openapi"], "3.0.3")
            self.assertIn("is_demo", spec["components"]["schemas"]["Asset"]["properties"])
            self.assertIn(
                "latencySeconds",
                spec["components"]["schemas"]["EmergencyBroadcast"]["properties"]["targets"]["items"]["properties"],
            )


if __name__ == "__main__":
    unittest.main()
