"""Compile and run the portable DIM command/actuator logic on the host.

``pccom_command.c`` and ``pccom_actuator.c`` have no ESP-IDF dependency, so the
host g++ runs the exact parser, replay cache, result renderer and actuator state
that the firmware uses. This covers the W6 command path without a board.

Run: python -m unittest tests.test_dim_command_host -v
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
TEST_SOURCE = ROOT / "tests" / "cpp" / "test_dim_command.cpp"


class DimCommandHostTests(unittest.TestCase):
    def test_dim_command_vectors(self) -> None:
        compiler = shutil.which("g++") or shutil.which("clang++")
        if compiler is None:
            self.skipTest("host C++ compiler not available")

        with tempfile.TemporaryDirectory() as directory:
            executable = Path(directory) / (
                "test_dim_command.exe" if sys.platform == "win32" else "test_dim_command"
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
                str(FIRMWARE_MAIN / "pccom_command.c"),
                str(FIRMWARE_MAIN / "pccom_actuator.c"),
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
                f"host DIM command vectors failed:\n{run.stdout}\n{run.stderr}",
            )


if __name__ == "__main__":
    unittest.main()
