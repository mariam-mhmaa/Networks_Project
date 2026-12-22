import asyncio
import unittest
from unittest.mock import patch

from gateway.benchmark.atr import encode_atr
from gateway.benchmark.drivers.mqtt import MqttTransport, field, packet, publication, read_packet
from gateway.benchmark.transport import LoopClock, ReceivedFrame, RejectedFrame


class MqttTests(unittest.IsolatedAsyncioTestCase):
    async def test_receive_cancellation_wins_when_packet_arrives(self):
        driver = MqttTransport("127.0.0.1", 1884, LoopClock(), qos=0)
        reading = asyncio.Event()
        packet_ready = asyncio.get_running_loop().create_future()

        async def read():
            reading.set()
            return await packet_ready

        with patch.object(driver, "_read", read):
            receiving = asyncio.create_task(driver.receive())
            await reading.wait()
            packet_ready.set_result((0x30, field(driver.topic("diagnostic")) + b"ready boot=123"))
            receiving.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await receiving

    async def test_mid_packet_timeout_is_a_framing_error(self):
        wire = asyncio.StreamReader()
        wire.feed_data(b"\x30\x10")
        with self.assertRaisesRegex(OSError, "mid-packet"):
            await read_packet(wire, 0.01)

    async def test_qos_and_session_correlation(self):
        for qos in (0, 1):
            with self.subTest(qos=qos):
                await self.exchange(qos)

    async def exchange(self, qos):
        checked = asyncio.get_running_loop().create_future()
        published = []

        async def broker(reader, writer):
            async def output(*packets):
                writer.write(b"".join(packets))
                await writer.drain()

            try:
                header, body = await read_packet(reader, 1)
                self.assertEqual((header, body[7] & 2), (0x10, 2))
                await output(packet(0x20, b"\0\0"))
                header, body = await read_packet(reader, 1)
                self.assertEqual(header, 0x82)
                await output(packet(0x90, body[:2] + bytes([qos, 0])))
                header, body = await read_packet(reader, 1)
                topic, _, _ = publication(header, body)
                base = topic.rsplit(b"/", 1)[0]
                await output(packet(0x30, field(base + b"/diagnostic") + b"ready boot=123"))
                header, body = await read_packet(reader, 1)
                topic, identifier, record = publication(header, body)
                self.assertEqual(header, 0x30 | qos << 1)
                published.append(topic)
                if qos:
                    await output(packet(0x40, identifier.to_bytes(2, "big")))
                for flags, leaf in ((1, base + b"/response"), (0, b"stale/response"),
                                    (0, base + b"/response"), (8 * qos, base + b"/response")):
                    incoming_id = b"\0\7" if qos else b""
                    await output(packet(0x30 | qos << 1 | flags, field(leaf) + incoming_id + record))
                    if qos:
                        self.assertEqual(await read_packet(reader, 1), (0x40, incoming_id))
                self.assertEqual(await read_packet(reader, 1), (0xe0, b""))
                checked.set_result(None)
            except BaseException as exc:
                if not checked.done():
                    checked.set_exception(exc)
            finally:
                writer.close()
                await writer.wait_closed()

        server = await asyncio.start_server(broker, "127.0.0.1", 0)
        async with server:
            driver = MqttTransport("127.0.0.1", server.sockets[0].getsockname()[1], LoopClock(), qos=qos)
            await driver.connect()
            record = encode_atr(1, 1, 128)
            stamps = []
            await driver.send(record, stamps.append)
            for _ in range(2):
                self.assertIsInstance(await asyncio.wait_for(driver.receive(), 2), RejectedFrame)
            for _ in range(2):
                item = await asyncio.wait_for(driver.receive(), 2)
                self.assertIsInstance(item, ReceivedFrame)
                self.assertEqual(item.record, record)
                self.assertGreaterEqual(item.at, stamps[0])
            await driver.close()
            await asyncio.wait_for(checked, 2)
            self.assertTrue(published[0].endswith(b"/request"))
