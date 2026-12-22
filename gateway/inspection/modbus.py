"""Inspection-specific Modbus mailbox carrying complete station envelopes."""

import asyncio
import struct

from gateway.benchmark.drivers.modbus import ModbusTransport
from gateway.benchmark.transport import LoopClock
from .wire import MAX_PAYLOAD, ProtocolError, decode

CHUNK = 224


class Mailbox(ModbusTransport):
    def __init__(self, host, port):
        super().__init__(host, port, LoopClock(), io_timeout_s=0.4)
        self.bus = asyncio.Lock()
        self.token = 0

    def is_closing(self):
        return self._writer is None or self._writer.is_closing()

    async def connect(self):
        self.token = 0
        try:
            self._reader, self._writer = await asyncio.wait_for(
                asyncio.open_connection(self.host, self.port, limit=1024), 0.6)
        except BaseException:
            await self.close()
            raise

    async def write(self, body):
        if not 1 <= len(body) <= MAX_PAYLOAD:
            raise ProtocolError("invalid inspection mailbox request size")
        async with self.bus:
            self.token += 1
            try:
                await self._write(0, struct.pack(">IH", self.token, len(body)))
                for offset in range(0, len(body), CHUNK):
                    chunk = body[offset:offset + CHUNK]
                    await self._write(16 + offset // 2, chunk + (b"\0" if len(chunk) % 2 else b""))
                await self._write(600, struct.pack(">I", self.token))
            except (OSError, asyncio.CancelledError):
                await self.close()
                raise

    async def read(self):
        while True:
            async with self.bus:
                token, size = struct.unpack(">IH", await self._read(640, 3))
                if token:
                    if not 1 <= size <= MAX_PAYLOAD:
                        raise ProtocolError("invalid inspection mailbox response size")
                    body = bytearray()
                    for offset in range(0, size, CHUNK):
                        count = min(CHUNK, size - offset)
                        body.extend((await self._read(656 + offset // 2, (count + 1) // 2))[:count])
                    message = decode(body)
                    await self._write(1200, struct.pack(">I", token))
                    return message
            await asyncio.sleep(0.015)
