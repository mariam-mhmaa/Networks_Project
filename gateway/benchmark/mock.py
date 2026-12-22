"""Scripted software transport with deterministic reply content and delays."""

import asyncio
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TypeAlias

from .atr import decode_atr
from .transport import Clock, Handoff, LinkNotice

MockItem: TypeAlias = bytes | LinkNotice | OSError


@dataclass(frozen=True)
class Reply:
    delay_s: float
    item: MockItem


def normal_replies(seq: int, record: bytes) -> Sequence[Reply]:
    return (Reply(0.005, record),)


def fault_replies(seq: int, record: bytes) -> Sequence[Reply]:
    """Fixed demo script. The sequence is modulo eight to repeat the pattern."""
    slot = seq % 8
    if slot == 1:
        return ()
    if slot == 2:
        return (Reply(0.005, record[:-1] + bytes([record[-1] ^ 1])),)
    if slot == 3:
        return (Reply(0.005, record), Reply(0.015, record))
    if slot == 4:
        return (Reply(0.002, LinkNotice("interrupted", "simulated link outage")),
                Reply(0.008, LinkNotice("reconnected", "simulated link restored")),
                Reply(0.015, record))
    return normal_replies(seq, record)


class MockTransport:
    def __init__(self, clock: Clock,
                 replies: Callable[[int, bytes], Sequence[Reply]] = normal_replies, *,
                 send_failures: frozenset[int] = frozenset(),
                 max_outstanding: int | None = None):
        self.clock = clock
        self.replies = replies
        self.send_failures = send_failures
        self.max_outstanding = max_outstanding
        self.incoming: asyncio.Queue[MockItem] = asyncio.Queue()
        self.tasks: set[asyncio.Task] = set()
        self.connected = False

    async def connect(self) -> None:
        self.incoming = asyncio.Queue()
        self.connected = True

    async def send(self, record: bytes, on_sent: Handoff) -> None:
        if not self.connected:
            raise OSError("mock transport closed")
        try:
            _, seq, _ = decode_atr(record)
        except ValueError:
            on_sent()
            self.incoming.put_nowait(LinkNotice("diagnostic", "rejected_atr mock responder"))
            return
        if seq in self.send_failures:
            raise OSError("scripted send failure")
        on_sent()
        sent_at = self.clock.now()
        for reply in self.replies(seq, record):
            task = asyncio.create_task(self._deliver(sent_at + reply.delay_s, reply.item))
            self.tasks.add(task)
            task.add_done_callback(self.tasks.discard)

    async def _deliver(self, when: float, item: MockItem) -> None:
        await self.clock.sleep_until(when)
        self.incoming.put_nowait(item)

    async def receive(self) -> bytes | LinkNotice:
        item = await self.incoming.get()
        if isinstance(item, OSError):
            raise item
        return item

    async def close(self) -> None:
        self.connected = False
        for task in self.tasks:
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
