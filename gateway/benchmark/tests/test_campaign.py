import asyncio
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import tempfile
import unittest

from gateway.benchmark.campaign import attempts, execute_campaign, make_campaign
from gateway.benchmark.execution import execute_run


SMALL = {"profiles": ["udp"], "payload_sizes": [16], "rates": [50], "repetitions": [1, 2, 3],
         "conditions": ["normal"], "message_count": 1, "response_deadline_s": 0.05,
         "post_send_window_s": 0, "first_test_id": 10}


class CampaignTests(unittest.IsolatedAsyncioTestCase):
    def test_matrix_and_independent_scenarios(self):
        matrix = make_campaign({}).cells
        self.assertEqual(len(matrix), 216)
        self.assertEqual(len({cell.config.test_id for cell in matrix}), 216)
        plans = [{"name": "omit", "omit": [10]}, {"name": "reconnect", "interrupt": [12]}]
        expanded = make_campaign({"fault_scenarios": plans})
        self.assertEqual(len(expanded.cells), 324)
        self.assertEqual({cell.fault.name for cell in expanded.cells if cell.fault}, {"omit", "reconnect"})
        with self.assertRaisesRegex(ValueError, "test IDs"):
            make_campaign({"first_test_id": 65535})

    async def test_resume_keeps_completed_and_failed_attempts_and_uses_fresh_id(self):
        campaign = make_campaign(SMALL)

        async def simulate(config, *args, **kwargs):
            if config.test_id == 11:
                raise asyncio.CancelledError
            if config.repetition == 3:
                raise OSError("readiness failed")
            return await execute_run(config, *args, **kwargs)

        with tempfile.TemporaryDirectory() as temp, redirect_stdout(StringIO()):
            output = Path(temp) / "campaign"
            with self.assertRaises(asyncio.CancelledError):
                await execute_campaign(campaign, output, work=simulate)
            first = output / "runs/000001-00010/data/manifest.json"
            before = first.read_bytes()
            self.assertEqual(await execute_campaign(campaign, output, resume=True, work=simulate), 1)
            self.assertEqual(await execute_campaign(campaign, output, resume=True, work=simulate), 1)
            self.assertEqual(first.read_bytes(), before)
            self.assertEqual([(s["test_id"], s["status"]) for _, s in attempts(output)],
                             [(10, "complete"), (11, "aborted"), (12, "complete"), (13, "failed")])
            with self.assertRaisesRegex(ValueError, "differs"):
                await execute_campaign(make_campaign({**SMALL, "rates": [10]}), output, resume=True)
