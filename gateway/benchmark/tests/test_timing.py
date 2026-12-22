import unittest

from gateway.benchmark.config import Profile, RunConfig
from gateway.benchmark.metrics import summarize
from gateway.benchmark.mock import MockTransport
from gateway.benchmark.runner import run_benchmark
from gateway.benchmark.transport import ReceivedFrame

from test_runner import ManualClock


class TimingTests(unittest.IsolatedAsyncioTestCase):
    async def test_early_and_nonfinite_responses_do_not_become_rtt_samples(self):
        clock = ManualClock()

        class EarlyReply(MockTransport):
            async def send(self, record, on_sent):
                self.incoming.put_nowait(ReceivedFrame(record, float("nan")))
                self.incoming.put_nowait(ReceivedFrame(record, self.clock.now()))
                await self.clock.sleep_until(0.01)
                on_sent()

        config = RunConfig(2, 16, 10, 1, Profile.TCP, message_count=1, software=True)
        result = await clock.run(run_benchmark(config, EarlyReply(clock), clock))
        self.assertEqual(summarize(result)["timing_errors"], 2)
        self.assertIsNone(result.requests[0].rtt_s)
