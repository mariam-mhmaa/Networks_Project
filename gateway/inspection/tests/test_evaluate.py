import asyncio
import csv
from types import SimpleNamespace
import unittest
import tempfile
from pathlib import Path

from gateway.inspection.client import Settings
from gateway.inspection.controller import Evidence, Outcome
from gateway.inspection.evaluate import measure, summarize, export, export_analysis
from gateway.inspection.wire import Ids


class SummaryTests(unittest.TestCase):
    def test_reports_incomplete_work_separately(self):
        result = summarize({"requested_jobs": 3, "closure": {"state": "UNRESOLVED"},
                            "jobs": [{"outcome": "COMPLETED", "request_to_outcome_ns": 20_000_000},
                                     {"outcome": "UNRESOLVED", "request_to_outcome_ns": 90_000_000}],
                            "events": [{"event": "send", "application_bytes": 80}]})
        self.assertEqual(result, {"requested_jobs": 3, "completed_jobs": 1, "closure": "UNRESOLVED",
                                  "attempted_jobs": 2, "unattempted_jobs": 1,
                                  "unsuccessful_jobs": 2, "unresolved_jobs": 1,
                                  "run_error_count": 0,
                                  "duplicate_verified": None, "logical_recovery_verified": None,
                                  "completion_rate_percent": 100 / 3, "latency_samples": 1,
                                  "mean_completed_ms": 20, "median_completed_ms": 20,
                                  "p95_completed_ms": None, "stdev_completed_ms": None,
                                  "recovery_samples": 0, "mean_logical_recovery_ms": None,
                                  "median_logical_recovery_ms": None,
                                  "p95_logical_recovery_ms": None,
                                  "stdev_logical_recovery_ms": None,
                                  "send_application_bytes": 80, "receive_application_bytes": 0})

    def test_reports_tail_and_variability_only_for_completed_jobs(self):
        result = summarize({"requested_jobs": 5, "closure": {"state": "COMPLETED"},
                            "jobs": [{"outcome": "COMPLETED", "request_to_outcome_ns": ms * 1_000_000}
                                     for ms in (10, 20, 30, 40)] +
                                    [{"outcome": "REJECTED", "request_to_outcome_ns": 500_000_000}],
                            "events": []})
        self.assertEqual(result["latency_samples"], 4)
        self.assertEqual(result["p95_completed_ms"], 38.5)
        self.assertAlmostEqual(result["stdev_completed_ms"], 12.909944487358056)
        self.assertEqual(result["unsuccessful_jobs"], 1)

    def test_analysis_preserves_failed_run_and_plots_completed_samples(self):
        report = {"profile": "tcp", "requested_jobs": 2,
                  "fault_targets": {"duplicate_part": None, "reconnect_part": None},
                  "closure": {"state": "UNRESOLVED"},
                  "jobs": [{"outcome": "COMPLETED", "request_to_outcome_ns": 10_000_000}],
                  "events": []}
        with tempfile.TemporaryDirectory() as scratch:
            output = Path(scratch) / "analysis"
            export_analysis([Path("pilot-1")], [report], output)
            self.assertIn("pilot-1,tcp,normal,2,1,1,1,1", (output / "comparison.csv").read_text())
            self.assertTrue((output / "latency.png").is_file())
            self.assertTrue((output / "completion.png").is_file())

    def test_command_checks_export_and_mixed_analysis(self):
        base = {"profile": "tcp", "requested_jobs": 2,
                "fault_targets": {"duplicate_part": None, "reconnect_part": None},
                "closure": {"state": "COMPLETED"},
                "jobs": [{"part": 1, "job_id": "one", "outcome": "COMPLETED",
                          "request_to_outcome_ns": 10_000_000, "result": {}, "evidence": {}}],
                "events": []}
        commands = {**base, "mode": "command_checks",
                    "checks": [{"name": "configuration", "passed": True,
                                "observed": {"version": 1}}]}
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            export(root / "commands", "tcp", commands)
            with (root / "commands" / "checks.csv").open(newline="", encoding="utf-8") as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(rows[0]["name"], "configuration")
            self.assertEqual(rows[0]["passed"], "True")
            export_analysis([Path("normal"), Path("commands")], [base, commands], root / "analysis")
            with (root / "analysis" / "comparison.csv").open(newline="", encoding="utf-8") as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual([row["condition"] for row in rows], ["normal", "command_checks"])
            self.assertEqual(rows[1]["command_checks_total"], "1")


class RecoveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_interrupts_after_acceptance_and_times_same_job_completion(self):
        resumed = asyncio.Event()

        class Peer:
            ids = Ids()
            link = SimpleNamespace(log=None)
            connections = 0

            async def connect(self):
                self.connections += 1
                if self.connections == 2:
                    resumed.set()
                return {"run_open": False, "state": "IDLE", "run_no": 0}

            def select_run(self, batch, run_no):
                pass

            async def configure(self, settings):
                return Outcome("COMPLETED", "configure", {}, Evidence())

            async def inspect(self, part, identifier):
                self.link.log("receive", {"v": 1, "type": "ACCEPTED", "job_id": identifier})
                await asyncio.wait_for(resumed.wait(), 1)
                await asyncio.sleep(0.005)
                return Outcome("COMPLETED", identifier, {"verdict": "PASS"}, Evidence())

            async def close(self):
                pass

            async def close_run(self):
                return Outcome("COMPLETED", "close", {}, Evidence())

        report = await measure(Peer(), Settings(8, 3, 0), 1, reconnect_part=1)
        row, = report["jobs"]
        self.assertEqual(row["recovery"]["state"], "reconnected")
        self.assertGreaterEqual(row["logical_recovery_ns"], 50_000_000)
        self.assertEqual([event["event"] for event in report["events"]],
                         ["receive", "logical_interruption", "logical_reconnection"])
