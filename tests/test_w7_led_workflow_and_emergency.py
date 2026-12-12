"""Offline unit and contract tests for Week 07 LED Workflow, Emergency 2FA/TTL, and E2E Dimming.

Designed to run cleanly under `python -m unittest discover -s tests` (GitHub Actions CI
using `requirements-dev.txt`) with zero external database, broker, or extra dependencies.
"""

from __future__ import annotations

import base64
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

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

from iot_protocol.headers import verify_envelope
from iot_protocol.northbound_payload import derive_gateway_key, parse_envelope
from iot_protocol.signing import SignatureError, derive_device_key
from iot_protocol.topics import (
    TopicError,
    command_led_content_result_topic,
    command_led_content_result_wildcard,
    command_led_content_topic,
    command_led_emergency_result_topic,
    command_led_emergency_result_wildcard,
    command_led_emergency_topic,
    parse_topic,
)
from staging_api.domain import (
    EmergencyBroadcastPayload,
    OpenApiLightingDimRequest,
    build_dim_command_packet,
    build_led_command_packet,
    can_transition_content,
    evaluate_content_validation,
    resolve_playback_precedence,
)
from staging_api.security_utils import (
    ROLE_CATALOG,
    VALID_ROLES,
    build_otpauth_uri,
    compute_content_hash,
    compute_manifest_digest,
    generate_totp_secret,
    hash_password,
    sign_manifest,
    totp_code,
    validate_iana_timezone,
    verify_manifest_signature,
    verify_password,
    verify_totp,
)


class CryptoAndTotpMfaTests(unittest.TestCase):
    """RFC 6238 TOTP MFA, PBKDF2 password hashing, and PUB 01 manifest integrity."""

    def test_totp_matches_rfc6238_sha1_vector(self) -> None:
        # RFC 6238 Appendix B test secret ASCII "12345678901234567890"
        secret_b32 = base64.b32encode(b"12345678901234567890").decode("ascii")
        # At T=59s (step 1), 8-digit vector is 94287082 -> 6-digit is 287082
        self.assertEqual(totp_code(secret_b32, for_time=59, step=30, digits=6), "287082")
        self.assertTrue(verify_totp(secret_b32, "287082", window=0, for_time=59))
        self.assertTrue(verify_totp(secret_b32, "287082", window=1, for_time=89))
        self.assertFalse(verify_totp(secret_b32, "000000", window=1, for_time=59))
        self.assertFalse(verify_totp(secret_b32, "287082", window=0, for_time=120))
        self.assertFalse(verify_totp(None, "287082"))
        self.assertFalse(verify_totp(secret_b32, "12345"))

    def test_totp_secret_and_otpauth_uri(self) -> None:
        sec = generate_totp_secret()
        code = totp_code(sec)
        self.assertEqual(len(code), 6)
        self.assertTrue(code.isdigit())
        self.assertTrue(verify_totp(sec, code))
        uri = build_otpauth_uri(sec, "operator1")
        self.assertTrue(uri.startswith("otpauth://totp/PCCOM-Staging%3Aoperator1?"))
        self.assertIn(f"secret={sec}", uri)

    def test_pbkdf2_password_hash_and_verify(self) -> None:
        hashed = hash_password("SuperSecret!2026")
        self.assertTrue(hashed.startswith("pbkdf2_sha256$"))
        self.assertTrue(verify_password("SuperSecret!2026", hashed))
        self.assertFalse(verify_password("WrongPassword!2026", hashed))
        self.assertFalse(verify_password("SuperSecret!2026", "not-a-hash"))

    def test_pub01_manifest_digest_invalidates_on_any_material_change(self) -> None:
        base_hash = compute_content_hash("https://cdn.pccom.vn/a.mp4", "video/mp4", 1000, 1920, 1080, 15, [])
        base_kwargs = dict(
            content_hash=base_hash,
            version=1,
            target_ids=["55555555-5555-4555-8555-555555555555"],
            start_at="2026-12-10T10:00:00+00:00",
            end_at="2026-12-10T18:00:00+00:00",
            time_zone="Asia/Ho_Chi_Minh",
            brightness_policy_id="default-outdoor-cap",
            fallback_policy_id="default-safe-fallback",
        )
        d0 = compute_manifest_digest(**base_kwargs)
        mutations = [
            {"version": 2},
            {"target_ids": ["55555555-5555-4555-8555-555555555555", "66666666-6666-4666-8666-666666666666"]},
            {"end_at": "2026-12-10T19:00:00+00:00"},
            {"time_zone": "UTC"},
            {"brightness_policy_id": "night-cap"},
            {"fallback_policy_id": "blank"},
            {"content_hash": compute_content_hash("https://cdn.pccom.vn/b.mp4", "video/mp4", 1000, 1920, 1080, 15, [])},
        ]
        for change in mutations:
            with self.subTest(change=change):
                mutated = {**base_kwargs, **change}
                self.assertNotEqual(compute_manifest_digest(**mutated), d0)

    def test_manifest_hmac_signature_detects_tampering(self) -> None:
        manifest = {"manifest_id": str(uuid4()), "version": 1, "content_hash": "a" * 64}
        sig = sign_manifest("signing-secret-1", manifest)
        self.assertEqual(len(sig), 64)
        self.assertTrue(verify_manifest_signature("signing-secret-1", manifest, sig))
        self.assertFalse(verify_manifest_signature("wrong-secret", manifest, sig))
        tampered = {**manifest, "version": 2}
        self.assertFalse(verify_manifest_signature("signing-secret-1", tampered, sig))

    def test_iana_timezone_validation(self) -> None:
        self.assertEqual(validate_iana_timezone("Asia/Ho_Chi_Minh"), "Asia/Ho_Chi_Minh")
        self.assertEqual(validate_iana_timezone("UTC"), "UTC")
        with self.assertRaises(ValueError):
            validate_iana_timezone("Invalid/Zone_Name")

    def test_rbac_role_catalog_contains_six_separated_roles(self) -> None:
        self.assertEqual(
            VALID_ROLES,
            {"ADMIN", "OPERATOR", "CONTENT_AUTHOR", "CONTENT_APPROVER", "CONTENT_PUBLISHER", "AUDITOR"},
        )
        by_name = {r["name"]: set(r["permissions"]) for r in ROLE_CATALOG}
        self.assertNotIn("approval:decide", by_name["CONTENT_AUTHOR"])
        self.assertNotIn("publication:create", by_name["CONTENT_AUTHOR"])
        self.assertNotIn("content:create", by_name["CONTENT_APPROVER"])
        self.assertNotIn("content:create", by_name["AUDITOR"])
        self.assertNotIn("emergency:broadcast", by_name["AUDITOR"])
        self.assertIn("emergency:broadcast", by_name["OPERATOR"])


class StateMachineAndPrecedenceTests(unittest.TestCase):
    """LED multi-tier state machine transitions, DSP 02 validation, and CTL 03 emergency override precedence."""

    def test_state_machine_transitions_enforce_multitier_pipeline_and_no_reactivation(self) -> None:
        # Allowed forward progression: Draft -> Review -> Approved -> Scheduled -> Active -> Expired
        self.assertTrue(can_transition_content("draft", "review"))
        self.assertTrue(can_transition_content("review", "approved"))
        self.assertTrue(can_transition_content("review", "draft"))  # reject
        self.assertTrue(can_transition_content("approved", "scheduled"))
        self.assertTrue(can_transition_content("approved", "draft"))  # PUB 01 edit invalidation
        self.assertTrue(can_transition_content("scheduled", "active"))
        self.assertTrue(can_transition_content("scheduled", "expired"))
        self.assertTrue(can_transition_content("active", "expired"))
        self.assertTrue(can_transition_content("scheduled", "revoked"))

        # Forbidden shortcuts & Annex C no-reactivation of expired/revoked content
        self.assertFalse(can_transition_content("draft", "approved"))
        self.assertFalse(can_transition_content("draft", "scheduled"))
        self.assertFalse(can_transition_content("review", "scheduled"))
        self.assertFalse(can_transition_content("expired", "draft"))
        self.assertFalse(can_transition_content("expired", "approved"))
        self.assertFalse(can_transition_content("expired", "scheduled"))
        self.assertFalse(can_transition_content("revoked", "scheduled"))

    def test_ctl03_playback_precedence_emergency_overrides_and_restores_after_ttl(self) -> None:
        now = datetime.now(timezone.utc)
        playlist = {
            "content_id": str(uuid4()),
            "requested_start_at": now - timedelta(minutes=5),
            "expires_at": now + timedelta(hours=1),
        }
        active_emergency = {
            "broadcast_id": str(uuid4()),
            "status": "active",
            "expires_at": now + timedelta(seconds=10),
        }
        # 1. Active emergency overrides normal playlist
        r1 = resolve_playback_precedence(active_emergency=active_emergency, normal_playlist=playlist, now=now)
        self.assertEqual(r1["mode"], "emergency_override")
        self.assertTrue(r1["overrideActive"])
        self.assertEqual(r1["preemptedPlaylist"], playlist)
        self.assertGreaterEqual(r1["remainingTtlSeconds"], 9)

        # 2. Once TTL expires (now + 11s), playback automatically returns to normal playlist
        r2 = resolve_playback_precedence(
            active_emergency=active_emergency,
            normal_playlist=playlist,
            now=now + timedelta(seconds=11),
        )
        self.assertEqual(r2["mode"], "active_playlist")
        self.assertFalse(r2["overrideActive"])
        self.assertEqual(r2["activePlaylist"], playlist)

        # 3. Once normal playlist also expires, display switches to safe fallback (never stale content)
        r3 = resolve_playback_precedence(
            active_emergency=active_emergency,
            normal_playlist=playlist,
            now=now + timedelta(hours=2),
        )
        self.assertEqual(r3["mode"], "fallback")
        self.assertFalse(r3["overrideActive"])
        self.assertIsNone(r3["activePlaylist"])

    def test_content_validation_blocks_bad_codec_resolution_size_rights_and_malware(self) -> None:
        now = datetime.now(timezone.utc)
        led_id = str(uuid4())
        base_content = {
            "media_uri": "https://cdn.pccom.vn/ok.mp4",
            "media_type": "video/mp4",
            "file_size_bytes": 5_000_000,
            "width_px": 1920,
            "height_px": 1080,
            "playlist_items": [],
            "target_ids": [led_id],
            "start_at": now,
            "end_at": now + timedelta(hours=1),
            "time_zone": "Asia/Ho_Chi_Minh",
            "content_rights_reference": "LIC-2026-01",
            "malware_scan_status": "clean",
        }
        ok = evaluate_content_validation(base_content, {led_id}, now)
        self.assertTrue(ok["passed"])

        bad_cases = [
            ("codec_format", {"media_type": "application/x-msdownload"}),
            ("resolution_limit", {"width_px": 7680, "height_px": 4320}),
            ("file_size_limit", {"file_size_bytes": 200 * 1024 * 1024}),
            ("content_rights", {"content_rights_reference": ""}),
            ("malware_scan", {"media_uri": "https://cdn.pccom.vn/eicar_test.mp4"}),
            ("schedule_window", {"end_at": now - timedelta(seconds=10)}),
            ("target_displays", {"target_ids": [str(uuid4())]}),
        ]
        for expected_check, override in bad_cases:
            with self.subTest(expected_check=expected_check):
                res = evaluate_content_validation({**base_content, **override}, {led_id}, now)
                self.assertFalse(res["passed"])
                failed = {c["name"] for c in res["checks"] if not c["passed"]}
                self.assertIn(expected_check, failed)


class LedMqttTopicsAndPacketTests(unittest.TestCase):
    """MQTT 5 LED content/emergency topics, HMAC signatures, and TTL MessageExpiryInterval."""

    def test_led_topic_builders_parsers_and_wildcards(self) -> None:
        c_topic = command_led_content_topic("SITE_01", "DSP_LED_001")
        cr_topic = command_led_content_result_topic("SITE_01", "DSP_LED_001")
        e_topic = command_led_emergency_topic("SITE_01", "DSP_LED_001")
        er_topic = command_led_emergency_result_topic("SITE_01", "DSP_LED_001")

        self.assertEqual(c_topic, "commands/v1/SITE_01/led_display/DSP_LED_001/content")
        self.assertEqual(cr_topic, "commands/v1/SITE_01/led_display/DSP_LED_001/content/result")
        self.assertEqual(e_topic, "commands/v1/SITE_01/led_display/DSP_LED_001/emergency")
        self.assertEqual(er_topic, "commands/v1/SITE_01/led_display/DSP_LED_001/emergency/result")

        self.assertEqual(parse_topic(c_topic).category, "led_content_command")
        self.assertEqual(parse_topic(cr_topic).category, "led_content_result")
        self.assertEqual(parse_topic(e_topic).category, "led_emergency_command")
        self.assertEqual(parse_topic(er_topic).category, "led_emergency_result")

        with self.assertRaises(TopicError):
            parse_topic("commands/v1/SITE_01/light/LGT_001/emergency")
        with self.assertRaises(TopicError):
            parse_topic("commands/v1/SITE_01/light/LGT_001/content")

        self.assertNotIn("#", command_led_content_result_wildcard())
        self.assertNotIn("#", command_led_emergency_result_wildcard())

    def test_signed_led_emergency_and_content_mqtt_packets(self) -> None:
        signing_secret = "unit-test-signing-secret"
        now = datetime.now(timezone.utc)
        cid = uuid4()
        emg_row = {
            "command_id": cid,
            "command_type": "emergency_override",
            "priority": "emergency",
            "payload": {"action": "EMERGENCY_OVERRIDE", "title": "FLOOD ALERT", "ttl_seconds": 30},
            "expires_at": now + timedelta(seconds=30),
            "field_site": "W5_DEMO",
            "device_type": "led_display",
            "device_code": "W5_LED_001",
            "command_mode": "southbound",
            "tenant_code": "t1",
            "cloud_site": "s01",
            "gateway_code": "gw-001",
        }
        topic, encoded, props = build_led_command_packet(emg_row, signing_secret)
        self.assertEqual(topic, "commands/v1/W5_DEMO/led_display/W5_LED_001/emergency")
        self.assertEqual(props.ResponseTopic, "commands/v1/W5_DEMO/led_display/W5_LED_001/emergency/result")
        self.assertLessEqual(props.MessageExpiryInterval, 30)
        self.assertGreaterEqual(props.MessageExpiryInterval, 25)
        self.assertEqual(props.CorrelationData, str(cid).encode())

        dev_key = derive_device_key(signing_secret, "W5_DEMO", "led_display", "W5_LED_001")
        verified_cid, _, _ = verify_envelope(dev_key, topic, encoded, props.UserProperty)
        self.assertEqual(verified_cid, str(cid))

        wrong_key = derive_device_key(signing_secret, "W5_DEMO", "led_display", "W5_LED_999")
        with self.assertRaises(SignatureError):
            verify_envelope(wrong_key, topic, encoded, props.UserProperty)

        # Content manifest packet routes to /content
        ccid = uuid4()
        content_row = {
            **emg_row,
            "command_id": ccid,
            "command_type": "activate_manifest",
            "priority": "schedule",
            "payload": {"action": "ACTIVATE_MANIFEST", "manifest_id": str(uuid4())},
        }
        c_topic, c_enc, c_props = build_led_command_packet(content_row, signing_secret)
        self.assertEqual(c_topic, "commands/v1/W5_DEMO/led_display/W5_LED_001/content")
        self.assertEqual(c_props.ResponseTopic, "commands/v1/W5_DEMO/led_display/W5_LED_001/content/result")
        vc, _, _ = verify_envelope(dev_key, c_topic, c_enc, c_props.UserProperty)
        self.assertEqual(vc, str(ccid))

        # Northbound dimming command uses aligned `/cmd` topic and gateway HMAC key
        nb_cid = uuid4()
        dim_row = {
            "command_id": nb_cid,
            "user_id": uuid4(),
            "brightness": 75,
            "priority": "operator",
            "approval_ref": None,
            "policy_version": "v1.0",
            "expires_at": now + timedelta(seconds=60),
            "field_site": "W5_DEMO",
            "device_type": "light",
            "device_code": "W5_LIGHT_001",
            "command_mode": "northbound",
            "tenant_code": "t1",
            "cloud_site": "s01",
            "gateway_code": "gw-001",
        }
        nb_topic, nb_encoded, nb_props = build_dim_command_packet(dim_row, signing_secret)
        self.assertEqual(nb_topic, "pccom/v1/t1/s01/gw-001/cmd")
        self.assertEqual(nb_props.ResponseTopic, "pccom/v1/t1/s01/gw-001/ack")
        gw_key = derive_gateway_key(signing_secret, "t1", "s01", "gw-001")
        v_nb, _, _ = verify_envelope(gw_key, nb_topic, nb_encoded, nb_props.UserProperty)
        self.assertEqual(v_nb, str(nb_cid))
        env = parse_envelope(nb_encoded)
        self.assertEqual(env["data"]["requested_value"], 75)


class SchemaValidationAndOpenApiParityTests(unittest.TestCase):
    """Pydantic request contracts, OpenAPI 3.0.3 YAML validity, and Staging W7 ACLs."""

    def test_dimming_request_validates_bounds_and_approval_ref(self) -> None:
        aid = uuid4()
        req1 = OpenApiLightingDimRequest(asset_id=aid, brightness_pct=60)
        self.assertEqual(req1.target_brightness, 60)
        req2 = OpenApiLightingDimRequest(asset_id=aid, brightness=40)
        self.assertEqual(req2.target_brightness, 40)

        with self.assertRaises(ValueError):
            OpenApiLightingDimRequest(asset_id=aid)
        with self.assertRaises(ValueError):
            OpenApiLightingDimRequest(asset_id=aid, brightness_pct=101)
        with self.assertRaises(ValueError):
            OpenApiLightingDimRequest(asset_id=aid, brightness=-1)
        with self.assertRaises(ValueError):
            OpenApiLightingDimRequest(asset_id=aid, brightness_pct=100, priority="emergency")
        ok_emg = OpenApiLightingDimRequest(
            asset_id=aid, brightness_pct=100, priority="emergency", approval_ref=uuid4()
        )
        self.assertEqual(ok_emg.priority, "emergency")

    def test_emergency_payload_enforces_ttl_bounds(self) -> None:
        aid = uuid4()
        with self.assertRaises(ValueError):
            EmergencyBroadcastPayload(
                title="Test", message="Body", authorityName="NOC", reason="Too short TTL",
                targetIds=[aid], ttlSeconds=4,
            )
        with self.assertRaises(ValueError):
            EmergencyBroadcastPayload(
                title="Test", message="Body", authorityName="NOC", reason="Too long TTL",
                targetIds=[aid], ttlSeconds=86401,
            )

    def test_openapi_303_spec_covers_all_w7_endpoints_and_states(self) -> None:
        spec_path = REPO_ROOT / "docs" / "backend" / "SCRUM-19" / "CoreAPIOpenAPI_3.0.3.yaml"
        raw = spec_path.read_text(encoding="utf-8")
        required_paths = {
            "/api/v1/auth/login",
            "/api/v1/auth/mfa/enroll",
            "/api/v1/auth/mfa/verify",
            "/api/v1/assets",
            "/api/v1/controls/lighting/dim",
            "/api/v1/controls/lighting/commands/{commandId}",
            "/api/v1/content",
            "/api/v1/content/{contentId}",
            "/api/v1/content/{contentId}/validate",
            "/api/v1/content/{contentId}/submit-approval",
            "/api/v1/approvals",
            "/api/v1/approvals/{approvalId}/decision",
            "/api/v1/content/{contentId}/publish",
            "/api/v1/content/{contentId}/revoke",
            "/api/v1/publications/{publicationId}",
            "/api/v1/led/displays/{assetId}/playback",
            "/api/v1/emergency/broadcast/challenge",
            "/api/v1/emergency/broadcast/{challengeId}/confirm",
            "/api/v1/emergency/broadcast",
            "/api/v1/emergency/broadcasts",
            "/api/v1/emergency/broadcasts/{broadcastId}",
            "/api/v1/emergency/broadcasts/{broadcastId}/cancel",
            "/api/v1/roles",
            "/api/v1/users",
            "/api/v1/users/{userId}/roles",
            "/api/v1/audit-events",
            "/api/v1/audit-events/verify",
        }
        if importlib.util.find_spec("yaml") is not None:
            import yaml
            spec = yaml.safe_load(raw)
            self.assertEqual(spec["openapi"], "3.0.3")
            paths = set(spec["paths"].keys())
            self.assertTrue(required_paths <= paths, f"Missing OpenAPI paths: {required_paths - paths}")
            statuses = spec["components"]["schemas"]["ContentStatus"]["enum"]
            for st in ("draft", "review", "approved", "scheduled", "expired", "revoked"):
                self.assertIn(st, statuses)
        else:
            self.assertIn("openapi: 3.0.3", raw)
            for path in required_paths:
                self.assertIn(f"  {path}:", raw)
            self.assertIn("enum: [draft, review, approved, scheduled, active, expired, revoked, failed]", raw)

    def test_sql_migration_defines_required_w7_tables_and_invariants(self) -> None:
        ddl = (REPO_ROOT / "database" / "staging" / "005_led_workflow_and_emergency.sql").read_text(encoding="utf-8")
        for marker in (
            "CREATE TABLE IF NOT EXISTS lighting.users",
            "CREATE TABLE IF NOT EXISTS lighting.led_contents",
            "CREATE TABLE IF NOT EXISTS lighting.led_approvals",
            "CREATE TABLE IF NOT EXISTS lighting.led_publications",
            "CREATE TABLE IF NOT EXISTS lighting.led_publication_targets",
            "CREATE TABLE IF NOT EXISTS lighting.emergency_challenges",
            "CREATE TABLE IF NOT EXISTS lighting.emergency_broadcasts",
            "CREATE TABLE IF NOT EXISTS lighting.emergency_broadcast_targets",
            "CREATE TABLE IF NOT EXISTS lighting.led_commands",
            "CREATE TABLE IF NOT EXISTS lighting.audit_events",
            "approved_by IS NULL OR approved_by <> author_id",
            "approver_id IS NULL OR approver_id <> author_id",
            "BEFORE UPDATE OR DELETE ON lighting.audit_events",
        ):
            self.assertIn(marker, ddl)

    @unittest.skipIf(importlib.util.find_spec("jsonschema") is None, "jsonschema required for bootstrap registry test")
    def test_bootstrap_upgrade_w7_adds_led_acls_and_mfa_secret(self) -> None:
        from ingestion.fixtures import demo_registry
        from tools.staging.bootstrap import upgrade_w7

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "secrets").mkdir()
            (root / "secrets" / "signing").write_text("dummy-signing-secret")
            (root / "registry.json").write_text(json.dumps(demo_registry()))
            (root / "compose.env").write_text("STAGING_HOST=localhost\nSTAGING_DEMO=1\n")
            (root / "acl").write_text(
                "user svc-web-gateway\ntopic read commands/v1/+/+/+/dim/result\n\n"
                "user esp32-77777777-7777-4777-8777-777777777777\n"
                "topic write telemetry/v1/W5_DEMO/led_display/W5_LED_001\n"
            )
            upgrade_w7(root)
            acl = (root / "acl").read_text()
            self.assertIn("topic write commands/v1/W5_DEMO/led_display/W5_LED_001/content", acl)
            self.assertIn("topic write commands/v1/W5_DEMO/led_display/W5_LED_001/emergency", acl)
            self.assertIn("topic read commands/v1/+/led_display/+/content/result", acl)
            self.assertIn("topic read commands/v1/+/led_display/+/emergency/result", acl)
            self.assertIn("topic write pccom/v1/t1/s01/gw-001/cmd", acl)
            self.assertNotIn("topic readwrite #", acl)
            mfa_secret = (root / "secrets" / "mfa_totp").read_text().strip()
            self.assertTrue(verify_totp(mfa_secret, totp_code(mfa_secret)))


if __name__ == "__main__":
    unittest.main()
