import asyncio
from types import SimpleNamespace
import unittest

from gateway.inspection.client import Settings
from gateway.inspection.controller import Evidence, Outcome
from gateway.inspection.evaluate import measure, summarize
from gateway.inspection.wire import Ids


class SummaryTests(unittest.TestCase):
    def test_reports_incomplete_work_separately(self):
        result = summarize({"requested_jobs": 3, "closure": {"state": "UNRESOLVED"},
                            "jobs": [{"outcome": "COMPLETED", "request_to_outcome_ns": 20_000_000},
                                     {"outcome": "UNRESOLVED", "request_to_outcome_ns": 90_000_000}],
                            "events": [{"event": "send", "application_bytes": 80}]})
        self.assertEqual(result, {"requested_jobs": 3, "completed_jobs": 1, "closure": "UNRESOLVED",
                                  "mean_completed_ms": 20, "median_completed_ms": 20,
                                  "send_application_bytes": 80, "receive_application_bytes": 0})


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
