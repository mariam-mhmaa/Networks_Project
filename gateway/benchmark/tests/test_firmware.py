"""Compile and exercise ESP32-independent firmware code on the host."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
FIRMWARE = ROOT / "stations/benchmark/firmware/main"
BENCHMARK = ROOT / "shared/benchmark"
PROTOCOL = ROOT / "stations/production/firmware/main"


class FirmwareTests(unittest.TestCase):
    def test_native_responder(self):
        compiler = os.environ.get("CC", "gcc" if os.name == "nt" else "cc")
        sources = [FIRMWARE / "responder.c", FIRMWARE / "serial_frames.c", FIRMWARE / "tcp_frames.c",
                   FIRMWARE / "modbus_registers.c",
                   BENCHMARK / "atr.c", PROTOCOL / "protocol.c",
                   ROOT / "stations/benchmark/tests/responder_host.c"]
        with tempfile.TemporaryDirectory(prefix="benchmark-responder-") as build:
            executable = Path(build) / ("responder.exe" if os.name == "nt" else "responder")
            includes = [str(path) for path in (FIRMWARE, BENCHMARK, PROTOCOL)]
            if Path(compiler).stem.lower() == "cl":
                flags = ["/nologo", "/std:c11", "/W4", f"/Fe{executable}",
                         *("/I" + path for path in includes)]
            else:
                flags = ["-std=c99", "-Wall", "-Wextra", "-o", str(executable),
                         *("-I" + path for path in includes)]
            compiled = subprocess.run([compiler, *flags, *map(str, sources)], cwd=build,
                                      capture_output=True, text=True, timeout=60)
            self.assertEqual(compiled.returncode, 0, compiled.stdout + compiled.stderr)
            tested = subprocess.run([str(executable)], capture_output=True, text=True, timeout=10)
            self.assertEqual(tested.returncode, 0, tested.stdout + tested.stderr)
