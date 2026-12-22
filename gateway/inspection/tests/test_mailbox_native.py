import os
from pathlib import Path
import subprocess
import tempfile
import unittest


class MailboxNativeTests(unittest.TestCase):
    def test_incomplete_stale_and_unread_mailbox(self):
        station = Path(__file__).resolve().parents[3] / "stations/inspection"
        compiler = os.environ.get("CC", "gcc" if os.name == "nt" else "cc")
        with tempfile.TemporaryDirectory() as scratch:
            executable = Path(scratch) / ("mailbox.exe" if os.name == "nt" else "mailbox")
            include = station / "main"
            sources = [str(include / "mailbox.c"), str(station / "tests/mailbox_host.c")]
            flags = (["/nologo", "/std:c11", f"/I{include}", f"/Fe{executable}"]
                     if Path(compiler).stem.lower() == "cl"
                     else ["-std=c99", "-Wall", "-Wextra", "-I", str(include), "-o", str(executable)])
            result = subprocess.run([compiler, *flags, *sources], cwd=scratch,
                                    capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(subprocess.run([str(executable)], timeout=5).returncode, 0)
