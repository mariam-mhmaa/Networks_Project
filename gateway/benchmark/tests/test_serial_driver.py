from collections import deque
import threading
import unittest

from gateway.benchmark.atr import encode_atr
from gateway.benchmark.drivers.serial import SerialTransport
from gateway.benchmark.transport import LoopClock, ReceivedFrame, RejectedFrame
from gateway.production.framing import slip_encode


class FakePort:
    def __init__(self, chunks=()):
        self.chunks = deque(chunks)
        self.writes = []
        self.threads = []
        self.closed = False
        self.short_write = False

    @property
    def in_waiting(self):
        return len(self.chunks[0]) if self.chunks else 0

    def read(self, count):
        self.threads.append(threading.get_ident())
        if not self.chunks or not count:
            return b""
        data = self.chunks.popleft()
        if count < len(data):
            self.chunks.appendleft(data[count:])
        return data[:count]

    def write(self, wire):
        self.threads.append(threading.get_ident())
        self.writes.append(wire)
        return len(wire) - int(self.short_write)

    def close(self):
        self.closed = True
        self.threads.append(threading.get_ident())


class SerialTests(unittest.IsolatedAsyncioTestCase):
    async def test_buffered_frames_and_serial_io_handoff(self):
        clock = LoopClock()
        record = encode_atr(1, 192, 128)
        wire = slip_encode(record)
        fake = FakePort((wire[:2], wire[2:] + wire, b"\xc0\xdb\x00\xc0"))
        driver = SerialTransport("mock-device", clock)
        driver._open = lambda: fake
        await driver.connect()
        self.addAsyncCleanup(driver.close)
        with self.assertRaisesRegex(OSError, "already owns"):
            await driver.connect()

        before = clock.now()
        handoffs = []
        await driver.send(record, handoffs.append)
        first = await driver.receive()
        second = await driver.receive()
        rejected = await driver.receive()
        self.assertIsInstance(first, ReceivedFrame)
        self.assertEqual([first.record, second.record], [record, record])
        self.assertGreaterEqual(first.at, handoffs[0])
        self.assertGreaterEqual(handoffs[0], before)
        self.assertIsInstance(rejected, RejectedFrame)
        self.assertEqual(fake.writes, [wire])
        self.assertTrue(all(t != threading.get_ident() for t in fake.threads))

        await driver.close()
        self.assertTrue(fake.closed)
        fresh = FakePort((wire,))
        driver._open = lambda: fresh
        await driver.connect()
        self.assertEqual((await driver.receive()).record, record)

    async def test_short_write_has_no_handoff(self):
        fake = FakePort()
        fake.short_write = True
        driver = SerialTransport("mock-device", LoopClock())
        driver._open = lambda: fake
        await driver.connect()
        self.addAsyncCleanup(driver.close)
        handoffs = []
        with self.assertRaisesRegex(OSError, "short serial write"):
            await driver.send(encode_atr(1, 0, 16), handoffs.append)
        self.assertEqual(handoffs, [])
