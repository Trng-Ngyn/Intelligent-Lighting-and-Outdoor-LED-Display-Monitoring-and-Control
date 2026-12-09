"""Hardware-free W6 virtual device scenario.

Compiles the portable sensor logic plus payload renderer, feeds a real sequence
of Hall/reed edges (enter -> move position -> exit) and verifies that only the
enter/exit edges become signed vehicle alerts. This is the closest end-to-end
check available before a physical ESP32 is connected.

Run: python -m unittest tests.test_w6_virtual_device -v
"""

from __future__ import annotations

import hashlib
import hmac
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIRMWARE_MAIN = ROOT / "src" / "firmware_esp32_idf" / "main"
HARNESS = ROOT / "tests" / "cpp" / "w6_virtual_device.c"
TOOLS = ROOT / "tools"
SRC = ROOT / "src"
for directory in (TOOLS, SRC):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import verify_firmware_alert as alert_verifier  # noqa: E402
from iot_protocol.signing import derive_device_key  # noqa: E402

SECRET = "virtual-device-secret"
SITE = "SITE_01"
DEVICE_TYPE = "light"
DEVICE_ID = "LGT_NODE_001"
TOPIC = f"alerts/v1/{SITE}/{DEVICE_TYPE}/{DEVICE_ID}"
TS_MS = "1794660440618"


def _props(correlation_id: str, text: str) -> dict[str, str]:
    key = derive_device_key(SECRET, SITE, DEVICE_TYPE, DEVICE_ID)
    canonical = f"v1\n{TOPIC}\n{correlation_id}\n{TS_MS}\n{text}"
    return {
        "correlation_id": correlation_id,
        "ts_ms": TS_MS,
        "signature": hmac.new(key, canonical.encode(), hashlib.sha256).hexdigest(),
    }


class W6VirtualDeviceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls._tmp.cleanup)
        compiler = shutil.which("g++") or shutil.which("clang++")
        if compiler is None:
            raise unittest.SkipTest("host C++ compiler not available")
        executable = Path(cls._tmp.name) / (
            "w6_virtual_device.exe" if sys.platform == "win32" else "w6_virtual_device"
        )
        command = [
            compiler,
            "-std=c++17",
            "-Wall",
            "-Wextra",
            "-Werror",
            "-I",
            str(FIRMWARE_MAIN),
            str(HARNESS),
            str(FIRMWARE_MAIN / "pccom_sensor_logic.c"),
            str(FIRMWARE_MAIN / "pccom_payload.c"),
            "-o",
            str(executable),
        ]
        build = subprocess.run(command, capture_output=True, text=True, check=False)
        if build.returncode != 0:
            raise AssertionError(f"compile failed:\n{build.stdout}\n{build.stderr}")
        run = subprocess.run(
            [str(executable)], capture_output=True, text=True, check=False
        )
        if run.returncode != 0:
            raise AssertionError(f"virtual device failed:\n{run.stdout}\n{run.stderr}")
        cls._lines = [line for line in run.stdout.splitlines() if line.strip()]

    def test_only_enter_and_exit_edges_become_alerts(self) -> None:
        self.assertEqual(len(self._lines), 2, self._lines)
        parsed = []
        for line in self._lines:
            correlation_id, text = line.split(" ", 1)
            parsed.append((correlation_id, text, json.loads(text)))

        enter_cid, enter_text, enter = parsed[0]
        self.assertEqual(enter["alert_code"], "VEHICLE_ENTER")
        self.assertEqual(enter["event_seq"], 1)
        self.assertTrue(enter["sensors"]["occupancy"])
        self.assertEqual(enter["sensors"]["positions_mask"], 1)
        self.assertEqual(enter["sensors"]["position"], 1)
        alert_verifier.verify_record(
            enter_text,
            topic=TOPIC,
            user_properties=_props(enter_cid, enter_text),
            master_secret=SECRET,
            site=SITE,
            device_type=DEVICE_TYPE,
            device_id=DEVICE_ID,
        )

        exit_cid, exit_text, exit_payload = parsed[1]
        self.assertEqual(exit_payload["alert_code"], "VEHICLE_EXIT")
        self.assertEqual(exit_payload["event_seq"], 2)
        self.assertFalse(exit_payload["sensors"]["occupancy"])
        self.assertEqual(exit_payload["sensors"]["positions_mask"], 0)
        self.assertEqual(exit_payload["sensors"]["position"], 0)
        alert_verifier.verify_record(
            exit_text,
            topic=TOPIC,
            user_properties=_props(exit_cid, exit_text),
            master_secret=SECRET,
            site=SITE,
            device_type=DEVICE_TYPE,
            device_id=DEVICE_ID,
            last_event_seq=1,
        )


if __name__ == "__main__":
    unittest.main()
