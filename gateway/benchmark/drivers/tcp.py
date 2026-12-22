"""Persistent TCP connection carrying four-byte lengths and bounded ATRs."""

import asyncio
import socket

from . import MAX_ATR, MIN_ATR
from .net import configure_buffers, resolve_ipv4, validate_endpoint
from ..transport import Clock, Handoff, ReceivedFrame, RejectedFrame


class TcpTransport:
    max_outstanding = None

    def __init__(self, host: str, port: int, clock: Clock, *, connect_timeout_s: float = 3.0,
                 io_timeout_s: float = 1.0, buffer_bytes: int = 8192, nodelay: bool = True):
        validate_endpoint(host, port, connect_timeout_s, buffer_bytes)
        validate_endpoint(host, port, io_timeout_s, buffer_bytes)
        self.host, self.port, self.clock = host, port, clock
        self.connect_timeout_s, self.io_timeout_s = connect_timeout_s, io_timeout_s
        self.buffer_bytes, self.nodelay = buffer_bytes, nodelay
        self._sock: socket.socket | None = None
        self._handoff = asyncio.Lock()
        self._actual: dict[str, object] = {}

    def settings(self) -> dict[str, object]:
        return {"host": self.host, "port": self.port, "connect_timeout_s": self.connect_timeout_s,
                "io_timeout_s": self.io_timeout_s, "requested_buffer_bytes": self.buffer_bytes,
                "tcp_nodelay": self.nodelay, "maximum_atr_bytes": MAX_ATR,
                "socket_profile": "nodelay" if self.nodelay else "nagle",
                "tx_boundary": "complete framed record accepted by socket sendall",
                "rx_boundary": "complete framed record extracted after pending handoff",
                **self._actual}

    async def connect(self) -> None:
        if self._sock is not None:
            raise OSError("TCP adapter is already connected")
        self._actual.clear()
        self._sock = sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setblocking(False)
        try:
            async with asyncio.timeout(self.connect_timeout_s):
                remote = await resolve_ipv4(self.host, self.port, socket.SOCK_STREAM)
                self._actual.update(configure_buffers(sock, self.buffer_bytes))
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, int(self.nodelay))
                await asyncio.get_running_loop().sock_connect(sock, remote)
                self._actual.update(peer=remote, local=sock.getsockname())
        except TimeoutError as exc:
            await self.close()
            raise OSError("TCP connection timed out") from exc
        except BaseException:
            await self.close()
            raise

    async def send(self, record: bytes, on_sent: Handoff) -> None:
        sock = self._sock
        if sock is None or not MIN_ATR <= len(record) <= MAX_ATR:
            raise OSError("TCP is closed or the ATR size is invalid")
        frame = len(record).to_bytes(4, "big") + record
        async with self._handoff:
            try:
                async with asyncio.timeout(self.io_timeout_s):
                    await asyncio.get_running_loop().sock_sendall(sock, frame)
                on_sent(self.clock.now())
            except TimeoutError as exc:
                await self.close()
                raise OSError("TCP send timed out") from exc
            except (OSError, asyncio.CancelledError):
                await self.close()
                raise

    @staticmethod
    async def _read_exact(sock: socket.socket, size: int) -> bytes:
        data = bytearray()
        while len(data) < size:
            chunk = await asyncio.get_running_loop().sock_recv(sock, size - len(data))
            if not chunk:
                raise OSError("TCP peer disconnected")
            data.extend(chunk)
        return bytes(data)

    async def receive(self) -> ReceivedFrame | RejectedFrame:
        sock = self._sock
        if sock is None:
            raise OSError("TCP adapter is closed")
        try:
            first = await self._read_exact(sock, 1)
            async with asyncio.timeout(self.io_timeout_s):
                prefix = first + await self._read_exact(sock, 3)
                size = int.from_bytes(prefix, "big")
                if not MIN_ATR <= size <= MAX_ATR:
                    await self.close()
                    return RejectedFrame(self.clock.now(), f"invalid TCP length {size}", prefix)
                record = await self._read_exact(sock, size)
        except TimeoutError as exc:
            await self.close()
            raise OSError("TCP receive timed out mid-frame") from exc
        except OSError:
            await self.close()
            raise
        async with self._handoff:
            return ReceivedFrame(record, self.clock.now())

    async def close(self) -> None:
        sock, self._sock = self._sock, None
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            sock.close()
