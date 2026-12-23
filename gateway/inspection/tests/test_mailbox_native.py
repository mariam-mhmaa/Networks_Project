import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from tools.native_msvc import compile_fixture


class MailboxNativeTests(unittest.TestCase):
    def test_incomplete_stale_and_unread_mailbox(self):
        station = Path(__file__).resolve().parents[3] / "stations/inspection"
        compiler = os.environ.get("CC", "cl" if os.name == "nt" else "cc")
        with tempfile.TemporaryDirectory() as scratch:
            executable = Path(scratch) / ("mailbox.exe" if os.name == "nt" else "mailbox")
            include = station / "main"
            sources = [str(include / "mailbox.c"), str(station / "tests/mailbox_host.c")]
            flags = (["/nologo", "/std:c11", f"/I{include}", f"/Fe{executable}"]
                     if Path(compiler).stem.lower() == "cl"
                     else ["-std=c99", "-Wall", "-Wextra", "-I", str(include), "-o", str(executable)])
            command = [compiler, *flags, *sources]
            if os.name == "nt" and Path(compiler).stem.lower() == "cl":
                compile_fixture(Path(scratch), command, override="B_VCVARS64", timeout=180)
            else:
                result = subprocess.run(command, cwd=scratch,
                                        capture_output=True, text=True, timeout=180)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(subprocess.run([str(executable)], timeout=5).returncode, 0)
