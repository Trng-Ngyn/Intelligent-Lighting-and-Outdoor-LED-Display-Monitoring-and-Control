"""SCRUM-43 isolated POST tests for CoreAPIOpenAPI_3.0.3.yaml setLightingDimming.

Exercise the staging router and scoped role checks with a synthetic principal.
SQL calls are observations of intent only. No JWT, persistence or MQTT verdict.
"""

import importlib.util
import os
import sys
import unittest
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import UUID

from fastapi import FastAPI
from fastapi.testclient import TestClient


SRC = Path(__file__).resolve().parents[3] / "src"
URL = "/api/v1/controls/lighting/dim"
USER, TENANT, SITE, LIGHT = (UUID(int=i) for i in range(1, 5))


def load_router():
    # Load a private copy so no production app receives the fixture identity.
    def principal():
        return {"user_id": str(USER)}

    spec = importlib.util.spec_from_file_location(
        "staging_api._qa_dim", SRC / "staging_api" / "controls_api.py"
    )
    module = importlib.util.module_from_spec(spec)
    with patch.object(sys, "path", [str(SRC), *sys.path]):
        from staging_api import audit, domain  # noqa: F401

        with patch.dict(sys.modules, {"app.core.security": SimpleNamespace(current_user=principal)}):
            spec.loader.exec_module(module)
    return module, audit


class DimFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.api, cls.audit = load_router()
        cls.app = FastAPI()
        cls.app.include_router(cls.api.router, prefix="/api/v1")

    def setUp(self):
        # Windows asyncio creates a local socket pair during TestClient startup.
        self.client = self.enterContext(TestClient(self.app))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("network")))
        self.asset = dict(asset_id=LIGHT, tenant_id=TENANT, site_id=SITE,
                          kind="lighting", device_code="L1", asset_code="QA-L1")
        self.roles = ["OPERATOR"]
        self.commands = []
        self.saved = {}
        self.denied = Mock()
        self.allowed = Mock()
        self.enterContext(patch.object(self.api, "connection", return_value=nullcontext(self)))
        self.enterContext(patch.object(self.api, "record_audit_event", self.allowed))
        for module in (self.api, self.audit):
            self.enterContext(patch.object(module, "record_denied_audit", self.denied))

    def transaction(self):
        return nullcontext()

    def execute(self, sql, params):
        query = " ".join(sql.split())
        if "FROM lighting.assets " in query:
            self.assertEqual(params, (LIGHT,))
            return SimpleNamespace(fetchone=lambda: self.asset)
        if "FROM lighting.users_roles " in query:
            self.assertEqual(params, (USER, TENANT, SITE))
            return SimpleNamespace(fetchall=lambda: [{"role_code": role} for role in self.roles])
        if "FROM lighting.staging_requests " in query:
            return SimpleNamespace(fetchone=lambda: self.saved.get(params))
        if query.startswith("INSERT INTO lighting.staging_requests "):
            user, key, digest, response = params
            self.assertNotIn((user, key), self.saved)
            self.saved[user, key] = dict(request_hash=digest, response=response.obj)
        elif query.startswith("INSERT INTO lighting.staging_commands "):
            self.assertIn("'queued'", query)
            self.commands.append(params)
        elif not query.startswith(("SELECT pg_advisory_xact_lock(", "INSERT INTO lighting.staging_audit ")):
            self.fail("Unexpected SQL in isolated dimming fixture")

    def post(self, body, **headers):
        scope = {"X-Tenant-Id": str(TENANT), "X-Site-Id": str(SITE)}
        return self.client.post(URL, json={"asset_id": str(LIGHT), **body}, headers=scope | headers)

    def assert_rejected(self, response, status):
        self.assertEqual(response.status_code, status)
        self.assertEqual(self.commands, [])
        self.assertEqual(self.saved, {})
        self.allowed.assert_not_called()


class DimmingTests(DimFixture):
    def test_boundaries_queue_one_pending_command_per_request(self):
        for value in (0, 100):
            with self.subTest(value=value):
                before = len(self.commands)
                response = self.post({"brightness_pct": value})
                self.assertEqual(response.status_code, 202)
                data = response.json()
                self.assertEqual(len(self.commands), before + 1)
                self.assertEqual(self.commands[-1][:7], (
                    UUID(data["command_id"]), UUID(data["batch_id"]), TENANT, SITE, LIGHT, USER, value
                ))
                self.assertEqual(data["correlation_id"], data["command_id"])
                self.assertEqual(data["command_status"], "pending")
                self.assertEqual(data["asset_id"], str(LIGHT))
                self.assertEqual(self.allowed.call_args.kwargs["final_state"], "queued")

    def test_invalid_request_does_not_queue(self):
        for body in ({}, {"brightness_pct": -1}, {"brightness_pct": 101},
                     {"brightness_pct": 50, "expires_in_seconds": 0},
                     {"brightness_pct": 50, "priority": "emergency"}):
            with self.subTest(body=body):
                self.assert_rejected(self.post(body), 422)

    def test_scope_mismatch_denied(self):
        for header in ("X-Tenant-Id", "X-Site-Id"):
            with self.subTest(header=header):
                self.denied.reset_mock()
                self.assert_rejected(self.post({"brightness_pct": 60}, **{header: str(UUID(int=9))}), 403)
                self.denied.assert_called_once()

    def test_scoped_roles_required(self):
        for roles in ([], ["AUDITOR"]):
            with self.subTest(roles=roles):
                self.roles = roles
                self.denied.reset_mock()
                self.assert_rejected(self.post({"brightness_pct": 60}), 403)
                self.denied.assert_called_once()

    def test_unknown_asset(self):
        self.asset = None
        self.assert_rejected(self.post({"brightness_pct": 60}), 404)

    def test_unbound_light(self):
        self.asset["device_code"] = None
        self.assert_rejected(self.post({"brightness_pct": 60}), 422)

    def test_replay_and_conflict_never_requeue(self):
        headers = {"Idempotency-Key": "qa-dim-001"}
        first = self.post({"brightness_pct": 80}, **headers)
        self.assertEqual(first.status_code, 202)
        repeat = self.post({"brightness_pct": 80}, **headers)
        self.assertEqual(repeat.status_code, 202)
        self.assertEqual(repeat.json(), first.json() | {"duplicate": True})
        conflict = self.post({"brightness_pct": 40}, **headers)
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(len(self.commands), 1)
        self.assertEqual(self.commands[0][6], 80)
        self.allowed.assert_called_once()


@unittest.skipUnless(os.environ.get("PCCOM_RUN_CHARACTERIZATION") == "1",
                     "Non-normative characterization, opt-in only")
class DimmingCharacterizationTests(DimFixture):
    def test_dim01_legacy_brightness_without_required_brightness_pct(self):
        response = self.post({"brightness": 40})
        self.assertEqual(response.status_code, 202)
        self.assertEqual(self.commands[0][6], 40)

    def test_dim02_published_label_on_queued_command(self):
        response = self.post({"brightness_pct": 40})
        self.assertEqual(response.status_code, 202)
        self.assertEqual(len(self.commands), 1)
        self.assertEqual(response.json()["publish_status"], "published")
        self.assertEqual(self.allowed.call_args.kwargs["final_state"], "queued")
