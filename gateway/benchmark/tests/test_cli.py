from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest

from gateway.benchmark.__main__ import main


class CliTests(unittest.TestCase):
    def test_software_mode_still_exports_with_mock_adapter(self):
        with tempfile.TemporaryDirectory() as temp, redirect_stdout(StringIO()):
            output = Path(temp) / "run"
            code = main(["--software", "--profile", "udp", "--messages", "1",
                         "--deadline", "0.05", "--observation-window", "0", "--output", str(output)])
            self.assertEqual(code, 0)
            manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["evidence_mode"], "software")
            self.assertEqual(manifest["adapter"], "mock-normal-v1")

    def test_invalid_physical_commands_never_open_any_transport(self):
        cases = [
            ([], "explicit --profile"),
            (["--profile", "usb-serial"], "--serial-port"),
            (["--profile", "udp"], "--host"),
            (["--profile", "tcp", "--host", "localhost", "--port", "5001"], "reserved"),
            (["--profile", "mqtt-qos-0"], "support usb-serial, tcp and udp"),
            (["--profile", "udp", "--host", "localhost", "--messages", "4"], "physical pilot"),
        ]
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "run"
            for options, expected in cases:
                stderr = StringIO()
                with self.subTest(options=options), redirect_stderr(stderr), self.assertRaises(SystemExit) as error:
                    main(["--physical", "--output", str(output), *options])
                self.assertEqual(error.exception.code, 2)
                self.assertIn(expected, stderr.getvalue())
                self.assertFalse(output.exists())
