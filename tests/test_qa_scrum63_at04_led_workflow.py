"""SCRUM-63 • AT 04 LED Workflow QA tests: approval rejection and content revocation."""

from __future__ import annotations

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
    from staging_api import audit
    from staging_api.security_utils import compute_manifest_digest

NOW = datetime(2026, 12, 30, 6, 0, tzinfo=timezone.utc)
TARGET_A, TENANT, SITE, AUTHOR, APPROVER, PUBLISHER, CONTENT, APPROVAL, PUB_ID, MANIFEST_ID = (
    UUID(int=n, version=4) for n in range(101, 111)
)


def _load_led_workflow():
    """Load private copy of staging_api.led_workflow without live settings or JWT."""
    def _unused_identity():
        raise AssertionError("Pass a synthetic actor explicitly")

    fixtures = {
        "app.core.config": SimpleNamespace(settings=SimpleNamespace(dev_user_id=UUID(int=0))),
        "app.core.security": SimpleNamespace(current_user=_unused_identity),
    }
    with patch.dict(sys.modules, fixtures):
        spec = importlib.util.spec_from_file_location(
            "staging_api.led_workflow_scrum63_qa", SRC / "staging_api" / "led_workflow.py"
        )
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        return module


class At04RejectAndRevokeTests(unittest.TestCase):
    """Offline component tests completing the 30-case AT 04 LED workflow suite."""

    @classmethod
    def setUpClass(cls):
        cls.led = _load_led_workflow()

    def setUp(self):
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("network")))
        for module in (self.led, audit):
            self.enterContext(patch.object(module, "connection", side_effect=AssertionError("live DB")))

        self.db = Mock()
        self.db.transaction.return_value = nullcontext()
        self.db.execute.side_effect = self._execute
        self.led.connection.side_effect = None
        self.led.connection.return_value = nullcontext(self.db)

        clock = self.enterContext(patch.object(self.led, "datetime"))
        clock.now.return_value = NOW
        self.enterContext(patch.object(self.led, "run_sync_expired_contents", return_value=[]))
        self.denied = self.enterContext(patch.object(self.led, "record_denied_audit"))
        self.events = self.enterContext(patch.object(self.led, "record_audit_event"))

        self.roles = {
            AUTHOR: ["CONTENT_AUTHOR"],
            APPROVER: ["CONTENT_APPROVER"],
            PUBLISHER: ["CONTENT_PUBLISHER"],
        }
        self.commands_inserted = []
        self.content = dict(
            tenant_id=TENANT,
            site_id=SITE,
            content_id=CONTENT,
            author_id=AUTHOR,
            status="review",
            approved_by=None,
            active_approval_id=APPROVAL,
            title="AT04 Outdoor Promo",
            description=None,
            media_uri="https://example.invalid/at04.mp4",
            media_type="video/mp4",
            file_size_bytes=2048,
            width_px=1920,
            height_px=1080,
            duration_sec=15,
            playlist_items=[],
            target_ids=[str(TARGET_A)],
            version=1,
            start_at=NOW,
            end_at=NOW + timedelta(hours=2),
            time_zone="UTC",
            brightness_policy_id="day",
            fallback_policy_id="default-safe-fallback",
            content_rights_reference="LIC-AT04",
            malware_scan_status="clean",
            validation_result=None,
            validated_at=NOW,
            revocation_version=0,
            last_rejection_reason=None,
            created_at=NOW,
            updated_at=NOW,
        )
        c = self.content
        c["content_hash"] = self.led.compute_content_hash(
            c["media_uri"], c["media_type"], 2048, 1920, 1080, 15, []
        )
        c["manifest_digest"] = compute_manifest_digest(
            content_hash=c["content_hash"],
            version=1,
            target_ids=c["target_ids"],
            start_at=NOW.isoformat(),
            end_at=c["end_at"].isoformat(),
            time_zone="UTC",
            brightness_policy_id="day",
            fallback_policy_id="default-safe-fallback",
        )
        c["approved_manifest_digest"] = None
        self.approval = dict(
            approval_id=APPROVAL,
            tenant_id=TENANT,
            site_id=SITE,
            content_id=CONTENT,
            content_hash=c["content_hash"],
            author_id=AUTHOR,
            approver_id=None,
            status="pending",
            note="Please review",
            comment=None,
            content_version=1,
            manifest_digest=c["manifest_digest"],
            created_at=NOW,
            decided_at=None,
        )
        self.publication = dict(
            publication_id=PUB_ID,
            tenant_id=TENANT,
            site_id=SITE,
            content_id=CONTENT,
            approval_id=APPROVAL,
            manifest_id=MANIFEST_ID,
            manifest_signature="b" * 64,
            manifest_json={"manifest_id": str(MANIFEST_ID), "version": 1},
            status="scheduled",
            schedule_mode="scheduled",
            requested_start_at=NOW,
            expires_at=NOW + timedelta(hours=2),
            publisher_id=PUBLISHER,
            requested_at=NOW,
            completed_at=None,
            revoke_reason=None,
            revoked_by=None,
            revoked_at=None,
        )

    def _execute(self, sql, params):
        query = " ".join(sql.split())
        if "FROM lighting.users_roles " in query:
            self.assertEqual(params[1:], (TENANT, SITE))
            return SimpleNamespace(fetchall=lambda: [(r,) for r in self.roles[params[0]]])
        if query.startswith("SELECT * FROM lighting.led_approvals "):
            return SimpleNamespace(fetchone=lambda: self.approval.copy())
        if query.startswith("SELECT * FROM lighting.led_contents "):
            return SimpleNamespace(fetchone=lambda: self.content.copy())
        if query.startswith("UPDATE lighting.led_approvals SET status = 'rejected'"):
            self.approval.update(
                status="rejected", approver_id=params[0], comment=params[1], decided_at=NOW
            )
            return SimpleNamespace(fetchone=lambda: self.approval.copy())
        if query.startswith("UPDATE lighting.led_contents SET status = 'draft'"):
            self.content.update(
                status="draft",
                approved_by=None,
                approved_manifest_digest=None,
                last_rejection_reason=params[0],
            )
            return SimpleNamespace()
        if "FROM lighting.users " in query:
            return SimpleNamespace(
                fetchall=lambda: [
                    {"user_id": AUTHOR, "username": "author1"},
                    {"user_id": APPROVER, "username": "approver1"},
                ]
            )
        if query.startswith("UPDATE lighting.led_contents SET status = 'revoked'"):
            self.content.update(status="revoked", revocation_version=params[0])
            return SimpleNamespace()
        if query.startswith("UPDATE lighting.led_publications SET status = 'revoked'"):
            self.publication.update(
                status="revoked",
                revoke_reason=params[0],
                revoked_by=params[1],
                revoked_at=NOW,
                completed_at=NOW,
            )
            return SimpleNamespace(fetchall=lambda: [self.publication.copy()])
        if query.startswith("INSERT INTO lighting.led_commands"):
            self.commands_inserted.append(params)
            return SimpleNamespace()
        if query.startswith("UPDATE lighting.led_publication_targets SET status = 'revoked'"):
            return SimpleNamespace(
                fetchone=lambda: dict(
                    publication_id=PUB_ID,
                    asset_id=params[3],
                    status="revoked",
                    command_id=params[0],
                    message=params[1],
                    updated_at=NOW,
                )
            )
        raise AssertionError(f"Unexpected SQL: {query}")

    def test_at04_28_reject_content_returns_to_draft_and_blocks_publish(self):
        """TC-S63-AT04-28: Approver rejection returns content to draft, records audit, and blocks publish."""
        res = self.led.decide_approval(
            approval_id=APPROVAL,
            body=self.led.ApprovalDecisionRequest(decision="reject", comment="Sai khung gio phat"),
            tenant_id=TENANT,
            site_id=SITE,
            user={"user_id": str(APPROVER)},
        )
        self.assertEqual(res["status"], "rejected")
        self.assertEqual(res["contentStatus"], "draft")
        self.assertEqual(self.content["status"], "draft")
        self.assertEqual(self.content["last_rejection_reason"], "Sai khung gio phat")
        self.assertEqual(self.events.call_count, 1)
        self.assertEqual(self.events.call_args.kwargs["action"], "APPROVAL_REJECTED")
        self.assertEqual(self.events.call_args.kwargs["final_state"], "draft")

        with self.assertRaises(HTTPException) as ctx:
            self.led.publish_content(
                content_id=CONTENT,
                body=self.led.PublishRequest(scheduleMode="scheduled", requestedStartAt=NOW),
                tenant_id=TENANT,
                site_id=SITE,
                idempotency_key=None,
                user={"user_id": str(PUBLISHER)},
            )
        self.assertEqual(ctx.exception.status_code, 409)
        self.assertEqual(self.denied.call_count, 1)
        self.assertEqual(self.denied.call_args.kwargs["action"], "CONTENT_PUBLISH_BLOCKED")

    def test_at04_29_revoke_content_increments_revocation_and_blocks_republish(self):
        """TC-S63-AT04-29: Revoking scheduled content increments revocation_version, emits REVOKE_MANIFEST, and blocks republish."""
        self.content["status"] = "scheduled"
        self.content["approved_by"] = APPROVER
        self.content["approved_manifest_digest"] = self.content["manifest_digest"]

        res = self.led.revoke_content(
            content_id=CONTENT,
            body=self.led.RevokeRequest(reason="Thu hoi khan cap de rollback noi dung"),
            tenant_id=TENANT,
            site_id=SITE,
            user={"user_id": str(PUBLISHER)},
        )
        self.assertEqual(res["status"], "revoked")
        self.assertEqual(res["contentStatus"], "revoked")
        self.assertEqual(res["revocationVersion"], 1)
        self.assertEqual(self.content["status"], "revoked")
        self.assertEqual(self.content["revocation_version"], 1)
        self.assertEqual(len(self.commands_inserted), 1)
        self.assertEqual(self.events.call_count, 1)
        self.assertEqual(self.events.call_args.kwargs["action"], "CONTENT_REVOKED")
        self.assertEqual(self.events.call_args.kwargs["final_state"], "revoked")

        with self.assertRaises(HTTPException) as ctx:
            self.led.publish_content(
                content_id=CONTENT,
                body=self.led.PublishRequest(scheduleMode="scheduled", requestedStartAt=NOW),
                tenant_id=TENANT,
                site_id=SITE,
                idempotency_key=None,
                user={"user_id": str(PUBLISHER)},
            )
        self.assertEqual(ctx.exception.status_code, 409)
        self.assertEqual(self.denied.call_count, 1)
        self.assertEqual(self.denied.call_args.kwargs["action"], "CONTENT_PUBLISH_BLOCKED")


if __name__ == "__main__":
    unittest.main()
