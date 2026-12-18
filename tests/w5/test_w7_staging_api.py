"""Real PostgreSQL integration tests for Week 07 Staging API.

Verifies against actual PostgreSQL schema (001_init.sql + 001..005 staging SQL):
- Multi-user RBAC & tenant/site isolation (SEC 02)
- LED Content multi-tier state machine: Draft -> Review -> Approved -> Scheduled -> Active -> Expired
- Anti-self-approval (DSP 03), validation blocking (TC-04), PUB 01 edit invalidation (TC-06),
  and revocation (DSP 04)
- Emergency Broadcast Override with 2-Layer Auth (Challenge + TOTP & Dual-Control),
  CTL 03 preemption, automatic TTL expiry, and automatic normal playlist restore (DSP 07/08)
- End-to-End OpenAPI 3.0.3 Dimming -> MQTT outbox -> ACK -> synced measured telemetry readback -> verified
- Append-only audit trigger + SHA-256 hash chain verification (SEC 04, TC-12)
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from ingestion.publish_demo import encode, topic_for
from ingestion.worker import Delivery
from iot_protocol.headers import build_headers, verify_envelope
from iot_protocol.signing import derive_device_key
from staging_api.security_utils import totp_code
from test_ingestion import native, store

TENANT_ID = "11111111-1111-4111-8111-111111111111"
SITE_ID = "22222222-2222-4222-8222-222222222222"
LIGHT_ID = "44444444-4444-4444-8444-444444444444"
LED_ID = "55555555-5555-4555-8555-555555555555"


@pytest.fixture()
def client(db, monkeypatch):
    from staging_api import main

    monkeypatch.setattr(main.dispatcher, "start", lambda: None)
    monkeypatch.setattr(main.dispatcher, "stop", lambda: None)
    with TestClient(main.app) as c:
        yield c


def _login(client: TestClient, username: str, password: str) -> str:
    res = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


def _headers(token: str, tenant_id: str = TENANT_ID, site_id: str = SITE_ID, **extra) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "X-Tenant-Id": tenant_id,
        "X-Site-Id": site_id,
        **extra,
    }


def _provision_rbac_users(client: TestClient):
    admin_tok = _login(client, "admin", "test-only-operator-password-for-test-session")
    users = {}
    for role, enable_mfa in [
        ("CONTENT_AUTHOR", False),
        ("CONTENT_APPROVER", False),
        ("CONTENT_PUBLISHER", False),
        ("OPERATOR", True),
        ("AUDITOR", False),
    ]:
        uname = role.lower()
        pwd = f"StrongPass!{role}2026"
        r = client.post(
            "/api/v1/users",
            headers={"Authorization": f"Bearer {admin_tok}", "X-Tenant-Id": TENANT_ID},
            json={
                "username": uname,
                "password": pwd,
                "display_name": f"Test {role}",
                "roles": [role],
                "site_ids": [SITE_ID],
                "enable_mfa": enable_mfa,
            },
        )
        assert r.status_code == 201, r.text
        data = r.json()
        data["password"] = pwd
        data["token"] = _login(client, uname, pwd)
        users[role] = data
    users["ADMIN"] = {"token": admin_tok}
    return users


def test_led_content_full_state_machine_rbac_invalidation_and_expiry(client, db):
    users = _provision_rbac_users(client)
    now = datetime.now(timezone.utc)

    # 1. Invalid media fails validation and cannot be submitted for approval (TC-04)
    bad_draft = client.post(
        "/api/v1/content",
        headers=_headers(users["CONTENT_AUTHOR"]["token"]),
        json={
            "title": "Bad Codec Draft",
            "mediaUri": "https://cdn.pccom.vn/bad.avi",
            "mediaType": "video/x-msvideo",
            "targetIds": [LED_ID],
            "startAt": now.isoformat(),
            "endAt": (now + timedelta(hours=1)).isoformat(),
            "timeZone": "Asia/Ho_Chi_Minh",
            "contentRightsReference": "",
        },
    )
    assert bad_draft.status_code == 201, bad_draft.text
    bad_id = bad_draft.json()["contentId"]
    val_bad = client.post(f"/api/v1/content/{bad_id}/validate", headers=_headers(users["CONTENT_AUTHOR"]["token"]))
    assert val_bad.status_code == 200 and val_bad.json()["passed"] is False
    sub_bad = client.post(f"/api/v1/content/{bad_id}/submit-approval", headers=_headers(users["CONTENT_AUTHOR"]["token"]))
    assert sub_bad.status_code == 422

    # 2. Create valid multi-item LED Playlist Draft
    draft_res = client.post(
        "/api/v1/content",
        headers=_headers(users["CONTENT_AUTHOR"]["token"]),
        json={
            "title": "City Safety Playlist",
            "mediaUri": "https://cdn.pccom.vn/safety.mp4",
            "mediaType": "video/mp4",
            "fileSizeBytes": 4_000_000,
            "widthPx": 1920,
            "heightPx": 1080,
            "durationSec": 20,
            "playlistItems": [
                {
                    "title": "Slide 1",
                    "mediaUri": "https://cdn.pccom.vn/safety.mp4",
                    "mediaType": "video/mp4",
                    "fileSizeBytes": 4_000_000,
                    "widthPx": 1920,
                    "heightPx": 1080,
                    "durationSec": 20,
                    "orderIndex": 0,
                }
            ],
            "targetIds": [LED_ID],
            "startAt": (now - timedelta(seconds=5)).isoformat(),
            "endAt": (now + timedelta(hours=1)).isoformat(),
            "timeZone": "Asia/Ho_Chi_Minh",
            "contentRightsReference": "PCCOM-RIGHTS-2026",
        },
    )
    assert draft_res.status_code == 201, draft_res.text
    cid = draft_res.json()["contentId"]
    assert draft_res.json()["status"] == "draft"

    # Negative RBAC & Tenant Isolation (TC-02, TC-03, TC-11)
    assert client.post(f"/api/v1/content/{cid}/publish", headers=_headers(users["CONTENT_AUTHOR"]["token"]), json={"scheduleMode": "immediate"}).status_code == 403
    assert client.post(f"/api/v1/content/{cid}/publish", headers=_headers(users["AUDITOR"]["token"]), json={"scheduleMode": "immediate"}).status_code == 403
    assert client.get(f"/api/v1/content/{cid}", headers=_headers(users["CONTENT_AUTHOR"]["token"], tenant_id=str(uuid4()))).status_code == 403
    # Cannot publish unapproved draft (TC-05)
    assert client.post(f"/api/v1/content/{cid}/publish", headers=_headers(users["CONTENT_PUBLISHER"]["token"]), json={"scheduleMode": "immediate"}).status_code == 409

    # 3. Validate & Submit -> Review
    assert client.post(f"/api/v1/content/{cid}/validate", headers=_headers(users["CONTENT_AUTHOR"]["token"])).json()["passed"] is True
    sub = client.post(f"/api/v1/content/{cid}/submit-approval", headers=_headers(users["CONTENT_AUTHOR"]["token"]), json={"note": "v1 review"})
    assert sub.status_code == 202 and sub.json()["contentStatus"] == "review"
    aid = sub.json()["approvalId"]

    # 4. DSP 03 Anti-Self-Approval: even if author is also granted CONTENT_APPROVER or ADMIN, self-approval is 403!
    db.execute(
        "INSERT INTO lighting.users_roles VALUES (%s,%s,%s,'CONTENT_APPROVER') ON CONFLICT DO NOTHING",
        (TENANT_ID, SITE_ID, users["CONTENT_AUTHOR"]["user_id"]),
    )
    self_appr = client.post(
        f"/api/v1/approvals/{aid}/decision",
        headers=_headers(users["CONTENT_AUTHOR"]["token"]),
        json={"decision": "approve"},
    )
    assert self_appr.status_code == 403

    # 5. Distinct Approver rejects -> returns to Draft; Author re-submits -> Review -> Distinct Approver approves -> Approved
    rej = client.post(
        f"/api/v1/approvals/{aid}/decision",
        headers=_headers(users["CONTENT_APPROVER"]["token"]),
        json={"decision": "reject", "comment": "Please adjust brightness policy"},
    )
    assert rej.status_code == 200 and rej.json()["contentStatus"] == "draft"

    sub2 = client.post(f"/api/v1/content/{cid}/submit-approval", headers=_headers(users["CONTENT_AUTHOR"]["token"]))
    assert sub2.status_code == 202
    aid2 = sub2.json()["approvalId"]
    appr2 = client.post(
        f"/api/v1/approvals/{aid2}/decision",
        headers=_headers(users["CONTENT_APPROVER"]["token"]),
        json={"decision": "approve", "comment": "Approved v1"},
    )
    assert appr2.status_code == 200 and appr2.json()["contentStatus"] == "approved"

    # 6. PUB 01 Edit after approval invalidates old approval & returns to Draft (TC-06)
    edited = client.patch(
        f"/api/v1/content/{cid}",
        headers=_headers(users["CONTENT_AUTHOR"]["token"]),
        json={"brightnessPolicyId": "night-safe-cap"},
    )
    assert edited.status_code == 200
    assert edited.json()["status"] == "draft" and edited.json()["version"] == 2
    assert client.post(f"/api/v1/content/{cid}/publish", headers=_headers(users["CONTENT_PUBLISHER"]["token"]), json={"scheduleMode": "immediate"}).status_code == 409

    # 7. Re-submit v2 -> Approve -> Publish -> Scheduled + MQTT signed dispatch + player ACK -> Active
    sub3 = client.post(f"/api/v1/content/{cid}/submit-approval", headers=_headers(users["CONTENT_AUTHOR"]["token"]))
    aid3 = sub3.json()["approvalId"]
    assert client.post(
        f"/api/v1/approvals/{aid3}/decision",
        headers=_headers(users["CONTENT_APPROVER"]["token"]),
        json={"decision": "approve"},
    ).json()["contentStatus"] == "approved"

    idem = str(uuid4())
    pub = client.post(
        f"/api/v1/content/{cid}/publish",
        headers=_headers(users["CONTENT_PUBLISHER"]["token"], **{"Idempotency-Key": idem}),
        json={"scheduleMode": "immediate"},
    )
    assert pub.status_code == 202 and pub.json()["contentStatus"] == "scheduled"
    # Idempotent replay returns exact same publicationId
    pub_replay = client.post(
        f"/api/v1/content/{cid}/publish",
        headers=_headers(users["CONTENT_PUBLISHER"]["token"], **{"Idempotency-Key": idem}),
        json={"scheduleMode": "immediate"},
    )
    assert pub_replay.json()["publicationId"] == pub.json()["publicationId"]

    # Simulate MQTT Dispatcher publishing ACTIVATE_MANIFEST and receiving signed player ACTIVE ACK
    from staging_api.db import secret
    from staging_api.dispatcher import Dispatcher

    d = Dispatcher()
    published_mqtt = []

    def fake_publish(topic, payload, **kwargs):
        published_mqtt.append((topic, payload, kwargs))
        body = json.loads(payload)
        parts = topic.split("/")
        key = derive_device_key(secret("SIGNING_SECRET"), parts[2], parts[3], parts[4])
        # Verify signature on outbound command
        v_cid, _, _ = verify_envelope(key, topic, payload, kwargs["properties"].UserProperty)
        assert v_cid == body["command_id"]
        reply = json.dumps({"command_id": v_cid, "status": "ACTIVE"})
        rtopic = topic + "/result"
        rheaders, _, _ = build_headers(key, rtopic, reply, correlation_id=v_cid)
        d.on_message(None, None, SimpleNamespace(
            topic=rtopic, payload=reply.encode(), retain=False, qos=1, mid=10,
            properties=SimpleNamespace(UserProperty=list(rheaders.items())),
        ))
        return SimpleNamespace(wait_for_publish=lambda timeout: None, is_published=lambda: True)

    d.client = SimpleNamespace(publish=fake_publish, ack=lambda mid, qos: None)
    d.connected.set()
    d.tick()
    d.tick()
    assert any(t.endswith("/led_display/W5_LED_001/content") for t, _, _ in published_mqtt)
    assert client.get(f"/api/v1/content/{cid}", headers=_headers(users["CONTENT_AUTHOR"]["token"])).json()["status"] == "active"

    # 8. Automatic Expiry (Scheduled/Active -> Expired) & block reactivation (Annex C)
    db.execute("UPDATE lighting.led_contents SET end_at = clock_timestamp() - interval '1 second' WHERE content_id = %s", (cid,))
    d.tick()
    after_exp = client.get(f"/api/v1/content/{cid}", headers=_headers(users["CONTENT_AUTHOR"]["token"])).json()
    assert after_exp["status"] == "expired"
    assert client.post(
        f"/api/v1/content/{cid}/publish",
        headers=_headers(users["CONTENT_PUBLISHER"]["token"]),
        json={"scheduleMode": "immediate"},
    ).status_code == 409

    # 9. Week 08 Revoke E2E (Approved -> Scheduled -> Active -> Revoked + MQTT REVOKE_MANIFEST + Playback fallback)
    rev_draft = client.post(
        "/api/v1/content",
        headers=_headers(users["CONTENT_AUTHOR"]["token"]),
        json={
            "title": "Revocable Campaign",
            "mediaUri": "https://cdn.pccom.vn/revocable.mp4",
            "mediaType": "video/mp4",
            "targetIds": [LED_ID],
            "startAt": (now - timedelta(seconds=5)).isoformat(),
            "endAt": (now + timedelta(hours=2)).isoformat(),
            "timeZone": "Asia/Ho_Chi_Minh",
            "contentRightsReference": "PCCOM-REV-2026",
        },
    )
    assert rev_draft.status_code == 201, rev_draft.text
    rcid = rev_draft.json()["contentId"]
    # Explicit null fields in PATCH must not trigger 500; whitespace-only must return 422
    assert client.patch(
        f"/api/v1/content/{rcid}",
        headers=_headers(users["CONTENT_AUTHOR"]["token"]),
        json={"title": None, "description": "Safe partial update"},
    ).status_code == 200
    assert client.patch(
        f"/api/v1/content/{rcid}",
        headers=_headers(users["CONTENT_AUTHOR"]["token"]),
        json={"title": "   "},
    ).status_code == 422
    raid = client.post(
        f"/api/v1/content/{rcid}/submit-approval",
        headers=_headers(users["CONTENT_AUTHOR"]["token"]),
    ).json()["approvalId"]
    # Enriched approval list includes contentTitle and authorUsername for FE
    approvals_list = client.get(
        "/api/v1/approvals?status=pending",
        headers=_headers(users["CONTENT_APPROVER"]["token"]),
    ).json()["items"]
    assert any(a["approvalId"] == raid and a["contentTitle"] == "Revocable Campaign" for a in approvals_list)
    assert client.post(
        f"/api/v1/approvals/{raid}/decision",
        headers=_headers(users["CONTENT_APPROVER"]["token"]),
        json={"decision": "approve", "comment": "Approved for revoke test"},
    ).json()["contentStatus"] == "approved"
    assert client.post(
        f"/api/v1/content/{rcid}/publish",
        headers=_headers(users["CONTENT_PUBLISHER"]["token"]),
        json={"scheduleMode": "immediate"},
    ).status_code == 202
    rev_res = client.post(
        f"/api/v1/content/{rcid}/revoke",
        headers=_headers(users["CONTENT_APPROVER"]["token"]),
        json={"reason": "Compliance takedown during demo"},
    )
    assert rev_res.status_code == 202 and rev_res.json()["contentStatus"] == "revoked"
    d.tick()
    d.tick()
    pb_after_rev = client.get(
        f"/api/v1/led/displays/{LED_ID}/playback",
        headers=_headers(users["CONTENT_APPROVER"]["token"]),
    ).json()
    assert pb_after_rev["mode"] == "fallback"

    # Verify SEC 04 audit trail records requester, approver, executor, and final state
    audit_items = client.get(
        f"/api/v1/audit-events?target=content:{rcid}",
        headers={"Authorization": f"Bearer {users['AUDITOR']['token']}", "X-Tenant-Id": TENANT_ID},
    ).json()
    actions_map = {e["action"]: e for e in audit_items}
    assert "CONTENT_PUBLISHED" in actions_map
    assert actions_map["CONTENT_PUBLISHED"]["requestedBy"] == users["CONTENT_AUTHOR"]["user_id"]
    assert actions_map["CONTENT_PUBLISHED"]["approvedBy"] == users["CONTENT_APPROVER"]["user_id"]
    assert actions_map["CONTENT_PUBLISHED"]["executedBy"] == users["CONTENT_PUBLISHER"]["user_id"]
    assert actions_map["CONTENT_PUBLISHED"]["finalState"] == "scheduled"
    assert "CONTENT_REVOKED" in actions_map
    assert actions_map["CONTENT_REVOKED"]["executedBy"] == users["CONTENT_APPROVER"]["user_id"]
    assert actions_map["CONTENT_REVOKED"]["finalState"] == "revoked"


def test_emergency_broadcast_2fa_precedence_and_automatic_ttl_expiry(client, db):
    users = _provision_rbac_users(client)
    now = datetime.now(timezone.utc)

    # First schedule a normal approved LED playlist on LED_ID
    c = client.post(
        "/api/v1/content",
        headers=_headers(users["CONTENT_AUTHOR"]["token"]),
        json={
            "title": "Normal Evening Playlist",
            "mediaUri": "https://cdn.pccom.vn/normal.mp4",
            "mediaType": "video/mp4",
            "targetIds": [LED_ID],
            "startAt": (now - timedelta(seconds=10)).isoformat(),
            "endAt": (now + timedelta(hours=2)).isoformat(),
            "timeZone": "Asia/Ho_Chi_Minh",
            "contentRightsReference": "PCCOM-NORMAL-01",
        },
    ).json()
    aid = client.post(f"/api/v1/content/{c['contentId']}/submit-approval", headers=_headers(users["CONTENT_AUTHOR"]["token"])).json()["approvalId"]
    client.post(f"/api/v1/approvals/{aid}/decision", headers=_headers(users["CONTENT_APPROVER"]["token"]), json={"decision": "approve"})
    client.post(f"/api/v1/content/{c['contentId']}/publish", headers=_headers(users["CONTENT_PUBLISHER"]["token"]), json={"scheduleMode": "immediate"})

    # Step 1: Create Emergency Challenge
    chal = client.post(
        "/api/v1/emergency/broadcast/challenge",
        headers=_headers(users["OPERATOR"]["token"]),
        json={
            "title": "TYPHOON EVACUATION ALERT",
            "message": "Seek indoor shelter immediately. Emergency hotline 112.",
            "severity": "CRITICAL",
            "authorityName": "City Disaster Command",
            "reason": "Severe weather warning level 4",
            "targetIds": [LED_ID],
            "ttlSeconds": 5,
        },
    )
    assert chal.status_code == 201, chal.text
    chal_id = chal.json()["challengeId"]

    # Step 2 negative: No 2FA -> 403; wrong TOTP -> 403
    assert client.post(
        f"/api/v1/emergency/broadcast/{chal_id}/confirm",
        headers=_headers(users["OPERATOR"]["token"]),
        json={"confirmOverride": True},
    ).status_code == 403
    assert client.post(
        f"/api/v1/emergency/broadcast/{chal_id}/confirm",
        headers=_headers(users["OPERATOR"]["token"]),
        json={"confirmOverride": True, "mfaCode": "000000"},
    ).status_code == 403

    # Step 2 positive: Valid RFC 6238 TOTP activates override
    code = totp_code(users["OPERATOR"]["mfa_secret"])
    emg = client.post(
        f"/api/v1/emergency/broadcast/{chal_id}/confirm",
        headers=_headers(users["OPERATOR"]["token"]),
        json={"confirmOverride": True, "mfaCode": code},
    )
    assert emg.status_code == 202, emg.text
    bid = emg.json()["broadcastId"]
    assert emg.json()["status"] == "active" and emg.json()["authMethod"] == "challenge_totp"

    # Challenge replay must be rejected with 409
    assert client.post(
        f"/api/v1/emergency/broadcast/{chal_id}/confirm",
        headers=_headers(users["OPERATOR"]["token"]),
        json={"confirmOverride": True, "mfaCode": code},
    ).status_code == 409

    # Effective playback must show Emergency Override preempting Normal Playlist (CTL 03)
    pb1 = client.get(f"/api/v1/led/displays/{LED_ID}/playback", headers=_headers(users["OPERATOR"]["token"])).json()
    assert pb1["mode"] == "emergency_override" and pb1["overrideActive"] is True
    assert pb1["preemptedPlaylist"]["contentId"] == c["contentId"]

    # Dispatch emergency_override over MQTT, then expire TTL and verify automatic EMERGENCY_CLEAR restore!
    from staging_api.dispatcher import Dispatcher

    d = Dispatcher()
    sent_actions = []

    def capture_publish(topic, payload, **kwargs):
        body = json.loads(payload)
        sent_actions.append((topic, body.get("action"), body.get("restore_mode")))
        return SimpleNamespace(wait_for_publish=lambda timeout: None, is_published=lambda: True)

    d.client = SimpleNamespace(publish=capture_publish, ack=lambda mid, qos: None)
    d.connected.set()
    d.tick()
    assert any(act == "EMERGENCY_OVERRIDE" and t.endswith("/emergency") for t, act, _ in sent_actions)

    # Simulate TTL reaching deadline (shift both activated_at and expires_at to satisfy CHECK expires_at > activated_at)
    db.execute(
        "UPDATE lighting.emergency_broadcasts SET activated_at = clock_timestamp() - interval '10 seconds', "
        "expires_at = clock_timestamp() - interval '1 second' WHERE broadcast_id = %s",
        (bid,),
    )
    d.tick()

    emg_after = client.get(f"/api/v1/emergency/broadcasts/{bid}", headers=_headers(users["OPERATOR"]["token"])).json()
    assert emg_after["status"] == "expired" and emg_after["remainingTtlSeconds"] == 0
    assert any(act == "EMERGENCY_CLEAR" and rm == "playlist" for _, act, rm in sent_actions)

    pb2 = client.get(f"/api/v1/led/displays/{LED_ID}/playback", headers=_headers(users["OPERATOR"]["token"])).json()
    assert pb2["overrideActive"] is False
    assert pb2["activePlaylist"]["contentId"] == c["contentId"]

    # Also test Dual-Control Layer-2 auth (distinct CONTENT_APPROVER confirms OPERATOR's challenge)
    chal2 = client.post(
        "/api/v1/emergency/broadcast/challenge",
        headers=_headers(users["OPERATOR"]["token"]),
        json={
            "title": "DUAL CONTROL DRILL",
            "message": "Verified by second approver.",
            "severity": "HIGH",
            "authorityName": "NOC Duty Manager",
            "reason": "Dual-control verification test",
            "targetIds": [LED_ID],
            "ttlSeconds": 10,
        },
    ).json()["challengeId"]
    dual = client.post(
        f"/api/v1/emergency/broadcast/{chal2}/confirm",
        headers=_headers(users["CONTENT_APPROVER"]["token"]),
        json={"confirmOverride": True},
    )
    assert dual.status_code == 202 and dual.json()["authMethod"] == "challenge_dual_control"
    cancel = client.post(
        f"/api/v1/emergency/broadcasts/{dual.json()['broadcastId']}/cancel",
        headers=_headers(users["OPERATOR"]["token"]),
        json={"reason": "Drill completed safely"},
    )
    assert cancel.status_code == 200 and cancel.json()["status"] == "cancelled"

    # Unverified MFA enrollment must NOT be accepted for Emergency 2FA until /auth/mfa/verify succeeds
    enr = client.post("/api/v1/auth/mfa/enroll", headers={"Authorization": f"Bearer {users['OPERATOR']['token']}"})
    assert enr.status_code == 200 and enr.json()["mfa_enabled"] is False
    new_secret = enr.json()["mfa_secret"]
    blocked = client.post(
        "/api/v1/emergency/broadcast",
        headers=_headers(users["OPERATOR"]["token"]),
        json={
            "title": "UNVERIFIED MFA TEST",
            "message": "Must be rejected until MFA verify completes.",
            "severity": "HIGH",
            "authorityName": "NOC",
            "reason": "Security regression check",
            "targetIds": [LED_ID],
            "ttlSeconds": 5,
            "confirmOverride": True,
            "mfaCode": totp_code(new_secret),
        },
    )
    assert blocked.status_code == 403
    ver = client.post(
        "/api/v1/auth/mfa/verify",
        headers={"Authorization": f"Bearer {users['OPERATOR']['token']}"},
        json={"mfa_code": totp_code(new_secret)},
    )
    assert ver.status_code == 200 and ver.json()["mfa_enabled"] is True


def test_openapi_dimming_e2e_and_tamper_evident_audit_log(client, db):
    users = _provision_rbac_users(client)

    # OpenAPI 3.0.3 Dimming POST -> MQTT publish -> ACK -> measured telemetry -> verified
    idem = str(uuid4())
    dim = client.post(
        "/api/v1/controls/lighting/dim",
        headers=_headers(users["OPERATOR"]["token"], **{"Idempotency-Key": idem}),
        json={"asset_id": LIGHT_ID, "brightness_pct": 80, "priority": "operator", "expires_in_seconds": 60},
    )
    assert dim.status_code == 202, dim.text
    cid = dim.json()["command_id"]
    assert dim.json()["command_status"] == "pending"
    # Idempotency conflict check
    assert client.post(
        "/api/v1/controls/lighting/dim",
        headers=_headers(users["OPERATOR"]["token"], **{"Idempotency-Key": idem}),
        json={"asset_id": LIGHT_ID, "brightness_pct": 40, "priority": "operator", "expires_in_seconds": 60},
    ).status_code == 409

    # Mark sent and ingest matching synced measured telemetry -> Dispatcher verifies physical readback
    db.execute("UPDATE lighting.staging_commands SET state='sent', sent_at=clock_timestamp()-interval '1 second' WHERE command_id=%s", (cid,))
    p = native()
    p["metrics"]["dimming_pct"] = {"value": 80, "unit": "%", "quality": "measured"}
    store(db).save_batch([Delivery(topic_for("lighting"), encode(p))])
    from staging_api.dispatcher import Dispatcher

    Dispatcher().tick()

    cmd_status = client.get(f"/api/v1/controls/lighting/commands/{cid}", headers=_headers(users["OPERATOR"]["token"]))
    assert cmd_status.status_code == 200
    assert cmd_status.json()["status"] == "verified"
    assert cmd_status.json()["result"]["observed_value"] == {"kind": "dimming_pct", "value": 80}

    # /auth/me returns tenant_id, site_ids, scopes for FE header bootstrapping
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {users['OPERATOR']['token']}"}).json()
    assert me["tenant_id"] == TENANT_ID and SITE_ID in me["site_ids"] and len(me["scopes"]) >= 1

    # Operations telemetry series endpoint used by Frontend Energy charts
    series_res = client.get(
        "/api/v1/analytics/telemetry/operations-series",
        headers=_headers(users["OPERATOR"]["token"]),
        params={
            "tenant_id": TENANT_ID,
            "site_id": SITE_ID,
            "start_time": (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(),
            "end_time": (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat(),
            "bucket_s": 300,
        },
    )
    assert series_res.status_code == 200, series_res.text
    assert len(series_res.json()["items"]) >= 1

    # SEC 04: Tamper-evident append-only audit log with full requestedBy/approvedBy/executedBy/finalState
    verify = client.get("/api/v1/audit-events/verify", headers={"Authorization": f"Bearer {users['AUDITOR']['token']}", "X-Tenant-Id": TENANT_ID})
    assert verify.status_code == 200 and verify.json()["valid"] is True
    events = client.get("/api/v1/audit-events?category=control", headers={"Authorization": f"Bearer {users['AUDITOR']['token']}", "X-Tenant-Id": TENANT_ID})
    assert events.status_code == 200 and len(events.json()) >= 2
    control_actions = {e["action"]: e for e in events.json()}
    assert "LIGHTING_DIM_REQUESTED" in control_actions
    assert "LIGHTING_DIM_VERIFIED" in control_actions
    assert control_actions["LIGHTING_DIM_VERIFIED"]["finalState"] == "verified"
    assert control_actions["LIGHTING_DIM_VERIFIED"]["requestedBy"] == users["OPERATOR"]["user_id"]
    assert control_actions["LIGHTING_DIM_VERIFIED"]["executedBy"] == users["OPERATOR"]["user_id"]

    # Database trigger MUST reject UPDATE and DELETE on lighting.audit_events (TC-12)
    with pytest.raises(psycopg.Error):
        db.execute("DELETE FROM lighting.audit_events")
    with pytest.raises(psycopg.Error):
        db.execute("UPDATE lighting.audit_events SET reason = 'tampered'")
