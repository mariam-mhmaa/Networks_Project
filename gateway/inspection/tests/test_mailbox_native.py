import os
from pathlib import Path
import subprocess
import tempfile
import unittest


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
                vcvars = Path(os.environ.get("B_VCVARS64", r"C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat"))
                if not vcvars.is_file():
                    raise RuntimeError("Native mailbox verification needs MSVC; set B_VCVARS64")
                script = Path(scratch) / "compile.cmd"
                script.write_text('@echo off\ncall "' + str(vcvars) + '" >nul\nif errorlevel 1 exit /b 1\n' +
                                  subprocess.list2cmdline(command) + '\nexit /b %errorlevel%\n', encoding="utf-8")
                command = ["cmd.exe", "/d", "/c", str(script)]
            result = subprocess.run(command, cwd=scratch,
                                    capture_output=True, text=True, timeout=180)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(subprocess.run([str(executable)], timeout=5).returncode, 0)
