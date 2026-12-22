import asyncio
import unittest

from gateway.benchmark.atr import echo_atr, encode_atr
from gateway.benchmark.config import Profile, RunConfig
from gateway.benchmark.drivers.tcp import TcpTransport
from gateway.benchmark.metrics import summarize
from gateway.benchmark.runner import run_benchmark
from gateway.benchmark.transport import LoopClock, RejectedFrame


def frame(record):
    return len(record).to_bytes(4, "big") + record


class TcpTests(unittest.IsolatedAsyncioTestCase):
    async def listen(self, callback):
        async def handler(reader, writer):
            try:
                await callback(reader, writer)
            finally:
                writer.close()
                await writer.wait_closed()

        server = await asyncio.start_server(handler, "127.0.0.1", 0)
        self.addAsyncCleanup(server.wait_closed)
        self.addCleanup(server.close)
        # LIFO cleanup must close the listener before waiting for closure.
        return server.sockets[0].getsockname()[1]

    async def test_fragmentation_combined_frames_and_reconnect(self):
        record = encode_atr(7, 0, 16)

        async def peer(reader, writer):
            prefix = await reader.readexactly(4)
            received = await reader.readexactly(int.from_bytes(prefix, "big"))
            assert received == record
            wire = frame(received)
            writer.write(wire[:2])
            await writer.drain()
            await asyncio.sleep(0.01)
            writer.write(wire[2:] + wire)
            await writer.drain()

        port = await self.listen(peer)
        clock = LoopClock()
        driver = TcpTransport("127.0.0.1", port, clock, nodelay=False)
        for _ in range(2):
            await driver.connect()
            try:
                handoffs = []
                await driver.send(record, handoffs.append)
                for _ in range(2):
                    response = await asyncio.wait_for(driver.receive(), 1)
                    self.assertEqual(response.record, record)
                    self.assertGreaterEqual(response.at, handoffs[0])
                self.assertFalse(driver.settings()["tcp_nodelay"])
                self.assertGreater(driver.settings()["receive_buffer_bytes"], 0)
                with self.assertRaisesRegex(OSError, "disconnected"):
                    await asyncio.wait_for(driver.receive(), 1)
            finally:
                await driver.close()

    async def test_malformed_length_and_partial_timeout(self):
        finished = asyncio.Event()

        async def malformed(reader, writer):
            writer.write(b"\xff" * 4)
            await writer.drain()

        async def partial(reader, writer):
            writer.write(b"\0")
            await writer.drain()
            await reader.read()
            finished.set()

        for peer in (malformed, partial):
            driver = TcpTransport("127.0.0.1", await self.listen(peer), LoopClock(), io_timeout_s=0.04)
            await driver.connect()
            if peer is malformed:
                self.assertIsInstance(await asyncio.wait_for(driver.receive(), 1), RejectedFrame)
            else:
                with self.assertRaisesRegex(OSError, "mid-frame"):
                    await asyncio.wait_for(driver.receive(), 1)
                await asyncio.wait_for(finished.wait(), 1)
            await driver.close()

    async def test_runner_counts_tcp_echo_and_duplicate(self):
        finished = asyncio.Event()

        async def peer(reader, writer):
            try:
                while prefix := await reader.read(4):
                    prefix += await reader.readexactly(4 - len(prefix))
                    response = echo_atr(await reader.readexactly(int.from_bytes(prefix, "big")))
                    if response is not None:
                        writer.write(frame(response) * 2)
                        await writer.drain()
            finally:
                finished.set()

        clock = LoopClock()
        driver = TcpTransport("127.0.0.1", await self.listen(peer), clock)
        config = RunConfig(2, 16, 10, 1, Profile.TCP, message_count=1, software=True)
        summary = summarize(await run_benchmark(config, driver, clock))
        self.assertEqual(summary["deadline_successes"], 1)
        self.assertEqual(summary["duplicates"], 1)
        self.assertEqual(summary["unique_payload_bytes"], 16)
        await asyncio.wait_for(finished.wait(), 1)
