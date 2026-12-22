import asyncio
import struct
import unittest
from unittest.mock import patch

from gateway.benchmark.atr import encode_atr
from gateway.benchmark.drivers.modbus import ModbusTransport, decode_snapshot, staging
from gateway.benchmark.transport import LoopClock


def snapshot(record, token, seq):
    return struct.pack(">HIHI", 2, token, len(record), seq) + record.ljust(138, b"\0")


class ModbusTests(unittest.IsolatedAsyncioTestCase):
    async def test_waiting_receiver_can_drain_result_before_next_send(self):
        transport = ModbusTransport("127.0.0.1", 1502, LoopClock())
        records = [encode_atr(1, seq, 16) for seq in range(2)]
        delivered = []

        async def receive():
            for _ in records:
                delivered.append((await transport.receive()).record)

        async def write(address, values, on_sent=None):
            if on_sent is not None:
                on_sent(transport.clock.now())

        async def read(address, count):
            seq = transport._token - 1
            return snapshot(records[seq], transport._token, seq)

        receiver = asyncio.create_task(receive())
        try:
            await asyncio.sleep(0)
            with patch.object(transport, "_write", write), patch.object(transport, "_read", read):
                for record in records:
                    await transport.send(record, lambda timestamp: None)
            await asyncio.wait_for(receiver, 1)
            self.assertEqual(delivered, records)
        finally:
            receiver.cancel()
            await asyncio.gather(receiver, return_exceptions=True)

    def test_register_encoding_and_stale_snapshot(self):
        record = encode_atr(2, 256, 128)
        self.assertEqual(staging(record), b"\0\x8a" + record)
        self.assertEqual(decode_snapshot(snapshot(record, 8, 256), 9, 256), (0, b""))
        self.assertEqual(decode_snapshot(snapshot(record, 9, 256), 9, 256), (2, record))
        with self.assertRaises(OSError):
            decode_snapshot(snapshot(record, 9, 255), 9, 256)

    async def test_handoff_and_completion_include_write_and_read(self):
        record = encode_atr(1, 4, 128)
        seen = []

        async def server(reader, writer):
            stored = 0
            try:
                while True:
                    transaction, _, size, unit = struct.unpack(">HHHB", await reader.readexactly(7))
                    pdu = await reader.readexactly(size - 1)
                    address = int.from_bytes(pdu[1:3], "big")
                    seen.append(address)
                    if address == 176:
                        reply = b"\x03\x10" + bytes(16)
                    elif address in (0, 80):
                        if address == 80:
                            stored = int.from_bytes(pdu[6:], "big")
                        reply = pdu[:5]
                    else:
                        token = stored if seen.count(96) > 1 else stored - 1
                        reply = b"\x03\x96" + snapshot(record, token, 4)
                    writer.write(struct.pack(">HHHB", transaction, 0, len(reply) + 1, unit) + reply)
                    await writer.drain()
            except asyncio.IncompleteReadError:
                pass
            finally:
                writer.close()
                await writer.wait_closed()

        async with await asyncio.start_server(server, "127.0.0.1", 0) as fixture:
            transport = ModbusTransport("127.0.0.1", fixture.sockets[0].getsockname()[1], LoopClock())
            await transport.connect()
            try:
                stamps = []
                await transport.send(record, stamps.append)
                response = await asyncio.wait_for(transport.receive(), 1)
                self.assertEqual(response.record, record)
                self.assertGreaterEqual(response.at, stamps[0])
                self.assertEqual(seen, [176, 0, 80, 96, 96])
            finally:
                await transport.close()
