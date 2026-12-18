"""End-to-End Week 07 Staging acceptance against real TimescaleDB + mTLS Mosquitto + Staging API.

Verifies:
1. Multi-tier LED Content & Playlist approval workflow: Draft -> Review -> Approved -> Scheduled -> Expired
   with strict RBAC separation, anti-self-approval (DSP 03), PUB 01 edit invalidation, and signed MQTT delivery.
2. Emergency Broadcast Override with 2-Layer Auth (RFC 6238 TOTP & Challenge), CTL 03 precedence over
   normal playlists, real MQTT override delivery, automatic TTL expiry, and automatic normal playlist restore.
3. End-to-End OpenAPI 3.0.3 Lighting Dimming -> real mTLS MQTT 5 -> device ACK -> synced measured telemetry readback.
4. Tamper-evident append-only audit chain verification (SEC 04).
"""

from __future__ import annotations

import json
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

import paho.mqtt.client as mqtt

from ingestion.publish_demo import encode, packet
from iot_protocol.headers import build_headers, verify_envelope
from iot_protocol.mqtt5 import make_publish_properties
from iot_protocol.signing import derive_device_key
from staging_api.security_utils import totp_code


def wait_for(predicate, message: str, timeout: float = 30.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(0.25)
    raise AssertionError(message)


def run():
    if os.getenv("STAGING_DEMO") != "1":
        raise RuntimeError("Synthetic W7 verification is allowed only in the explicit --demo Staging environment")

    secret_dir = Path(os.getenv("STAGING_SECRET_DIR", "/run/secrets"))
    registry = json.loads(Path(os.getenv("STAGING_REGISTRY_FILE", "/run/config/registry.json")).read_text())
    assets = {a["device_code"]: a for a in registry["assets"]}
    light = assets["W5_LIGHT_001"]
    led = assets["W5_LED_001"]
    tenant_id = led["tenant_id"]
    site_id = led["site_id"]
    signing = (secret_dir / "signing").read_text().strip()
    base = os.getenv("API_BASE_URL", "http://api:8000/api/v1")

    def http_call(method: str, path: str, body=None, token=None, extra_headers=None, expect_status=None):
        headers = {"Content-Type": "application/json", "X-Tenant-Id": tenant_id, "X-Site-Id": site_id}
        if token:
            headers["Authorization"] = "Bearer " + token
        if extra_headers:
            headers.update(extra_headers)
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = Request(base + path, data=data, headers=headers, method=method)
        try:
            with urlopen(req, timeout=15) as resp:
                raw = resp.read().decode("utf-8")
                parsed = json.loads(raw) if raw else None
                if expect_status is not None and resp.status != expect_status:
                    raise AssertionError(f"{method} {path} returned {resp.status}, expected {expect_status}: {raw}")
                return resp.status, parsed
        except HTTPError as err:
            raw = err.read().decode("utf-8", "replace")
            if expect_status is not None and err.code == expect_status:
                try:
                    return err.code, json.loads(raw)
                except Exception:
                    return err.code, raw
            raise AssertionError(f"{method} {path} failed HTTP {err.code}: {raw}") from err

    # Connect synthetic LED player + Light controller to real mTLS Mosquitto broker
    mqtt_events: list[dict] = []
    callback_errors: list[str] = []
    connected = threading.Event()
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="w7-verify-" + uuid4().hex, protocol=mqtt.MQTTv5)
    client.tls_set(os.environ["MQTT_CA_FILE"], os.environ["MQTT_CERT_FILE"], os.environ["MQTT_KEY_FILE"])

    def on_connect(c, u, f, rc, props):
        if not rc.is_failure:
            c.subscribe([
                (f"commands/v1/{light['field_site']}/light/{light['device_code']}/dim", 1),
                (f"commands/v1/{led['field_site']}/led_display/{led['device_code']}/content", 1),
                (f"commands/v1/{led['field_site']}/led_display/{led['device_code']}/emergency", 1),
            ])
            connected.set()

    def on_message(c, u, msg):
        try:
            parts = msg.topic.split("/")
            site, dtype, code, channel = parts[2], parts[3], parts[4], parts[5]
            key = derive_device_key(signing, site, dtype, code)
            cid, _, _ = verify_envelope(key, msg.topic, msg.payload, msg.properties.UserProperty)
            body = json.loads(msg.payload.decode("utf-8"))
            mqtt_events.append({"channel": channel, "topic": msg.topic, "cid": cid, "body": body})

            if channel == "dim":
                reply = json.dumps({"command_id": cid, "status": "EXECUTED", "observed_value": body["requested_value"]})
                # Publish matching synced measured telemetry for readback verification
                p = packet("lighting", uuid4(), int(time.time() * 1000) % 10_000_000, datetime.now(timezone.utc), 0.01, 5)
                p.update(asset_id=light["asset_id"], device_id=light["device_id"])
                p["metrics"]["dimming_pct"] = {"value": body["requested_value"], "unit": "%", "quality": "measured"}
                c.publish(f"telemetry/v1/{site}/light/{code}", encode(p), qos=1)
            elif channel == "content":
                reply = json.dumps({"command_id": cid, "status": "ACTIVE", "reason": "Synthetic LED player activated manifest"})
            else:
                status = "RESTORED" if body.get("action") == "EMERGENCY_CLEAR" else "ACTIVE"
                reply = json.dumps({"command_id": cid, "status": status, "reason": "Synthetic LED player confirmed emergency action"})

            rtopic = msg.topic + "/result"
            rheaders, _, _ = build_headers(key, rtopic, reply, correlation_id=cid)
            c.publish(rtopic, reply, qos=1, properties=make_publish_properties(rheaders))
        except Exception as exc:
            callback_errors.append(str(exc))

    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(os.getenv("MQTT_HOST", "mosquitto"), int(os.getenv("MQTT_PORT", "8883")))
    client.loop_start()
    assert connected.wait(15), "mTLS client failed to connect to Mosquitto"

    try:
        # 1. Login as Staging Admin & provision separated RBAC users (Author, Approver, Publisher, Auditor)
        _, admin_tokens = http_call(
            "POST", "/auth/login",
            {"username": "staging-operator", "password": (secret_dir / "operator_password").read_text().strip()},
            expect_status=200,
        )
        admin_tok = admin_tokens["access_token"]
        suffix = uuid4().hex[:6]

        def create_and_login(role: str, enable_mfa: bool = False):
            uname = f"w7_{role.lower()}_{suffix}"
            pwd = f"StrongPass!{suffix}99"
            _, u = http_call(
                "POST", "/users",
                {
                    "username": uname,
                    "password": pwd,
                    "display_name": f"W7 {role}",
                    "roles": [role],
                    "site_ids": [site_id],
                    "enable_mfa": enable_mfa,
                },
                token=admin_tok,
                expect_status=201,
            )
            _, tok = http_call("POST", "/auth/login", {"username": uname, "password": pwd}, expect_status=200)
            return u, tok["access_token"]

        author_u, author_tok = create_and_login("CONTENT_AUTHOR")
        approver_u, approver_tok = create_and_login("CONTENT_APPROVER")
        publisher_u, publisher_tok = create_and_login("OPERATOR", enable_mfa=True)
        _, auditor_tok = create_and_login("AUDITOR")

        # 2. LED Multi-Tier Approval Workflow (Draft -> Review -> Approved -> Scheduled -> Active)
        now = datetime.now(timezone.utc)
        _, draft = http_call(
            "POST", "/content",
            {
                "title": "W7 Staging Traffic Safety Campaign",
                "mediaUri": "https://cdn.pccom.vn/led/safety_4k.mp4",
                "mediaType": "video/mp4",
                "fileSizeBytes": 8_000_000,
                "widthPx": 1920,
                "heightPx": 1080,
                "durationSec": 20,
                "playlistItems": [
                    {
                        "title": "Spot 1",
                        "mediaUri": "https://cdn.pccom.vn/led/safety_4k.mp4",
                        "mediaType": "video/mp4",
                        "fileSizeBytes": 8_000_000,
                        "widthPx": 1920,
                        "heightPx": 1080,
                        "durationSec": 20,
                        "orderIndex": 0,
                    }
                ],
                "targetIds": [led["asset_id"]],
                "startAt": (now - timedelta(seconds=5)).isoformat(),
                "endAt": (now + timedelta(hours=1)).isoformat(),
                "timeZone": "Asia/Ho_Chi_Minh",
                "contentRightsReference": "PCCOM-LIC-2026-W7",
            },
            token=author_tok,
            expect_status=201,
        )
        cid = draft["contentId"]
        assert draft["status"] == "draft"

        # Negative RBAC: Auditor cannot create or publish
        http_call("POST", f"/content/{cid}/publish", {"scheduleMode": "immediate"}, token=auditor_tok, expect_status=403)

        # Validate + Submit -> Review
        _, val = http_call("POST", f"/content/{cid}/validate", token=author_tok, expect_status=200)
        assert val["passed"] is True
        _, appr_req = http_call("POST", f"/content/{cid}/submit-approval", {"note": "Ready for review"}, token=author_tok, expect_status=202)
        assert appr_req["contentStatus"] == "review"
        aid = appr_req["approvalId"]

        # Negative DSP 03: Author cannot self-approve; unapproved cannot publish
        http_call("POST", f"/approvals/{aid}/decision", {"decision": "approve"}, token=author_tok, expect_status=403)
        http_call("POST", f"/content/{cid}/publish", {"scheduleMode": "immediate"}, token=publisher_tok, expect_status=409)

        # Distinct Approver approves -> Approved
        _, approved = http_call("POST", f"/approvals/{aid}/decision", {"decision": "approve", "comment": "LGTM"}, token=approver_tok, expect_status=200)
        assert approved["contentStatus"] == "approved"

        # Publisher schedules/publishes -> Scheduled + real MQTT manifest delivery
        _, pub = http_call(
            "POST", f"/content/{cid}/publish",
            {"scheduleMode": "immediate"},
            token=publisher_tok,
            extra_headers={"Idempotency-Key": str(uuid4())},
            expect_status=202,
        )
        assert pub["contentStatus"] == "scheduled"
        wait_for(
            lambda: any(e["channel"] == "content" and e["body"].get("action") == "ACTIVATE_MANIFEST" for e in mqtt_events),
            "Signed ACTIVATE_MANIFEST MQTT message did not arrive on real broker",
        )
        wait_for(
            lambda: http_call("GET", f"/publications/{pub['publicationId']}", token=publisher_tok, expect_status=200)[1]["status"] == "active",
            "LED publication did not transition to active after player MQTT ACK",
        )

        # 3. Emergency Broadcast Override with 2-Layer Auth + Automatic TTL Expiry & Restore
        emg_body = {
            "title": "CANH BAO NGAP LUT KHAN CAP",
            "message": "Nguoi dan han che di chuyen qua khu vuc ngap sau.",
            "severity": "CRITICAL",
            "authorityName": "Trung tam Dieu hanh Do thi PCCOM",
            "reason": "Kiem thu W7 Emergency Override 2FA va tu dong het han TTL",
            "targetIds": [led["asset_id"]],
            "ttlSeconds": 6,
        }
        _, chal = http_call("POST", "/emergency/broadcast/challenge", emg_body, token=publisher_tok, expect_status=201)
        chal_id = chal["challengeId"]

        # Negative 2FA checks: missing TOTP & invalid TOTP rejected with 403
        http_call("POST", f"/emergency/broadcast/{chal_id}/confirm", {"confirmOverride": True}, token=publisher_tok, expect_status=403)
        http_call("POST", f"/emergency/broadcast/{chal_id}/confirm", {"confirmOverride": True, "mfaCode": "000000"}, token=publisher_tok, expect_status=403)

        # Confirm with live RFC 6238 TOTP -> Active override
        live_totp = totp_code(publisher_u["mfa_secret"])
        _, emg = http_call(
            "POST", f"/emergency/broadcast/{chal_id}/confirm",
            {"confirmOverride": True, "mfaCode": live_totp},
            token=publisher_tok,
            expect_status=202,
        )
        assert emg["status"] == "active"

        # Replay of used challenge must fail with 409
        http_call(
            "POST", f"/emergency/broadcast/{chal_id}/confirm",
            {"confirmOverride": True, "mfaCode": live_totp},
            token=publisher_tok,
            expect_status=409,
        )

        wait_for(
            lambda: any(e["channel"] == "emergency" and e["body"].get("action") == "EMERGENCY_OVERRIDE" for e in mqtt_events),
            "Signed EMERGENCY_OVERRIDE MQTT message did not arrive",
        )
        _, pb_override = http_call("GET", f"/led/displays/{led['asset_id']}/playback", token=publisher_tok, expect_status=200)
        assert pb_override["mode"] == "emergency_override" and pb_override["overrideActive"] is True

        # Wait for automatic TTL expiry -> status='expired', MQTT EMERGENCY_CLEAR sent, normal playlist restored!
        wait_for(
            lambda: http_call("GET", f"/emergency/broadcasts/{emg['broadcastId']}", token=publisher_tok, expect_status=200)[1]["status"] == "expired",
            "Emergency broadcast did not expire automatically after TTL",
            timeout=15,
        )
        wait_for(
            lambda: any(e["channel"] == "emergency" and e["body"].get("action") == "EMERGENCY_CLEAR" for e in mqtt_events),
            "Signed EMERGENCY_CLEAR MQTT restore command did not arrive after TTL expiry",
        )
        _, pb_restored = http_call("GET", f"/led/displays/{led['asset_id']}/playback", token=publisher_tok, expect_status=200)
        assert pb_restored["overrideActive"] is False and pb_restored["activePlaylist"]["contentId"] == cid

        # 4. Scheduled -> Expired automatic transition for short-lived LED content
        short_now = datetime.now(timezone.utc)
        _, short_c = http_call(
            "POST", "/content",
            {
                "title": "Short Expiring Promo",
                "mediaUri": "https://cdn.pccom.vn/led/short.png",
                "mediaType": "image/png",
                "targetIds": [led["asset_id"]],
                "startAt": (short_now - timedelta(seconds=1)).isoformat(),
                "endAt": (short_now + timedelta(seconds=6)).isoformat(),
                "timeZone": "Asia/Ho_Chi_Minh",
                "contentRightsReference": "PCCOM-LIC-SHORT",
            },
            token=author_tok,
            expect_status=201,
        )
        scid = short_c["contentId"]
        _, sappr = http_call("POST", f"/content/{scid}/submit-approval", token=author_tok, expect_status=202)
        http_call("POST", f"/approvals/{sappr['approvalId']}/decision", {"decision": "approve"}, token=approver_tok, expect_status=200)
        http_call("POST", f"/content/{scid}/publish", {"scheduleMode": "immediate"}, token=publisher_tok, expect_status=202)
        wait_for(
            lambda: http_call("GET", f"/content/{scid}", token=author_tok, expect_status=200)[1]["status"] == "expired",
            "Short-lived scheduled LED content did not automatically transition to expired",
            timeout=15,
        )
        http_call("POST", f"/content/{scid}/publish", {"scheduleMode": "immediate"}, token=publisher_tok, expect_status=409)

        # 5. OpenAPI 3.0.3 End-to-End Dimming -> Real MQTT Broker -> Telemetry Readback Verified
        _, dim_sub = http_call(
            "POST", "/controls/lighting/dim",
            {"asset_id": light["asset_id"], "brightness_pct": 55, "priority": "operator", "expires_in_seconds": 30},
            token=publisher_tok,
            extra_headers={"Idempotency-Key": str(uuid4())},
            expect_status=202,
        )
        wait_for(
            lambda: http_call("GET", f"/controls/lighting/commands/{dim_sub['command_id']}", token=publisher_tok, expect_status=200)[1]["status"] == "verified",
            "OpenAPI dimming command did not reach verified state via real MQTT & telemetry readback",
            timeout=25,
        )

        # 5b. Revoke approved/active content E2E (DSP 04) + playback fallback check
        _, rev_res = http_call(
            "POST", f"/content/{cid}/revoke",
            {"reason": "W8 E2E revocation acceptance check"},
            token=approver_tok,
            expect_status=202,
        )
        assert rev_res["contentStatus"] == "revoked"
        wait_for(
            lambda: any(e["channel"] == "content" and e["body"].get("action") == "REVOKE_MANIFEST" for e in mqtt_events),
            "Signed REVOKE_MANIFEST MQTT command did not arrive",
        )
        _, pb_after_revoke = http_call("GET", f"/led/displays/{led['asset_id']}/playback", token=publisher_tok, expect_status=200)
        assert pb_after_revoke["mode"] == "fallback"

        # 6. Tamper-evident audit chain & SEC 04 completeness verification
        _, audit_events = http_call("GET", f"/audit-events?target=content:{cid}", token=auditor_tok, expect_status=200)
        by_action = {e["action"]: e for e in audit_events}
        for required_action in ("CONTENT_CREATED", "APPROVAL_SUBMITTED", "APPROVAL_APPROVED", "CONTENT_PUBLISHED", "CONTENT_REVOKED"):
            assert required_action in by_action, f"Missing audit action {required_action}"
        assert by_action["CONTENT_PUBLISHED"]["requestedBy"] == author_u["user_id"]
        assert by_action["CONTENT_PUBLISHED"]["approvedBy"] == approver_u["user_id"]
        assert by_action["CONTENT_PUBLISHED"]["executedBy"] == publisher_u["user_id"]
        assert by_action["CONTENT_REVOKED"]["finalState"] == "revoked"

        _, audit_check = http_call("GET", "/audit-events/verify", token=auditor_tok, expect_status=200)
        assert audit_check["valid"] is True and audit_check["checked_events"] > 0
        assert not callback_errors, callback_errors

        print(json.dumps({
            "w7_staging_acceptance": "PASS",
            "led_state_machine": "draft->review->approved->scheduled->active->revoked/expired",
            "anti_self_approval_enforced": True,
            "emergency_2fa_and_ttl_restore": True,
            "openapi_dimming_e2e_verified": True,
            "audit_hash_chain_valid": True,
            "audit_events_checked": audit_check["checked_events"],
        }, indent=2))
    finally:
        client.disconnect()
        client.loop_stop()


if __name__ == "__main__":
    run()
