"""One-owner USB UART adapter with off-loop SLIP framing and serial I/O."""

import asyncio
from collections import deque
from concurrent.futures import ThreadPoolExecutor
import math
import os
import time

from gateway.production.framing import SlipDecoder, slip_encode

from . import MAX_ATR, MIN_ATR
from ..transport import Clock, Handoff, ReceivedFrame, RejectedFrame


class SerialTransport:
    max_outstanding = None
    read_size = 256
    read_timeout_s = 0.002

    def __init__(self, port: str, clock: Clock, *, baud: int = 115200,
                 write_timeout_s: float = 1.0, settle_s: float = 1.0):
        if not port or type(baud) is not int or not 1200 <= baud <= 1000000:
            raise ValueError("provide a serial device and baud in 1200..1000000")
        if not math.isfinite(write_timeout_s) or write_timeout_s <= 0:
            raise ValueError("serial write timeout must be finite and positive")
        if not math.isfinite(settle_s) or settle_s < 0:
            raise ValueError("serial settle time must be finite and nonnegative")
        self.device, self.clock, self.baud = port, clock, baud
        self.write_timeout_s, self.settle_s = write_timeout_s, settle_s
        self._port = None
        self._worker: ThreadPoolExecutor | None = None
        self._decoder = SlipDecoder()
        self._pending: deque[ReceivedFrame | RejectedFrame] = deque()

    def settings(self) -> dict[str, object]:
        return {"port": self.device, "baud": self.baud, "format": "8N1", "exclusive": True,
                "read_timeout_s": self.read_timeout_s, "write_timeout_s": self.write_timeout_s,
                "settle_s": self.settle_s, "read_chunk_bytes": self.read_size,
                "tx_boundary": "complete SLIP frame accepted by serial write",
                "rx_boundary": "complete SLIP frame extracted from serial read"}

    def _open(self):
        try:
            import serial
        except ImportError as exc:
            raise OSError("USB serial requires pyserial from requirements.txt") from exc
        port = serial.Serial(baudrate=self.baud, timeout=self.read_timeout_s,
                             write_timeout=self.write_timeout_s, exclusive=True)
        port.port = self.device
        port.dtr = port.rts = False
        port.open()
        try:
            if os.name == "posix":
                import fcntl
                import termios
                fcntl.ioctl(port.fileno(), termios.TIOCEXCL)
            time.sleep(self.settle_s)
            port.reset_input_buffer()
        except BaseException:
            port.close()
            raise
        return port

    async def connect(self) -> None:
        if self._worker is not None:
            raise OSError("serial adapter already owns a device")
        self._worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="benchmark-serial")
        self._decoder = SlipDecoder()
        self._pending.clear()
        # Install the handle from the worker so cleanup can see it even when
        # the caller is cancelled while open/settle is still in progress.
        def open_device() -> None:
            self._port = self._open()
        await asyncio.get_running_loop().run_in_executor(self._worker, open_device)

    async def send(self, record: bytes, on_sent: Handoff) -> None:
        if not MIN_ATR <= len(record) <= MAX_ATR:
            raise OSError("invalid serial ATR size")
        loop = asyncio.get_running_loop()
        wire = slip_encode(record)
        if self._worker is None or self._port is None:
            raise OSError("serial adapter is closed")

        def write() -> None:
            if self._port.write(wire) != len(wire):
                raise OSError("short serial write")
            loop.call_soon_threadsafe(on_sent, self.clock.now())

        await loop.run_in_executor(self._worker, write)

    def _read(self) -> list[ReceivedFrame | RejectedFrame]:
        # A one-byte read avoids waiting for a full chunk when traffic is sparse.
        first = self._port.read(1)
        if not first:
            return []
        chunk = first + self._port.read(min(self._port.in_waiting, self.read_size - 1))
        before = self._decoder.rejected
        frames = self._decoder.feed(chunk)
        at = self.clock.now()
        items: list[ReceivedFrame | RejectedFrame] = [
            ReceivedFrame(frame, at) if MIN_ATR <= len(frame) <= MAX_ATR
            else RejectedFrame(at, "invalid serial ATR size", frame)
            for frame in frames
        ]
        items.extend(RejectedFrame(at, "malformed SLIP frame")
                     for _ in range(self._decoder.rejected - before))
        return items

    async def receive(self) -> ReceivedFrame | RejectedFrame:
        if self._worker is None or self._port is None:
            raise OSError("serial adapter is closed")
        while not self._pending:
            items = await asyncio.get_running_loop().run_in_executor(self._worker, self._read)
            self._pending.extend(items)
        return self._pending.popleft()

    async def close(self) -> None:
        worker, self._worker = self._worker, None
        if worker is None:
            return

        def close_device() -> None:
            port, self._port = self._port, None
            if port is not None:
                port.close()

        try:
            await asyncio.get_running_loop().run_in_executor(worker, close_device)
        finally:
            worker.shutdown(wait=False)
            self._pending.clear()
