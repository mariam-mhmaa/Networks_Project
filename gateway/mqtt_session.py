"""Clean, bounded MQTT 3.1.1 sessions for production adapters."""

import asyncio
from dataclasses import dataclass
import os
import ssl

from gateway.benchmark.drivers.mqtt import field, packet, publication, read_packet


@dataclass(frozen=True)
class Publication:
    topic: str
    payload: bytes
    retained: bool
    qos: int


class Session:
    """The caller owns one receive loop and application correlation."""

    def __init__(self, host, port, client_id, *, credential_prefix, ca=None, timeout=1.0, limit=8192):
        if not host or not 1 <= port <= 65535 or not timeout > 0:
            raise ValueError("invalid MQTT endpoint or timeout")
        self.host, self.port, self.client_id = host, port, client_id
        self.prefix, self.timeout, self.limit = credential_prefix, timeout, limit
        self.ssl = ssl.create_default_context(cafile=ca) if ca else None
        self.reader = self.writer = None
        self.send_lock = asyncio.Lock()
        self.pending = set()
        self.next_id = 1

    def is_closing(self):
        return self.writer is None or self.writer.is_closing()

    async def _write(self, header, body=b""):
        if self.is_closing():
            raise OSError("MQTT connection closed")
        self.writer.write(packet(header, body, limit=self.limit))
        async with asyncio.timeout(self.timeout):
            await self.writer.drain()

    async def _read(self):
        if self.reader is None:
            raise OSError("MQTT connection closed")
        try:
            return await read_packet(self.reader, self.timeout, limit=self.limit)
        except asyncio.IncompleteReadError as exc:
            raise OSError("MQTT broker disconnected") from exc

    async def connect(self, subscriptions):
        username = os.environ.get(self.prefix + "_USERNAME")
        password = os.environ.get(self.prefix + "_PASSWORD")
        if not username or not password:
            raise OSError(f"Set {self.prefix}_USERNAME and {self.prefix}_PASSWORD")
        self.pending.clear()
        self.next_id = 2
        try:
            async with asyncio.timeout(self.timeout):
                self.reader, self.writer = await asyncio.open_connection(
                    self.host, self.port, ssl=self.ssl, limit=2 * self.limit)
                await self._write(0x10, b"\0\x04MQTT\x04\xc2\0\x1e" + field(self.client_id.encode())
                                  + field(username.encode()) + field(password.encode()))
                header, body = await self._read()
                if header != 0x20 or body != b"\0\0":
                    raise OSError("MQTT broker refused authenticated clean session")
                if subscriptions:
                    topics = b"".join(field(topic.encode()) + bytes([qos]) for topic, qos in subscriptions)
                    await self._write(0x82, b"\0\1" + topics)
                    header, body = await self._read()
                    if header != 0x90 or body != b"\0\1" + bytes(qos for _, qos in subscriptions):
                        raise OSError("MQTT broker refused requested subscription QoS")
        except BaseException:
            await self.close()
            raise

    async def publish(self, topic, payload, qos=1):
        async with self.send_lock:
            identifier = b""
            if qos:
                if len(self.pending) >= 32:
                    raise OSError("MQTT publication window full")
                while self.next_id in self.pending:
                    self.next_id = self.next_id % 65535 + 1
                self.pending.add(self.next_id)
                identifier = self.next_id.to_bytes(2, "big")
                self.next_id = self.next_id % 65535 + 1
            await self._write(0x30 | qos << 1, field(topic.encode()) + identifier + payload)

    async def receive(self):
        while True:
            try:
                # Keep the read in the cancellable receiver task.
                async with asyncio.timeout(12):
                    header, body = await self._read()
            except TimeoutError:
                async with self.send_lock:
                    await self._write(0xc0)
                async with asyncio.timeout(self.timeout):
                    header, body = await self._read()
            if header == 0xd0 and not body:
                continue
            if header == 0x40 and len(body) == 2:
                if int.from_bytes(body, "big") not in self.pending:
                    raise OSError("unexpected MQTT PUBACK")
                self.pending.remove(int.from_bytes(body, "big"))
                continue
            if header >> 4 != 3:
                raise OSError("unexpected MQTT production frame")
            topic, identifier, payload = publication(header, body)
            if identifier is not None:
                async with self.send_lock:
                    await self._write(0x40, identifier.to_bytes(2, "big"))
            try:
                return Publication(topic.decode("utf-8"), payload, bool(header & 1), (header >> 1) & 3)
            except UnicodeError as exc:
                raise OSError("invalid MQTT topic encoding") from exc

    async def close(self):
        writer, self.writer = self.writer, None
        self.reader = None
        self.pending.clear()
        if writer is not None:
            writer.close()
            try:
                async with asyncio.timeout(self.timeout):
                    await writer.wait_closed()
            except (OSError, TimeoutError):
                writer.transport.abort()
