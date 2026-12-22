"""Contracts for interchangeable transports and a monotonic clock."""

import asyncio
from dataclasses import dataclass
from time import perf_counter
from typing import Literal, Protocol


@dataclass(frozen=True)
class LinkNotice:
    kind: Literal["interrupted", "reconnected", "diagnostic"]
    detail: str = ""


@dataclass(frozen=True)
class ReceivedFrame:
    record: bytes
    at: float


@dataclass(frozen=True)
class RejectedFrame:
    at: float
    detail: str
    raw: bytes = b""


class Handoff(Protocol):
    def __call__(self, at: float | None = None, /) -> None: ...


class Clock(Protocol):
    def now(self) -> float: ...
    async def sleep_until(self, when: float) -> None: ...


class LoopClock:
    """Time observations with a high-resolution monotonic gateway clock."""

    def now(self) -> float:
        return perf_counter()

    async def sleep_until(self, when: float) -> None:
        while (remaining := when - self.now()) > 0:
            await asyncio.sleep(remaining)


class Transport(Protocol):
    """Exchange complete ATR bytes. Connect, send and close must be bounded.

    A send callback records the adapter's actual I/O handoff, exactly once
    and before any reply is exposed. An I/O failure raises OSError. Physical
    adapters pass timestamps from the runner's clock at their frame boundary.
    Software adapters may return bare bytes for immediate timestamping.
    max_outstanding caps logical requests while they are within their deadlines.
    A driver must still enforce its own physical transaction limits.
    """

    max_outstanding: int | None

    async def connect(self) -> None: ...
    async def send(self, record: bytes, on_sent: Handoff) -> None: ...
    async def receive(self) -> bytes | ReceivedFrame | RejectedFrame | LinkNotice: ...
    async def close(self) -> None: ...
