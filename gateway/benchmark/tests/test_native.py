"""Compile the portable C benchmark and compare its output to Python."""

import csv
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from gateway.benchmark import atr

ROOT = Path(__file__).resolve().parents[3]
C_ROOT = ROOT / "shared/benchmark"
VECTORS = C_ROOT / "vectors.csv"


class NativeAtrTests(unittest.TestCase):
    def test_c_conformance_and_python_encoding(self):
        sources = [C_ROOT / "atr.c", C_ROOT / "tests/atr_host.c",
                   ROOT / "stations/production/firmware/main/protocol.c"]
        compiler = os.environ.get("CC", "gcc" if os.name == "nt" else "cc")
        with tempfile.TemporaryDirectory(prefix="mct431-benchmark-") as build:
            executable = Path(build) / ("atr_host.exe" if os.name == "nt" else "atr_host")
            if Path(compiler).stem.lower() == "cl":
                flags = ["/nologo", "/std:c11", "/W4", "/WX", "/D_CRT_SECURE_NO_WARNINGS",
                         f"/Fe{executable}"]
            else:
                flags = ["-std=c99", "-Wall", "-Wextra", "-o", str(executable)]
            compiled = subprocess.run([compiler, *flags, *map(str, sources)],
                                      cwd=build, capture_output=True, text=True, timeout=60)
            self.assertEqual(compiled.returncode, 0, compiled.stdout + compiled.stderr)
            run = subprocess.run([str(executable)], input=VECTORS.read_text(encoding="ascii"),
                                 capture_output=True, text=True, timeout=10)
            self.assertEqual(run.returncode, 0, run.stderr)

        with VECTORS.open(newline="", encoding="ascii") as stream:
            expected = [atr.encode_atr(int(row["test_id"]), int(row["seq"]),
                                       int(row["payload_size"])).hex()
                        for row in csv.DictReader(stream)]
        self.assertEqual(run.stdout.splitlines(), expected)
