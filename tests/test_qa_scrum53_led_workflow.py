"""SCRUM-53 • PUB 01 approval binding and LED workflow."""

import importlib.util
import sys
import unittest
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import UUID

from fastapi import HTTPException

SRC = Path(__file__).resolve().parents[1] / "src"
with patch.object(sys, "path", [str(SRC), *sys.path]):
    from staging_api import audit, domain
    from staging_api.security_utils import compute_manifest_digest


class ManifestTests(unittest.TestCase):
    def test_wf01_only_start_time_changes_approval_digest(self):
        manifest = dict(content_hash="a" * 64, version=1, target_ids=[str(UUID(int=1))],
                        start_at="2026-12-20T11:00:00+00:00", end_at="2026-12-20T13:00:00+00:00",
                        time_zone="UTC", brightness_policy_id="day", fallback_policy_id="safe")
        digest = compute_manifest_digest(**manifest)
        self.assertEqual(compute_manifest_digest(**manifest), digest)
        manifest["start_at"] = "2026-12-20T12:00:00+00:00"
        self.assertNotEqual(compute_manifest_digest(**manifest), digest)


NOW = datetime(2026, 12, 20, 10, tzinfo=timezone.utc)
A, B, TENANT, SITE, AUTHOR, APPROVER, PUBLISHER, CONTENT, APPROVAL, E1 = (
    UUID(int=n, version=4) for n in range(1, 11)
)


def load_handlers():
    """Private handler copies, without importing the deployment settings or JWT backend."""
    def unused_identity():
        raise AssertionError("Pass a synthetic actor explicitly")

    fixtures = {
        "app.core.config": SimpleNamespace(settings=SimpleNamespace(dev_user_id=UUID(int=0))),
        "app.core.security": SimpleNamespace(current_user=unused_identity),
    }
    with patch.dict(sys.modules, fixtures):
        modules = []
        for name in ("led_workflow", "emergency"):
            spec = importlib.util.spec_from_file_location(
                f"staging_api.{name}", SRC / "staging_api" / f"{name}.py"
            )
            module = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = module
            spec.loader.exec_module(module)
            modules.append(module)
        return modules


class IsolatedHandlers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.led, cls.emergency = load_handlers()

    def setUp(self):
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("network")))
        for module in (self.led, self.emergency, audit):
            self.enterContext(patch.object(module, "connection", side_effect=AssertionError("live DB")))


class ApprovalTests(IsolatedHandlers):
    """Inspect handler exceptions and SQL/audit intent, not HTTP transport or DB durability."""

    def setUp(self):
        super().setUp()
        self.db = Mock()
        self.db.transaction.return_value = nullcontext()
        self.db.execute.side_effect = self.execute
        self.led.connection.side_effect = None
        self.led.connection.return_value = nullcontext(self.db)
        clock = self.enterContext(patch.object(self.led, "datetime"))
        clock.now.return_value = NOW
        self.enterContext(patch.object(self.led, "run_sync_expired_contents", return_value=[]))
        self.denied = self.enterContext(patch.object(self.led, "record_denied_audit"))
        self.events = self.enterContext(patch.object(self.led, "record_audit_event"))
        self.roles = {AUTHOR: ["CONTENT_AUTHOR"], PUBLISHER: ["CONTENT_PUBLISHER"]}
        self.invalidated = False
        self.content = dict(
            tenant_id=TENANT, site_id=SITE, content_id=CONTENT, author_id=AUTHOR,
            status="approved", approved_by=APPROVER, active_approval_id=APPROVAL,
            title="Demo", description=None, media_uri="https://example.invalid/demo.mp4",
            media_type="video/mp4", file_size_bytes=1000, width_px=1920, height_px=1080,
            duration_sec=15, playlist_items=[], target_ids=[str(A)], version=1,
            start_at=NOW, end_at=NOW + timedelta(seconds=60), time_zone="UTC",
            brightness_policy_id="day", fallback_policy_id="safe", content_rights_reference="demo",
            malware_scan_status="clean", validation_result=None, validated_at=None,
            revocation_version=0, last_rejection_reason=None, created_at=NOW, updated_at=NOW,
        )
        c = self.content
        c["content_hash"] = self.led.compute_content_hash(
            c["media_uri"], c["media_type"], 1000, 1920, 1080, 15, []
        )
        c["approved_manifest_digest"] = compute_manifest_digest(
            content_hash=c["content_hash"], version=1, target_ids=c["target_ids"],
            start_at=NOW.isoformat(), end_at=c["end_at"].isoformat(), time_zone="UTC",
            brightness_policy_id="day", fallback_policy_id="safe",
        )
        self.approval = dict(content_id=CONTENT, author_id=AUTHOR, approver_id=APPROVER,
                             manifest_digest=c["approved_manifest_digest"], content_version=1)

    def execute(self, sql, params):
        # Reject every unexpected write, including any publication or outbox insert.
        query = " ".join(sql.split())
        if "FROM lighting.users_roles " in query:
            self.assertEqual(params[1:], (TENANT, SITE))
            return SimpleNamespace(fetchall=lambda: [(r,) for r in self.roles[params[0]]])
        if query.startswith("SELECT * FROM lighting.led_contents "):
            self.assertEqual(params, (CONTENT, TENANT, SITE))
            return SimpleNamespace(fetchone=lambda: self.content.copy())
        if query.startswith("SELECT * FROM lighting.led_approvals "):
            self.assertEqual(params[0], APPROVAL)
            return SimpleNamespace(fetchone=lambda: None if self.invalidated else self.approval)
        if "FROM lighting.assets " in query:
            self.assertEqual(params, (TENANT, SITE, [str(A)]))
            return SimpleNamespace(fetchall=lambda: [dict(asset_id=A, kind="led")])
        if "FROM lighting.users " in query:
            return SimpleNamespace(fetchall=lambda: [])
        if query.startswith("UPDATE lighting.led_approvals SET status = 'invalidated'"):
            self.assertEqual(params, (CONTENT,))
            self.assertIn("'approved'", query)
            self.invalidated = True
            return
        if query.startswith("UPDATE lighting.led_contents SET title="):
            self.assertIn("status='draft'", query)
            self.assertIn("active_approval_id=NULL", query)
            self.assertIn("approved_manifest_digest=NULL", query)
            self.assertEqual(params[-1], CONTENT)
            self.content.update(status="draft", version=params[2], manifest_digest=params[11],
                                start_at=params[13], validation_status="pending", approved_by=None,
                                active_approval_id=None, approved_at=None, approved_manifest_digest=None)
            return SimpleNamespace(fetchone=lambda: self.content.copy())
        self.fail("Unexpected SQL in isolated approval test")

    def assert_publish_rejected(self, code, start=None):
        with self.assertRaises(HTTPException) as caught:
            self.led.publish_content(CONTENT, self.led.PublishRequest(requestedStartAt=start),
                                     TENANT, SITE, None, {"user_id": str(PUBLISHER)})
        self.assertEqual(caught.exception.status_code, code)

    def check_denial(self, action, actor, state):
        self.denied.assert_called_once()
        event = self.denied.call_args.kwargs
        self.assertEqual(event["action"], action)
        self.assertEqual(event["actor_id"], str(actor))
        self.assertEqual(event["target"], f"content:{CONTENT}")
        self.assertEqual(event["final_state"], state)
        self.assertEqual(event["correlation_id"], CONTENT)

    def test_wf02_schedule_edit_invalidates_approval_before_republish(self):
        start = NOW + timedelta(seconds=10)
        result = self.led.update_content(CONTENT, domain.ContentUpdate(startAt=start),
                                         TENANT, SITE, {"user_id": str(AUTHOR)})
        self.assertTrue(self.invalidated)
        self.assertEqual(result["startAt"], start.isoformat())
        self.assertEqual((result["status"], result["version"]), ("draft", 2))
        self.assertIsNone(result["activeApprovalId"])
        self.assertEqual(self.events.call_args.kwargs["action"], "APPROVAL_INVALIDATED")
        self.assert_publish_rejected(409)

    def test_wf03_publish_start_must_precede_expiry(self):
        for offset in (0, 1):
            with self.subTest(seconds_after_end=offset):
                self.assert_publish_rejected(422, self.content["end_at"] + timedelta(seconds=offset))
                self.events.assert_not_called()
                self.assertEqual(self.content["status"], "approved")

    def test_wf05_author_with_approver_role_cannot_self_approve(self):
        self.content.update(status="review", approved_by=None, approved_manifest_digest=None)
        self.approval.update(approver_id=None, status="pending")
        self.roles[AUTHOR].append("CONTENT_APPROVER")
        with self.assertRaises(HTTPException) as caught:
            self.led.decide_approval(APPROVAL, self.led.ApprovalDecisionRequest(decision="approve"),
                                     TENANT, SITE, {"user_id": str(AUTHOR)})
        self.assertEqual(caught.exception.status_code, 403)
        self.check_denial("SELF_APPROVAL_PROHIBITED", AUTHOR, "review")
        self.events.assert_not_called()
        self.assertEqual(self.content["status"], "review")

    def test_wf06_publish_draft_records_denial(self):
        self.content.update(status="draft", approved_by=None, active_approval_id=None,
                            approved_manifest_digest=None)
        self.assert_publish_rejected(409)
        self.check_denial("CONTENT_PUBLISH_BLOCKED", PUBLISHER, "draft")
        self.events.assert_not_called()
        self.assertEqual(self.content["status"], "draft")


class EmergencyRestoreTests(IsolatedHandlers):
    """DSP 07/08. Supply query results for each target and inspect the actual clear payload."""

    def setUp(self):
        super().setUp()
        self.broadcast = dict(broadcast_id=E1, tenant_id=TENANT, site_id=SITE)
        self.overridden = set()
        self.playlist_checks = []
        self.commands = []

    def execute(self, sql, params):
        query = " ".join(sql.split())
        if "FROM lighting.emergency_broadcasts " in query:
            self.assertEqual(params[1:], (E1, NOW))
            return SimpleNamespace(fetchone=lambda: (1,) if params[0] in self.overridden else None)
        if "FROM lighting.led_publications " in query:
            self.assertEqual(params, (TENANT, SITE, self.target, NOW))
            self.assertIn("t.status NOT IN ('revoked', 'expired', 'failed')", query)
            self.playlist_checks.append(self.target)
            return SimpleNamespace(fetchone=lambda: None)
        if query.startswith("INSERT INTO lighting.led_commands "):
            self.assertEqual(params[1:6], (TENANT, SITE, self.target, PUBLISHER, E1))
            self.commands.append((params[3], params[-1].obj))
        elif not query.startswith("UPDATE lighting.emergency_broadcast_targets "):
            self.fail("Unexpected SQL in isolated restore test")

    def restore(self, target):
        self.target = target
        return self.emergency._enqueue_restore_for_target(
            self, broadcast=self.broadcast, asset_id=target, actor_id=PUBLISHER,
            end_reason="expired", now=NOW
        )

    def check_fallback(self, target, result):
        self.assertEqual(self.playlist_checks, [target])
        self.assertEqual(result["restore_mode"], "fallback")
        self.assertEqual(len(self.commands), 1)
        asset, payload = self.commands[0]
        self.assertEqual(asset, target)
        self.assertEqual(payload["action"], "EMERGENCY_CLEAR")
        self.assertEqual(payload["restore_mode"], "fallback")
        self.assertEqual(payload["fallback_policy_id"], "default-safe-fallback")
        self.assertEqual(payload["cleared_broadcast_id"], str(E1))
        self.assertEqual(payload["command_id"], result["command_id"])
        self.assertNotIn("manifest", payload)

    def test_em04_overlapping_override_suppresses_clear_only_for_its_target(self):
        self.overridden.add(A)
        result = self.restore(A)
        self.assertEqual(result["restore_mode"], "superseded")
        self.assertIsNone(result["command_id"])
        self.assertEqual(self.commands, [])
        self.check_fallback(B, self.restore(B))

    def test_em05_no_eligible_publication_after_revocation(self):
        self.check_fallback(A, self.restore(A))
