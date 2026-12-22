import asyncio
import socket
import struct
import unittest

from gateway.benchmark.diagnostics import MAGIC, SIZE, compare_samples, decode_sample, sample


class DiagnosticsTests(unittest.IsolatedAsyncioTestCase):
    async def test_localhost_nonce_and_boot_counters(self):
        loop = asyncio.get_running_loop()
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as peer:
            peer.bind(("127.0.0.1", 0))
            peer.setblocking(False)

            async def fixture():
                wire, address = await loop.sock_recvfrom(peer, 120)
                self.assertEqual((len(wire), wire[:4]), (SIZE, MAGIC))
                values = [123, 1, 4, 8, 0, 1] + [0] * 16
                await loop.sock_sendto(peer, b"nope" + wire[4:12] + struct.pack(">22I", *values), address)
                await loop.sock_sendto(peer, wire[:12] + struct.pack(">22I", *values), address)

            task = asyncio.create_task(fixture())
            data = await sample("127.0.0.1", peer.getsockname()[1])
            await asyncio.wait_for(task, 1)
        self.assertEqual(data["boot_id"], "0000007b")
        self.assertEqual(data["counters"]["serial"]["invalid"], 8)
        after = {"boot_id": data["boot_id"], "counters": {"serial": {"valid": 9, "invalid": 10,
                                                                    "framing": 0, "tx_errors": 1}}}
        self.assertEqual(compare_samples(data, after)["counter_delta"]["serial"]["invalid"], 2)
        self.assertEqual(compare_samples(data, {**after, "boot_id": "different"})["counter_delta"], {})
        self.assertEqual(compare_samples(data, {**after, "boot_id": "different"})["boot_evidence"], "reboot_observed")
        with self.assertRaises(ValueError):
            decode_sample(b"bad", b"challenge")
