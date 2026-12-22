"""Bounded MQTT 3.1.1 benchmark client for an isolated broker."""

import asyncio
import os
import re
import secrets

from .net import validate_endpoint
from ..transport import Clock, Handoff, LinkNotice, ReceivedFrame, RejectedFrame

LIMIT = 512
WINDOW = 32
KEEPALIVE = 30


def field(value: bytes) -> bytes:
    return len(value).to_bytes(2, "big") + value


def packet(header: int, body: bytes = b"", *, limit: int = LIMIT) -> bytes:
    size = len(body)
    if size > limit or size >= 16384:
        raise ValueError("MQTT packet exceeds benchmark limit")
    length = bytes([size]) if size < 128 else bytes([size % 128 | 128, size // 128])
    return bytes([header]) + length + body


async def read_packet(reader: asyncio.StreamReader, timeout: float, *, limit: int = LIMIT) -> tuple[int, bytes]:
    header = (await reader.readexactly(1))[0]
    try:
        async with asyncio.timeout(timeout):
            size = (await reader.readexactly(1))[0]
            if size & 128:
                high = (await reader.readexactly(1))[0]
                if not 1 <= high <= min(127, limit // 128):
                    raise OSError("invalid MQTT remaining length")
                size = size % 128 + 128 * high
            if size > limit:
                raise OSError("MQTT packet exceeds benchmark limit")
            return header, await reader.readexactly(size)
    except TimeoutError as exc:
        raise OSError("MQTT receive timed out mid-packet") from exc


def publication(header: int, body: bytes) -> tuple[bytes, int | None, bytes]:
    qos = (header >> 1) & 3
    size = int.from_bytes(body[:2], "big")
    offset = 2 + size
    if not size or qos > 1 or len(body) < offset + 2 * qos:
        raise OSError("invalid MQTT publication")
    identifier = int.from_bytes(body[offset:offset + 2], "big") if qos else None
    if identifier == 0:
        raise OSError("invalid MQTT packet identifier")
    return body[2:offset], identifier, body[offset + 2 * qos:]


class MqttTransport:
    max_outstanding = WINDOW

    def __init__(self, host: str, port: int, clock: Clock, *, qos: int,
                 device: str = "a", connect_timeout_s: float = 3, io_timeout_s: float = 1):
        validate_endpoint(host, port, connect_timeout_s, 8192)
        validate_endpoint(host, port, io_timeout_s, 8192)
        if qos not in (0, 1) or re.fullmatch(r"[a-zA-Z0-9_-]{1,24}", device) is None:
            raise ValueError("invalid benchmark MQTT QoS or device name")
        self.host, self.port, self.clock = host, port, clock
        self.qos, self.device = qos, device
        self.connect_timeout_s, self.io_timeout_s = connect_timeout_s, io_timeout_s
        self.client_id = "mctgw" + secrets.token_hex(8)
        self.session = ""
        self.sessions: list[str] = []
        self.ready: list[str] = []
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._lock = asyncio.Lock()
        self._pending: set[int] = set()
        self._next_id = 1

    def topic(self, leaf: str) -> bytes:
        return f"mct431/bench/v1/{self.device}/q{self.qos}/{self.session}/{leaf}".encode("ascii")

    def settings(self) -> dict[str, object]:
        return {"broker": self.host, "port": self.port, "device": self.device,
                "qos": self.qos, "client_id": self.client_id, "sessions": self.sessions,
                "clean_session": True, "retain": False, "keepalive_s": KEEPALIVE,
                "connect_timeout_s": self.connect_timeout_s, "io_timeout_s": self.io_timeout_s,
                "readiness": self.ready, "username_configured": "MCT431_MQTT_USERNAME" in os.environ,
                "tx_boundary": "PUBLISH drained to local socket", "rx_boundary": "application PUBLISH parsed"}

    async def _write(self, wire: bytes, on_sent: Handoff | None = None) -> None:
        async with self._lock:
            if self._writer is None:
                raise OSError("MQTT session is closed")
            self._writer.write(wire)
            async with asyncio.timeout(self.io_timeout_s):
                await self._writer.drain()
            if on_sent is not None:
                on_sent(self.clock.now())

    async def _read(self) -> tuple[int, bytes]:
        if self._reader is None:
            raise OSError("MQTT session is closed")
        try:
            return await read_packet(self._reader, self.io_timeout_s)
        except asyncio.IncompleteReadError as exc:
            raise OSError("MQTT broker disconnected") from exc

    async def connect(self) -> None:
        if self._writer is not None:
            raise OSError("MQTT session already open")
        user = os.environ.get("MCT431_MQTT_USERNAME")
        password = os.environ.get("MCT431_MQTT_PASSWORD")
        if password is not None and user is None:
            raise OSError("MQTT password requires a username")
        self.session = secrets.token_hex(12)
        self.sessions.append(self.session)
        self._pending.clear()
        self._next_id = 2
        flags = 2 | (128 if user is not None else 0) | (64 if password is not None else 0)
        auth = b"".join(field(item.encode()) for item in (user, password) if item is not None)
        try:
            async with asyncio.timeout(self.connect_timeout_s):
                self._reader, self._writer = await asyncio.open_connection(self.host, self.port, limit=2048)
                await self._write(packet(0x10, b"\x00\x04MQTT\x04" + bytes([flags, 0, KEEPALIVE]) +
                                         field(self.client_id.encode()) + auth))
                if await self._read() != (0x20, b"\0\0"):
                    raise OSError("MQTT broker refused clean session")
                topics = field(self.topic("response")) + bytes([self.qos]) + field(self.topic("diagnostic")) + b"\0"
                await self._write(packet(0x82, b"\0\1" + topics))
                if await self._read() != (0x90, b"\0\1" + bytes([self.qos, 0])):
                    raise OSError("MQTT broker did not grant requested subscriptions")
                await self._write(packet(0x30, field(self.topic("probe")) + b"ready"))
                while True:
                    item = await self.receive()
                    if isinstance(item, LinkNotice) and item.detail.startswith("ready "):
                        self.ready.append(item.detail)
                        return
        except BaseException:
            await self.close()
            raise

    async def send(self, record: bytes, on_sent: Handoff) -> None:
        identifier = b""
        if self.qos:
            if len(self._pending) >= WINDOW:
                raise OSError("MQTT PUBACK window full")
            while self._next_id in self._pending:
                self._next_id = self._next_id % 65535 + 1
            self._pending.add(self._next_id)
            identifier = self._next_id.to_bytes(2, "big")
            self._next_id = self._next_id % 65535 + 1
        try:
            await self._write(packet(0x30 | self.qos << 1, field(self.topic("request")) + identifier + record),
                              on_sent)
        except OSError:
            await self.close()
            raise

    async def receive(self) -> ReceivedFrame | RejectedFrame | LinkNotice:
        while True:
            try:
                # Keep reads in this task so cancellation can stop the receiver during reconnect.
                async with asyncio.timeout(KEEPALIVE / 2):
                    header, body = await self._read()
            except TimeoutError:
                await self._write(packet(0xc0))
                async with asyncio.timeout(self.io_timeout_s):
                    header, body = await self._read()
            if header == 0xd0 and not body:
                continue
            if header == 0x40 and len(body) == 2:
                identifier = int.from_bytes(body, "big")
                if identifier not in self._pending:
                    raise OSError("unexpected MQTT PUBACK")
                self._pending.remove(identifier)
                continue
            if header >> 4 != 3:
                raise OSError("unexpected MQTT packet")
            topic, identifier, data = publication(header, body)
            # Serialize delivery with a concurrent PUBLISH handoff before taking the timestamp.
            async with self._lock:
                at = self.clock.now()
            if identifier is not None:
                await self._write(packet(0x40, identifier.to_bytes(2, "big")))
            if header & 1:
                return RejectedFrame(at, "retained MQTT publication", data)
            if topic == self.topic("diagnostic"):
                return LinkNotice("diagnostic", data.decode("ascii", errors="replace"))
            if topic != self.topic("response") or (header >> 1 & 3) != self.qos:
                return RejectedFrame(at, "wrong MQTT topic or QoS", data)
            return ReceivedFrame(data, at)

    async def close(self) -> None:
        writer, self._writer = self._writer, None
        self._reader = None
        self._pending.clear()
        if writer is not None:
            try:
                writer.write(packet(0xe0))
                writer.close()
                await asyncio.wait_for(writer.wait_closed(), self.io_timeout_s)
            except (OSError, TimeoutError):
                writer.transport.abort()
