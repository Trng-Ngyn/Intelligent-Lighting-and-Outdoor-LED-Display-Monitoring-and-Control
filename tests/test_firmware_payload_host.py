"""Host-side checks for the portable firmware payload renderers.

``pccom_payload.c`` builds the Annex C telemetry JSON and the W6 vehicle alert
JSON with plain ``snprintf`` into caller-provided static buffers. It has no
ESP-IDF dependency, so the host g++ compiles the exact same source that the
firmware uses and Python verifies the resulting bytes against the MQTT 5
signing contract.

Run: python -m unittest tests.test_firmware_payload_host -v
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
HARNESS_SOURCE = ROOT / "tests" / "cpp" / "payload_harness.c"
TOOLS = ROOT / "tools"
SRC = ROOT / "src"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import verify_firmware_alert as alert_verifier  # noqa: E402
import verify_firmware_telemetry as telemetry_verifier  # noqa: E402
from iot_protocol.signing import derive_device_key  # noqa: E402

SECRET = "payload-dummy-secret"
SITE = "SITE_01"
DEVICE_TYPE = "light"
DEVICE_ID = "LGT_NODE_001"
CID = "11111111-1111-4111-8111-111111111111"
TS_MS = "1794660440618"
TELEMETRY_TOPIC = f"telemetry/v1/{SITE}/{DEVICE_TYPE}/{DEVICE_ID}"
ALERT_TOPIC = f"alerts/v1/{SITE}/{DEVICE_TYPE}/{DEVICE_ID}"


def _props(topic: str, text: str) -> dict[str, str]:
    key = derive_device_key(SECRET, SITE, DEVICE_TYPE, DEVICE_ID)
    canonical = f"v1\n{topic}\n{CID}\n{TS_MS}\n{text}"
    signature = hmac.new(key, canonical.encode(), hashlib.sha256).hexdigest()
    return {"correlation_id": CID, "ts_ms": TS_MS, "signature": signature}


class PayloadRenderHostTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls._tmp.cleanup)
        compiler = shutil.which("g++") or shutil.which("clang++")
        if compiler is None:
            raise unittest.SkipTest("host C++ compiler not available")
        executable = Path(cls._tmp.name) / (
            "payload_harness.exe" if sys.platform == "win32" else "payload_harness"
        )
        command = [
            compiler,
            "-std=c++17",
            "-Wall",
            "-Wextra",
            "-Werror",
            "-I",
            str(FIRMWARE_MAIN),
            str(HARNESS_SOURCE),
            str(FIRMWARE_MAIN / "pccom_payload.c"),
            "-o",
            str(executable),
        ]
        build = subprocess.run(command, capture_output=True, text=True, check=False)
        if build.returncode != 0:
            raise AssertionError(f"compile failed:\n{build.stdout}\n{build.stderr}")
        cls._executable = executable

    def _render(self, mode: str) -> str:
        run = subprocess.run(
            [str(self._executable), mode], capture_output=True, text=True, check=False
        )
        self.assertEqual(
            run.returncode,
            0,
            f"render failed for {mode}:\n{run.stdout}\n{run.stderr}",
        )
        return run.stdout

    def test_telemetry_good_includes_sensor_state_and_valid_signature(self) -> None:
        text = self._render("telemetry-good")
        self.assertNotIn("\n", text)
        payload = json.loads(text)

        self.assertEqual(payload["schema_version"], "1.0.0")
        self.assertEqual(payload["message_id"], CID)
        self.assertEqual(payload["asset_id"], DEVICE_ID)
        self.assertEqual(payload["sequence"], 7)
        self.assertEqual(payload["source_time"], 1794660440)
        self.assertEqual(payload["quality"], "GOOD")
        self.assertEqual(payload["metrics"]["ambient_lux"], 123.4)
        sensors = payload["sensors"]
        self.assertTrue(sensors["occupancy"])
        self.assertEqual(sensors["positions_mask"], 1)
        self.assertEqual(sensors["position"], 1)
        self.assertAlmostEqual(sensors["lux"], 123.4, places=3)
        self.assertTrue(sensors["lux_valid"])
        self.assertTrue(sensors["bh1750_ok"])

        # Commanded actuator state is reported separately from measured data.
        dimming = payload["metrics"]["dimming_pct"]
        self.assertEqual(dimming["value"], 65)
        self.assertEqual(dimming["unit"], "%")
        self.assertEqual(dimming["quality"], "estimated")
        self.assertEqual(dimming["evidence"], "commanded")
        self.assertEqual(payload["metrics"]["is_on"]["value"], True)
        self.assertEqual(payload["metrics"]["is_on"]["quality"], "estimated")
        self.assertEqual(payload["state_source"], "commanded")
        self.assertEqual(payload["brightness_pct"], 65)
        self.assertIs(payload["relay_state"], True)

        # The independent verifier recomputes the HMAC from the exact bytes.
        result = telemetry_verifier.verify_record(
            text,
            topic=TELEMETRY_TOPIC,
            user_properties=_props(TELEMETRY_TOPIC, text),
            master_secret=SECRET,
            site=SITE,
            device_type=DEVICE_TYPE,
            device_id=DEVICE_ID,
        )
        self.assertEqual(result["sequence"], 7)

    def test_telemetry_payloads_validate_against_annex_c_schema(self) -> None:
        try:
            import jsonschema
        except ImportError:  # pragma: no cover - dependency is in requirements
            self.skipTest("jsonschema not installed")
        schema = json.loads(
            (ROOT / "docs" / "data_contracts" / "schemas.json").read_text(
                encoding="utf-8"
            )
        )
        for mode in ("telemetry-good", "telemetry-degraded"):
            with self.subTest(mode=mode):
                payload = json.loads(self._render(mode))
                jsonschema.validate(payload, schema)

    def test_telemetry_degraded_keeps_last_lux_and_marks_quality(self) -> None:
        text = self._render("telemetry-degraded")
        payload = json.loads(text)

        self.assertEqual(payload["quality"], "DEGRADED")
        self.assertEqual(payload["metrics"]["ambient_lux"], 98.7)
        sensors = payload["sensors"]
        self.assertFalse(sensors["occupancy"])
        self.assertEqual(sensors["positions_mask"], 0)
        self.assertEqual(sensors["position"], 0)
        self.assertAlmostEqual(sensors["lux"], 98.7, places=3)
        self.assertFalse(sensors["lux_valid"])
        self.assertFalse(sensors["bh1750_ok"])

        dimming = payload["metrics"]["dimming_pct"]
        self.assertEqual(dimming["value"], 0)
        self.assertEqual(dimming["quality"], "estimated")
        self.assertEqual(dimming["evidence"], "commanded")
        self.assertIs(payload["metrics"]["is_on"]["value"], False)
        self.assertEqual(payload["brightness_pct"], 0)
        self.assertIs(payload["relay_state"], False)

    def test_vehicle_enter_alert_payload_and_signature(self) -> None:
        text = self._render("alert-enter")
        payload = json.loads(text)

        self.assertEqual(payload["schema_version"], "1.0.0")
        self.assertEqual(payload["alert_code"], "VEHICLE_ENTER")
        self.assertEqual(payload["severity"], "INFO")
        self.assertEqual(payload["device_id"], DEVICE_ID)
        self.assertEqual(payload["ts_ms"], int(TS_MS))
        self.assertEqual(payload["source_time"], 1794660440)
        self.assertEqual(payload["event_seq"], 3)
        self.assertTrue(payload["sensors"]["occupancy"])
        self.assertEqual(payload["sensors"]["positions_mask"], 2)
        self.assertEqual(payload["sensors"]["position"], 2)

        result = alert_verifier.verify_record(
            text,
            topic=ALERT_TOPIC,
            user_properties=_props(ALERT_TOPIC, text),
            master_secret=SECRET,
            site=SITE,
            device_type=DEVICE_TYPE,
            device_id=DEVICE_ID,
        )
        self.assertEqual(result["event_seq"], 3)

    def test_vehicle_exit_alert_payload(self) -> None:
        text = self._render("alert-exit")
        payload = json.loads(text)

        self.assertEqual(payload["alert_code"], "VEHICLE_EXIT")
        self.assertEqual(payload["severity"], "INFO")
        self.assertEqual(payload["event_seq"], 4)
        self.assertFalse(payload["sensors"]["occupancy"])
        self.assertEqual(payload["sensors"]["positions_mask"], 0)
        self.assertEqual(payload["sensors"]["position"], 0)

        result = alert_verifier.verify_record(
            text,
            topic=ALERT_TOPIC,
            user_properties=_props(ALERT_TOPIC, text),
            master_secret=SECRET,
            site=SITE,
            device_type=DEVICE_TYPE,
            device_id=DEVICE_ID,
            last_event_seq=3,
        )
        self.assertEqual(result["event_seq"], 4)

    def test_renderer_rejects_small_output_buffer(self) -> None:
        # The firmware must never silently truncate a message and then sign it.
        run = subprocess.run(
            [str(self._executable), "too-small"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_tampered_alert_is_rejected(self) -> None:
        text = self._render("alert-enter")
        props = _props(ALERT_TOPIC, text)
        tampered = text.replace('"event_seq":3', '"event_seq":99')
        self.assertIn('"event_seq":99', tampered)
        with self.assertRaisesRegex(alert_verifier.AlertError, "signature"):
            alert_verifier.verify_record(
                tampered,
                topic=ALERT_TOPIC,
                user_properties=props,
                master_secret=SECRET,
                site=SITE,
                device_type=DEVICE_TYPE,
                device_id=DEVICE_ID,
            )

    def test_alert_cli_does_not_print_secret(self) -> None:
        text = self._render("alert-enter")
        props = _props(ALERT_TOPIC, text)
        with tempfile.TemporaryDirectory() as directory:
            tmp = Path(directory)
            (tmp / "payload.json").write_text(text, encoding="utf-8")
            (tmp / "props.json").write_text(json.dumps(props), encoding="utf-8")
            (tmp / "secret").write_text(SECRET, encoding="utf-8")
            result = subprocess.run(
                [
                    sys.executable,
                    str(TOOLS / "verify_firmware_alert.py"),
                    "--payload-file", str(tmp / "payload.json"),
                    "--props-file", str(tmp / "props.json"),
                    "--secret-file", str(tmp / "secret"),
                    "--topic", ALERT_TOPIC,
                    "--site", SITE,
                    "--device-type", DEVICE_TYPE,
                    "--device-id", DEVICE_ID,
                ],
                capture_output=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
            self.assertNotIn(SECRET.encode(), result.stdout)
            self.assertNotIn(SECRET.encode(), result.stderr)


if __name__ == "__main__":
    unittest.main()
