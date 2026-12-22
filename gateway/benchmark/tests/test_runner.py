import asyncio
import unittest

from gateway.benchmark.atr import encode_atr
from gateway.benchmark.config import Profile, RunConfig
from gateway.benchmark.metrics import recovery_intervals, summarize
from gateway.benchmark.mock import MockTransport, Reply, fault_replies
from gateway.benchmark.runner import run_benchmark
from gateway.benchmark.transport import ReceivedFrame, RejectedFrame
from gateway.production.framing import encode_atr as encode_wire


class ManualClock:
    """Advance directly to pending monotonic deadlines in software tests."""

    def __init__(self):
        self.time = 0.0
        self.sleepers = []

    def now(self):
        return self.time

    async def sleep_until(self, when):
        if when <= self.time:
            await asyncio.sleep(0)
            return
        future = asyncio.get_running_loop().create_future()
        self.sleepers.append((when, future))
        await future

    async def run(self, coroutine):
        task = asyncio.create_task(coroutine)
        try:
            for _ in range(3000):
                # Let tasks process all newly awakened mock I/O before changing time.
                for _ in range(16):
                    await asyncio.sleep(0)
                if task.done():
                    return task.result()
                pending = [(when, future) for when, future in self.sleepers if not future.done()]
                if pending:
                    self.time = min(when for when, _ in pending)
                    for when, future in pending:
                        if when <= self.time:
                            future.set_result(None)
            raise AssertionError("virtual run did not complete")
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


class SchedulerTests(unittest.IsolatedAsyncioTestCase):
    async def test_uses_driver_boundary_timestamps_and_retains_rejections(self):
        class BufferedAdapter(MockTransport):
            async def send(self, record, on_sent):
                await self.clock.sleep_until(0.025)
                on_sent(0.01)
                self.incoming.put_nowait(ReceivedFrame(record, 0.02))
                self.incoming.put_nowait(RejectedFrame(0.024, "bad framing", b"x"))

        clock = ManualClock()
        config = RunConfig(1, 16, 10, 1, Profile.UDP, message_count=1, software=True)
        result = await clock.run(run_benchmark(config, BufferedAdapter(clock), clock))
        self.assertEqual(result.requests[0].sent_at, 0.01)
        self.assertEqual(result.requests[0].received_at, 0.02)
        self.assertAlmostEqual(summarize(result)["rtt_mean_ms"], 10)
        self.assertEqual(result.events[1].detail, "bad framing")
        self.assertEqual(summarize(result)["transport_rejections"], 1)

    async def test_absolute_slots_achieve_requested_rate(self):
        for rate in (10, 50):
            with self.subTest(rate=rate):
                clock = ManualClock()
                config = RunConfig(1, 16, rate, 1, Profile.UDP, message_count=9, software=True)
                transport = MockTransport(clock)
                result = await clock.run(run_benchmark(config, transport, clock))
                self.assertEqual([r.sent_at for r in result.requests], [n / rate for n in range(9)])
                summary = summarize(result)
                self.assertAlmostEqual(summary["achieved_rate_mps"], rate)
                self.assertEqual(summary["deadline_successes"], 9)
                self.assertAlmostEqual(summary["rtt_mean_ms"], 5)
                self.assertFalse(transport.connected)

    async def test_bounded_outstanding_is_independent_of_arrivals(self):
        clock = ManualClock()
        config = RunConfig(1, 16, 10, 1, Profile.MODBUS_TCP, message_count=5,
                           response_deadline_s=0.15, max_outstanding=4, software=True)
        transport = MockTransport(clock, lambda seq, record: (), max_outstanding=1)
        result = await clock.run(run_benchmark(config, transport, clock))
        self.assertEqual(result.outstanding_limit, 1)
        self.assertEqual([r.sent_at for r in result.requests], [0, None, 0.2, None, 0.4])
        self.assertEqual(result.requests[1].unsent_reason, "outstanding_limit")
        summary = summarize(result)
        self.assertEqual(summary["missing"], 3)
        self.assertEqual(summary["unsent"], 2)
        self.assertEqual(summary["delivery_success_pct"], 0)

    async def test_overrun_skips_slots_without_a_catch_up_burst(self):
        class SlowFirstSend(MockTransport):
            async def send(self, record, on_sent):
                if self.clock.now() == 0:
                    await self.clock.sleep_until(0.265)
                await super().send(record, on_sent)

        clock = ManualClock()
        config = RunConfig(1, 16, 10, 1, Profile.UDP, message_count=5, software=True)
        result = await clock.run(run_benchmark(config, SlowFirstSend(clock), clock))
        self.assertEqual([r.sent_at for r in result.requests], [0.265, None, None, None, 0.4])
        self.assertEqual([r.unsent_reason for r in result.requests[1:4]], ["missed_slot"] * 3)

    async def test_delayed_duplicate_invalid_and_unexpected_responses(self):
        def replies(seq, record):
            if seq == 0:
                return (Reply(0.125, record),)  # Inclusive deadline.
            if seq == 1:
                return (Reply(0.005, record), Reply(0.030, record))
            if seq == 2:
                return (Reply(0.250, record),)
            if seq == 3:
                return (Reply(0.005, encode_wire(1, seq, bytes(16))),
                        Reply(0.010, record[:-1]))
            return (Reply(0.005, encode_atr(2, seq, 16)), Reply(0.010, encode_atr(1, 999, 16)))

        clock = ManualClock()
        config = RunConfig(1, 16, 10, 1, Profile.UDP, message_count=5, software=True,
                           response_deadline_s=0.125)
        result = await clock.run(run_benchmark(config, MockTransport(clock, replies), clock))
        summary = summarize(result)
        self.assertEqual([r.outcome for r in result.requests],
                         ["on_time", "on_time", "late", "missing", "missing"])
        for metric, count in (("duplicates", 1), ("out_of_order", 1), ("corrupted", 2),
                              ("wrong_test_id", 1), ("unexpected_sequence", 1), ("rtt_samples", 3)):
            self.assertEqual(summary[metric], count)
        self.assertAlmostEqual(summary["jitter_ms"], (120 + 245) / 2)
        self.assertAlmostEqual(summary["goodput_bytes_s"], 48 / 0.775)

    async def test_observation_discards_responses_at_and_after_cutoff(self):
        def replies(seq, record):
            return (Reply(0.24, record), Reply(0.25, record), Reply(0.26, record))

        clock = ManualClock()
        config = RunConfig(1, 16, 10, 1, Profile.UDP, message_count=1, software=True,
                           response_deadline_s=0.125, post_send_window_s=0.125)
        result = await clock.run(run_benchmark(config, MockTransport(clock, replies), clock))
        self.assertEqual(len(result.events), 1)
        summary = summarize(result)
        self.assertEqual(summary["rtt_samples"], 1)
        self.assertEqual(summary["late_requests"], 1)
        self.assertEqual(summary["deadline_successes"], 0)
        self.assertEqual(summary["goodput_bytes_s"], 64)
        self.assertIsNone(summary["achieved_rate_mps"])

    async def test_transport_errors_and_unsent_requests(self):
        clock = ManualClock()
        config = RunConfig(1, 16, 10, 1, Profile.UDP, message_count=4, software=True)
        transport = MockTransport(clock, lambda seq, record: (Reply(0.01, OSError("lost link")),),
                                  send_failures=frozenset({0}))
        result = await clock.run(run_benchmark(config, transport, clock))
        self.assertEqual([req.unsent_reason for req in result.requests],
                         ["send_error", "", "receive_failed", "receive_failed"])
        summary = summarize(result)
        self.assertEqual(summary["transport_errors"], 2)
        self.assertEqual(summary["missing"], 1)
        self.assertEqual(summary["unsent"], 3)

    async def test_connect_and_close_errors_are_retained(self):
        class FailedConnection(MockTransport):
            async def connect(self):
                raise OSError("unreachable")

            async def close(self):
                raise OSError("cleanup failed")

        clock = ManualClock()
        config = RunConfig(1, 16, 10, 1, Profile.UDP, message_count=2, software=True)
        result = await clock.run(run_benchmark(config, FailedConnection(clock), clock))
        self.assertEqual([r.unsent_reason for r in result.requests], ["connect_error", "connect_error"])
        self.assertEqual([e.detail for e in result.events], ["connect: unreachable", "close: cleanup failed"])
        self.assertIsNone(summarize(result)["goodput_bytes_s"])

    async def test_mock_reconnection_is_measured_from_interruption(self):
        clock = ManualClock()
        config = RunConfig(1, 16, 50, 1, Profile.UDP, message_count=6, software=True)
        result = await clock.run(run_benchmark(config, MockTransport(clock, fault_replies), clock))
        recovery, = recovery_intervals(result.events)
        self.assertAlmostEqual(recovery.interrupted_at, 0.082)
        self.assertAlmostEqual(recovery.reconnected_at, 0.088)
        self.assertAlmostEqual(recovery.first_valid_at, 0.095)
        self.assertAlmostEqual(recovery.duration_s, 0.013)
