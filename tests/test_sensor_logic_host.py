"""Compile and run the portable ESP32 sensor logic on the host.

The firmware logic in ``pccom_sensor_logic.c`` has no ESP-IDF dependency, so we
can compile it with the host g++ and execute the same vectors that the board
will run. This gives hardware-free coverage for lux conversion, debounce and
vehicle enter/exit edges.

Run: python -m unittest tests.test_sensor_logic_host -v
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIRMWARE_MAIN = ROOT / "src" / "firmware_esp32_idf" / "main"
TEST_SOURCE = ROOT / "tests" / "cpp" / "test_sensor_logic.cpp"


class SensorLogicHostTests(unittest.TestCase):
    def test_sensor_logic_vectors(self) -> None:
        compiler = shutil.which("g++") or shutil.which("clang++")
        if compiler is None:
            self.skipTest("host C++ compiler not available")

        with tempfile.TemporaryDirectory() as directory:
            executable = Path(directory) / (
                "test_sensor_logic.exe" if sys.platform == "win32" else "test_sensor_logic"
            )
            command = [
                compiler,
                "-std=c++17",
                "-Wall",
                "-Wextra",
                "-Werror",
                "-I",
                str(FIRMWARE_MAIN),
                str(TEST_SOURCE),
                str(FIRMWARE_MAIN / "pccom_sensor_logic.c"),
                "-o",
                str(executable),
            ]
            build = subprocess.run(command, capture_output=True, text=True, check=False)
            self.assertEqual(
                build.returncode,
                0,
                f"compile failed:\n{build.stdout}\n{build.stderr}",
            )

            run = subprocess.run([str(executable)], capture_output=True, text=True, check=False)
            self.assertEqual(
                run.returncode,
                0,
                f"host sensor logic vectors failed:\n{run.stdout}\n{run.stderr}",
            )


if __name__ == "__main__":
    unittest.main()
