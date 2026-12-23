"""Safety gates for the physical reboot fixture, not hardware evidence."""

import copy
import unittest

from gateway.inspection.resilience import assess, provenance


class RebootAssessmentTests(unittest.TestCase):
    def baseline(self):
        return {"scenario": "accepted-reboot", "before": {"boot_id": "a"},
                "after": {"boot_id": "b", "state": "IDLE", "run_open": False},
                "stale_replay": {"state": "UNRESOLVED"},
                "fresh_outcome": {"state": "COMPLETED", "result": {"verdict": "PASS"}},
                "duplicate": {"verified": True},
                "closure": {"state": "COMPLETED"}, "ready": {"state": "IDLE", "run_open": False},
                "accepted_ns": 5, "original_outcome": {"state": "UNRESOLVED"},
                "completed_before_reboot": False, "errors": []}

    def test_explicit_unresolved_old_job_and_fresh_work_can_pass(self):
        result = assess(self.baseline())
        self.assertTrue(result["passed"])
        self.assertFalse(result["physical_wifi_loss_tested"])

    def test_completed_original_cannot_claim_accepted_reboot(self):
        report = self.baseline()
        report["original_outcome"]["state"] = "COMPLETED"
        report["completed_before_reboot"] = True
        self.assertFalse(assess(report)["passed"])

    def test_same_boot_missing_acceptance_or_duplicate_execution_fails(self):
        for path, value in (("boot", "a"), ("acceptance", None), ("duplicate", False)):
            report = copy.deepcopy(self.baseline())
            if path == "boot":
                report["after"]["boot_id"] = value
            elif path == "acceptance":
                report["accepted_ns"] = value
            else:
                report["duplicate"]["verified"] = value
            with self.subTest(path=path):
                self.assertFalse(assess(report)["passed"])

    def test_incomplete_and_idle_faults_remain_visible(self):
        self.assertFalse(assess({"scenario": "idle-reboot"})["passed"])
        report = self.baseline()
        report["scenario"] = "idle-reboot"
        report.pop("original_outcome")
        self.assertTrue(assess(report)["passed"])


class ProvenanceTests(unittest.TestCase):
    def test_unavailable_git_metadata_does_not_abort_measurement_export(self):
        from pathlib import Path
        from unittest.mock import patch
        import subprocess
        with patch("gateway.inspection.resilience.subprocess.check_output",
                   side_effect=subprocess.CalledProcessError(128, ["git"])):
            result = provenance(Path("test-checkout"))
        self.assertIsNone(result["gateway_commit"])
        self.assertIn("provenance_warning", result)

    def test_exact_repository_trust_does_not_change_global_git_configuration(self):
        from pathlib import Path
        from unittest.mock import patch
        with patch("gateway.inspection.resilience.subprocess.check_output", side_effect=["abc\n", ""] ) as call:
            self.assertEqual(provenance(Path("test-checkout"))["gateway_commit"], "abc")
        command = call.call_args_list[0].args[0]
        self.assertIn("safe.directory=test-checkout", command)
        self.assertNotIn("--global", command)


class StaleCompletionTests(unittest.IsolatedAsyncioTestCase):
    async def test_stale_scopes_cannot_complete_current_job(self):
        import asyncio
        from gateway.inspection.controller import Controller, Policy
        from gateway.inspection.wire import Ids

        request = {"v": 1, "type": "INSPECT", "job_id": "current", "boot_id": "b" * 32,
                   "batch_id": "batch", "run_no": 2, "part_id": 3, "config_version": 1}

        class Peer:
            failure = None
            terminal_conflict = None

            def __init__(self, changed):
                self.routes = {}
                self.changed = changed

            def route(self, key, queue):
                self.routes[key] = queue

            def unroute(self, key):
                self.routes.pop(key, None)

            async def send(self, current, payload):
                message = {**current, "type": "COMPLETED", "action": "INSPECT", **self.changed}
                # Deliberately inject into the active queue: controller identity
                # validation must still refuse even if transport routing is bypassed.
                await self.routes["current"].put(message)

        for changed in ({"boot_id": "a" * 32}, {"batch_id": "old"}, {"run_no": 1},
                        {"job_id": "old"}, {"part_id": 4}):
            with self.subTest(changed=changed):
                policy = Policy(receipt_s=.03, acceptance_s=.03, request_retries=0,
                                queries=0, absolute_allowance_s=.3)
                controller = Controller(Peer(changed), Ids(), policy)
                outcome = await asyncio.wait_for(controller.run(request), 1)
                self.assertEqual(outcome.state, "UNRESOLVED")
                self.assertIsNone(outcome.result)
