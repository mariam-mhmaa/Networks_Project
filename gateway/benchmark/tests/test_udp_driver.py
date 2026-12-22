import asyncio
import socket
import unittest

from gateway.benchmark.atr import decode_atr, echo_atr, encode_atr
from gateway.benchmark.config import Profile, RunConfig
from gateway.benchmark.drivers.udp import UdpTransport
from gateway.benchmark.metrics import summarize
from gateway.benchmark.runner import run_benchmark
from gateway.benchmark.transport import LoopClock, ReceivedFrame, RejectedFrame


class UdpTests(unittest.IsolatedAsyncioTestCase):
    def peer(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.addCleanup(sock.close)
        sock.bind(("127.0.0.1", 0))
        sock.setblocking(False)
        return sock

    async def test_source_and_datagram_boundaries(self):
        loop = asyncio.get_running_loop()
        peer, foreign = self.peer(), self.peer()
        driver = UdpTransport("127.0.0.1", peer.getsockname()[1], LoopClock())
        await driver.connect()
        self.addAsyncCleanup(driver.close)
        record = encode_atr(7, 0, 128)
        handoffs = []
        await driver.send(record, handoffs.append)
        received, source = await asyncio.wait_for(loop.sock_recvfrom(peer, 500), 1)
        self.assertEqual(received, record)
        await loop.sock_sendto(foreign, received, source)
        bad_source = await asyncio.wait_for(driver.receive(), 1)
        self.assertIsInstance(bad_source, RejectedFrame)
        self.assertIn("unexpected UDP source", bad_source.detail)

        await loop.sock_sendto(peer, received * 2, source)
        bad_size = await asyncio.wait_for(driver.receive(), 1)
        self.assertIn("datagram size 276", bad_size.detail)
        await loop.sock_sendto(peer, received, source)
        await loop.sock_sendto(peer, received, source)
        for _ in range(2):
            reply = await asyncio.wait_for(driver.receive(), 1)
            self.assertIsInstance(reply, ReceivedFrame)
            self.assertEqual(reply.record, record)
            self.assertGreaterEqual(reply.at, handoffs[0])
        self.assertEqual(driver.settings()["local"][1], source[1])

    async def test_runner_accounts_for_reordering_duplicates_and_loss(self):
        loop = asyncio.get_running_loop()
        peer = self.peer()

        async def script():
            records = {}
            for _ in range(3):
                request, addr = await loop.sock_recvfrom(peer, 140)
                _, seq, _ = decode_atr(request)
                records[seq] = echo_atr(request)
            for data in (records[1], records[0], records[1]):
                await loop.sock_sendto(peer, data, addr)

        task = asyncio.create_task(script())
        try:
            clock = LoopClock()
            driver = UdpTransport("127.0.0.1", peer.getsockname()[1], clock)
            config = RunConfig(7, 16, 10, 1, Profile.UDP, software=True, message_count=3,
                               response_deadline_s=0.6)
            result = await run_benchmark(config, driver, clock)
            await asyncio.wait_for(task, 1)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        summary = summarize(result)
        self.assertEqual((summary["deadline_successes"], summary["missing"]), (2, 1))
        self.assertEqual((summary["duplicates"], summary["out_of_order"]), (1, 1))
