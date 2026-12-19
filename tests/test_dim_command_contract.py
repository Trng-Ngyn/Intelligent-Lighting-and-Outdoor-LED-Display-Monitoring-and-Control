"""Cross-language contract test for the DIM command path.

``staging_api.dispatcher.command_packet`` builds the MQTT 5 command that the
cloud publishes. This test feeds those exact bytes into the portable parser
that the ESP32 runs (compiled on the host), so a schema drift between the
outbox and the firmware fails in CI without a board or broker.

Run: python -m unittest tests.test_dim_command_contract -v
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIRMWARE_MAIN = ROOT / "src" / "firmware_esp32_idf" / "main"
CLI_SOURCE = ROOT / "tests" / "cpp" / "dim_parse_cli.c"
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from iot_protocol.headers import verify_envelope  # noqa: E402
from iot_protocol.signing import derive_device_key  # noqa: E402
from staging_api.domain import build_dim_command_packet as command_packet  # noqa: E402

SECRET = "contract-dummy-secret"
COMMAND_ID = "ca1e1d49-fda1-4894-b98e-cb09353d5f79"
SITE = "SITE_01"
DEVICE_TYPE = "light"
DEVICE_ID = "LGT_NODE_001"


def _row(brightness: int, expires_in: int = 60) -> dict:
    return {
        "command_id": COMMAND_ID,
        "user_id": "11111111-1111-4111-8111-111111111111",
        "brightness": brightness,
        "expires_at": datetime.now(timezone.utc) + timedelta(seconds=expires_in),
        "field_site": SITE,
        "device_type": DEVICE_TYPE,
        "device_code": DEVICE_ID,
        "command_mode": "commands",
        "tenant_code": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
        "cloud_site": "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
        "gateway_code": "cccccccc-cccc-4ccc-8ccc-cccccccccccc",
    }


class DimCommandContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        compiler = shutil.which("g++") or shutil.which("clang++")
        if compiler is None:
            raise unittest.SkipTest("host C++ compiler not available")
        cls._tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls._tmp.cleanup)
        executable = Path(cls._tmp.name) / (
            "dim_parse_cli.exe" if sys.platform == "win32" else "dim_parse_cli"
        )
        command = [
            compiler,
            "-std=c++17",
            "-Wall",
            "-Wextra",
            "-Werror",
            "-I",
            str(FIRMWARE_MAIN),
            str(CLI_SOURCE),
            str(FIRMWARE_MAIN / "pccom_command.c"),
            "-o",
            str(executable),
        ]
        build = subprocess.run(command, capture_output=True, text=True, check=False)
        if build.returncode != 0:
            raise AssertionError(f"compile failed:\n{build.stdout}\n{build.stderr}")
        cls._executable = executable

    def _parse(self, payload: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [str(self._executable), payload], capture_output=True, text=True, check=False
        )

    def test_outbox_packet_is_accepted_by_firmware_parser(self) -> None:
        topic, payload, props = command_packet(_row(65), SECRET)
        self.assertEqual(
            topic, f"commands/v1/{SITE}/{DEVICE_TYPE}/{DEVICE_ID}/dim"
        )

        # The firmware verifies the signature before parsing, so the packet the
        # outbox signs must also verify with the device key.
        key = derive_device_key(SECRET, SITE, DEVICE_TYPE, DEVICE_ID)
        correlation_id, _, _ = verify_envelope(
            key, topic, payload, props.UserProperty
        )
        self.assertEqual(correlation_id, COMMAND_ID)

        run = self._parse(payload)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        status, command_id, requested, _expires = run.stdout.split()
        self.assertEqual(status, "OK")
        self.assertEqual(command_id, COMMAND_ID)
        self.assertEqual(int(requested), 65)

    def test_outbox_boundary_values_still_parse(self) -> None:
        for brightness in (0, 100):
            with self.subTest(brightness=brightness):
                _, payload, _ = command_packet(_row(brightness), SECRET)
                run = self._parse(payload)
                self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
                self.assertIn(f" {brightness} ", run.stdout)

    def test_parser_rejects_out_of_range_with_rejected_id(self) -> None:
        _, payload, _ = command_packet(_row(101), SECRET)
        run = self._parse(payload)
        self.assertEqual(run.returncode, 1)
        self.assertTrue(run.stdout.startswith("ERR " + COMMAND_ID + " "), run.stdout)


if __name__ == "__main__":
    unittest.main()
