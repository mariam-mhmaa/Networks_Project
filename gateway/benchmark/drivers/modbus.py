"""Serialized FC 03/16 Modbus TCP exchange for the benchmark register map."""

import asyncio
import math
import secrets
import struct

from . import MAX_ATR, MIN_ATR
from .net import validate_endpoint
from ..transport import Clock, Handoff, LinkNotice, ReceivedFrame

STAGING = 0
COMMIT = 80
RESPONSE = 96
COUNTERS = 176
RESPONSE_WORDS = 75


def staging(record: bytes) -> bytes:
    if not MIN_ATR <= len(record) <= MAX_ATR:
        raise ValueError("invalid Modbus ATR size")
    return struct.pack(">H", len(record)) + record.ljust(MAX_ATR, b"\0")


def decode_snapshot(block: bytes, token: int, seq: int) -> tuple[int, bytes]:
    if len(block) != 2 * RESPONSE_WORDS:
        raise OSError("invalid Modbus response block length")
    state, observed_token, size, observed_seq = struct.unpack_from(">HIHI", block)
    if observed_token != token or state in (0, 1):
        return 0, b""
    if state not in (2, 3) or observed_seq != seq:
        raise OSError("invalid Modbus completion status or sequence")
    if state == 3 and size == 0:
        return state, b""
    if state != 2 or not MIN_ATR <= size <= MAX_ATR:
        raise OSError("invalid Modbus response ATR length")
    return state, block[12:12 + size]


class ModbusTransport:
    max_outstanding = 1

    def __init__(self, host: str, port: int, clock: Clock, *, connect_timeout_s: float = 3,
                 io_timeout_s: float = 1, poll_s: float = 0.01):
        validate_endpoint(host, port, connect_timeout_s, 8192)
        validate_endpoint(host, port, io_timeout_s, 8192)
        if not math.isfinite(poll_s) or not 0 < poll_s <= io_timeout_s:
            raise ValueError("invalid Modbus polling interval")
        self.host, self.port, self.clock = host, port, clock
        self.connect_timeout_s, self.io_timeout_s, self.poll_s = connect_timeout_s, io_timeout_s, poll_s
        self._transaction = 0
        self._token = 0
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._results: asyncio.Queue[ReceivedFrame | LinkNotice] = asyncio.Queue(maxsize=1)
        self._lock = asyncio.Lock()
        self.readiness: list[dict[str, int]] = []

    def settings(self) -> dict[str, object]:
        return {"host": self.host, "port": self.port, "unit": 1, "poll_s": self.poll_s,
                "connect_timeout_s": self.connect_timeout_s, "transaction_deadline_s": self.io_timeout_s,
                "readiness_counters": self.readiness, "transactions_in_flight": 1,
                "tx_boundary": "initial FC16 request drained to local socket",
                "rx_boundary": "matching committed FC03 response block extracted"}

    async def _exchange(self, pdu: bytes, on_sent: Handoff | None = None) -> bytes:
        if self._writer is None or self._reader is None:
            raise OSError("Modbus socket closed")
        self._transaction = self._transaction % 65535 + 1
        self._writer.write(struct.pack(">HHHB", self._transaction, 0, len(pdu) + 1, 1) + pdu)
        try:
            async with asyncio.timeout(self.io_timeout_s):
                await self._writer.drain()
                if on_sent is not None:
                    on_sent(self.clock.now())
                transaction, protocol, size, unit = struct.unpack(">HHHB", await self._reader.readexactly(7))
                if transaction != self._transaction or protocol or unit != 1 or not 2 <= size <= 254:
                    raise OSError("invalid or stale Modbus MBAP response")
                reply = await self._reader.readexactly(size - 1)
                if reply[0] == pdu[0] | 128 and len(reply) == 2:
                    raise OSError(f"Modbus exception {reply[1]}")
                if reply[0] != pdu[0]:
                    raise OSError("wrong Modbus function")
                return reply
        except asyncio.IncompleteReadError as exc:
            raise OSError("Modbus server disconnected") from exc

    async def _write(self, address: int, values: bytes, on_sent: Handoff | None = None) -> None:
        block = struct.pack(">HH", address, len(values) // 2)
        reply = await self._exchange(b"\x10" + block + bytes([len(values)]) + values, on_sent)
        if reply != b"\x10" + block:
            raise OSError("wrong Modbus write acknowledgement")

    async def _read(self, address: int, count: int) -> bytes:
        reply = await self._exchange(struct.pack(">BHH", 3, address, count))
        if len(reply) != 2 + 2 * count or reply[1] != 2 * count:
            raise OSError("wrong Modbus byte count")
        return reply[2:]

    async def connect(self) -> None:
        if self._writer is not None:
            raise OSError("Modbus socket already connected")
        self._token = secrets.randbits(30)
        self._results = asyncio.Queue(maxsize=1)
        try:
            async with asyncio.timeout(self.connect_timeout_s):
                self._reader, self._writer = await asyncio.open_connection(self.host, self.port, limit=1024)
                counters = struct.unpack(">IIII", await self._read(COUNTERS, 8))
                self.readiness.append(dict(zip(("valid", "invalid", "framing", "tx_errors"), counters)))
        except BaseException:
            await self.close()
            raise

    async def send(self, record: bytes, on_sent: Handoff) -> None:
        async with self._lock:
            if self._results.full():
                raise OSError("Modbus result mailbox full")
            self._token += 1
            seq = int.from_bytes(record[2:6], "big")
            try:
                async with asyncio.timeout(self.io_timeout_s):
                    await self._write(STAGING, staging(record), on_sent)
                    await self._write(COMMIT, struct.pack(">I", self._token))
                    while True:
                        block = await self._read(RESPONSE, RESPONSE_WORDS)
                        state, response = decode_snapshot(block, self._token, seq)
                        if state:
                            break
                        await asyncio.sleep(self.poll_s)
                    if state == 3:
                        counts = struct.unpack(">IIII", await self._read(COUNTERS, 8))
                        item = LinkNotice("diagnostic", f"rejected_atr seq={seq} invalid={counts[1]}")
                    else:
                        item = ReceivedFrame(response, self.clock.now())
                    self._results.put_nowait(item)
                # Let the waiting receiver take this result before a due send slot can run.
                await asyncio.sleep(0)
            except (OSError, asyncio.CancelledError):
                await self.close()
                raise

    async def receive(self) -> ReceivedFrame | LinkNotice:
        return await self._results.get()

    async def close(self) -> None:
        writer, self._writer = self._writer, None
        self._reader = None
        if writer is not None:
            writer.close()
            try:
                await asyncio.wait_for(writer.wait_closed(), self.io_timeout_s)
            except (OSError, TimeoutError):
                writer.transport.abort()
