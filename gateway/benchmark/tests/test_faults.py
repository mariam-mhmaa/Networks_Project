from dataclasses import replace
import unittest

from gateway.benchmark.atr import encode_atr
from gateway.benchmark.config import Condition, Profile, RunConfig
from gateway.benchmark.faults import FaultPlan
from gateway.benchmark.metrics import recovery_intervals, summarize
from gateway.benchmark.mock import MockTransport
from gateway.benchmark.runner import run_benchmark

from test_runner import ManualClock


class FaultTests(unittest.IsolatedAsyncioTestCase):
    async def test_wire_duplicate_retransmits_without_second_scheduled_request(self):
        class CountWire(MockTransport):
            def __init__(self, clock):
                super().__init__(clock)
                self.writes = []

            async def send(self, record, handoff):
                self.writes.append(record)
                await super().send(record, handoff)

        clock = ManualClock()
        driver = CountWire(clock)
        config = RunConfig(7, 16, 10, 1, Profile.UDP, Condition.CONTROLLED_FAULT,
                           message_count=1, software=True)
        plan = FaultPlan("wire", wire_duplicate=(0,))
        result = await clock.run(run_benchmark(config, driver, clock, fault_plan=plan))
        self.assertEqual(driver.writes, [encode_atr(7, 0, 16)] * 2)
        summary = summarize(result)
        self.assertEqual((summary["sent"], summary["duplicates"], summary["faults_executed"]), (1, 1, 1))

    async def test_faults_and_same_run_recovery(self):
        clock = ManualClock()
        config = RunConfig(7, 16, 10, 1, Profile.UDP, Condition.CONTROLLED_FAULT,
                           message_count=8, software=True)

        class ReplayOnReconnect(MockTransport):
            reconnect = False

            async def connect(self):
                await super().connect()
                if self.reconnect:
                    self.incoming.put_nowait(encode_atr(7, 0, 16))
                self.reconnect = True

        plan = FaultPlan("all", omit=(1,), corrupt=(2,), duplicate=(0,), interrupt=(4,), outage_s=0.12)
        result = await clock.run(run_benchmark(config, ReplayOnReconnect(clock), clock, fault_plan=plan))
        summary = summarize(result)
        self.assertEqual(summary["faults_executed"], 4)
        self.assertEqual(summary["duplicates"], 1)
        self.assertEqual(summary["responder_rejections"], 1)
        self.assertEqual(summary["stale_before_reconnect"], 1)
        self.assertEqual(result.requests[1].unsent_reason, "fault_omit")
        self.assertEqual(result.requests[4].unsent_reason, "logical_interruption")
        self.assertIsNone(result.requests[2].received_at)
        recovery, = recovery_intervals(result.events)
        self.assertAlmostEqual(recovery.duration_s, 0.125)
        self.assertAlmostEqual(result.requests[5].received_at, recovery.first_valid_at)
        self.assertTrue(all(request.test_id == 7 for request in result.requests))

    async def test_faults_cannot_leak_and_unexecuted_targets_are_logged(self):
        clock = ManualClock()
        normal = RunConfig(2, 16, 10, 1, Profile.TCP, message_count=2, software=True)
        plan = FaultPlan("overlap", omit=(0,), duplicate=(0,))
        with self.assertRaises(ValueError):
            await run_benchmark(normal, MockTransport(clock), clock, fault_plan=plan)
        config = replace(normal, condition=Condition.CONTROLLED_FAULT)
        result = await clock.run(run_benchmark(config, MockTransport(clock), clock, fault_plan=plan))
        self.assertEqual(summarize(result)["faults_not_executed"], 1)
