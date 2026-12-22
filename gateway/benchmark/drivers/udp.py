"""One ATR per IPv4 datagram, with an exact remote endpoint check."""

import asyncio
import socket

from . import MAX_ATR, MIN_ATR
from .net import configure_buffers, resolve_ipv4, validate_endpoint
from ..transport import Clock, Handoff, ReceivedFrame, RejectedFrame


class UdpTransport:
    max_outstanding = None

    def __init__(self, host: str, port: int, clock: Clock, *, local_port: int = 0,
                 setup_timeout_s: float = 3.0, io_timeout_s: float = 1.0, buffer_bytes: int = 8192):
        validate_endpoint(host, port, setup_timeout_s, buffer_bytes)
        validate_endpoint(host, port, io_timeout_s, buffer_bytes)
        if type(local_port) is not int or not 0 <= local_port <= 65535:
            raise ValueError("UDP local port must be in 0..65535")
        self.host, self.port, self.clock = host, port, clock
        self.local_port, self.setup_timeout_s = local_port, setup_timeout_s
        self.io_timeout_s, self.buffer_bytes = io_timeout_s, buffer_bytes
        self._sock: socket.socket | None = None
        self._peer: tuple[str, int] | None = None
        self._actual: dict[str, object] = {}
        self._handoff = asyncio.Lock()

    def settings(self) -> dict[str, object]:
        return {"host": self.host, "port": self.port, "requested_local_port": self.local_port,
                "setup_timeout_s": self.setup_timeout_s, "io_timeout_s": self.io_timeout_s,
                "requested_buffer_bytes": self.buffer_bytes, "maximum_atr_bytes": MAX_ATR,
                "tx_boundary": "one complete datagram accepted by socket sendto",
                "rx_boundary": "one datagram extracted and source checked after pending handoff",
                **self._actual}

    async def connect(self) -> None:
        if self._sock is not None:
            raise OSError("UDP adapter is already bound")
        self._actual.clear()
        self._sock = sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setblocking(False)
        try:
            async with asyncio.timeout(self.setup_timeout_s):
                self._peer = await resolve_ipv4(self.host, self.port, socket.SOCK_DGRAM)
                self._actual.update(configure_buffers(sock, self.buffer_bytes))
                sock.bind(("0.0.0.0", self.local_port))
                self._actual.update(peer=self._peer, local=sock.getsockname())
        except TimeoutError as exc:
            await self.close()
            raise OSError("UDP setup timed out") from exc
        except BaseException:
            await self.close()
            raise

    async def send(self, record: bytes, on_sent: Handoff) -> None:
        sock, peer = self._sock, self._peer
        if sock is None or peer is None or not MIN_ATR <= len(record) <= MAX_ATR:
            raise OSError("UDP is closed or the ATR size is invalid")
        async with self._handoff:
            try:
                async with asyncio.timeout(self.io_timeout_s):
                    sent = await asyncio.get_running_loop().sock_sendto(sock, record, peer)
            except TimeoutError as exc:
                raise OSError("UDP send timed out") from exc
            if sent != len(record):
                raise OSError("short UDP send")
            on_sent(self.clock.now())

    async def receive(self) -> ReceivedFrame | RejectedFrame:
        sock = self._sock
        if sock is None:
            raise OSError("UDP adapter is closed")
        # Fit any IPv4 datagram so Windows does not raise WSAEMSGSIZE for truncation.
        record, source = await asyncio.get_running_loop().sock_recvfrom(sock, 65536)
        async with self._handoff:
            at = self.clock.now()
            if source != self._peer:
                return RejectedFrame(at, f"unexpected UDP source {source[0]}:{source[1]}", record[:MAX_ATR])
            if not MIN_ATR <= len(record) <= MAX_ATR:
                return RejectedFrame(at, f"invalid UDP datagram size {len(record)}", record[:MAX_ATR])
            return ReceivedFrame(record, at)

    async def close(self) -> None:
        sock, self._sock = self._sock, None
        self._peer = None
        if sock is not None:
            sock.close()
