"""Pace benchmark sends independently of the response reader."""

import asyncio
from dataclasses import dataclass
import math

from .atr import encode_atr
from .config import RunConfig
from .tracking import Event, Request, ResponseTracker
from .transport import Clock, LinkNotice, LoopClock, ReceivedFrame, RejectedFrame, Transport


@dataclass(frozen=True)
class RunResult:
    config: RunConfig
    started_at: float
    observation_end: float
    outstanding_limit: int
    requests: tuple[Request, ...]
    events: tuple[Event, ...]


async def _receive(transport: Transport, clock: Clock, tracker: ResponseTracker) -> None:
    try:
        while True:
            item = await transport.receive()
            observed = clock.now()
            at = item.at if isinstance(item, (ReceivedFrame, RejectedFrame)) else observed
            if not math.isfinite(at) or at > observed:
                tracker.events.append(Event(observed, "timing_error", detail="invalid receive timestamp"))
                continue
            if at >= tracker.observation_end:
                return
            if isinstance(item, LinkNotice):
                tracker.events.append(Event(at, item.kind, detail=item.detail))
            elif isinstance(item, RejectedFrame):
                tracker.events.append(Event(at, "transport_rejected", record_hex=item.raw.hex(),
                                            detail=item.detail))
            elif isinstance(item, ReceivedFrame):
                tracker.response(item.record, at)
            else:
                tracker.response(item, at)
            # Buffered receives may complete synchronously. Let the sender run.
            await asyncio.sleep(0)
    except OSError as exc:
        if clock.now() < tracker.observation_end:
            tracker.io_error(clock.now(), "receive", exc)


async def _send_slots(transport: Transport, clock: Clock, tracker: ResponseTracker,
                      reader: asyncio.Task, limit: int) -> None:
    config = tracker.config
    period = 1 / config.rate
    last_attempt = float("-inf")
    for request in tracker.requests.values():
        await clock.sleep_until(request.scheduled_at)
        now = clock.now()
        if reader.done():
            reader.result()
            request.unsent_reason = "receive_failed"
        elif now >= request.scheduled_at + period or now - last_attempt < period / 2:
            request.unsent_reason = "missed_slot"
        elif tracker.outstanding(now) >= limit:
            request.unsent_reason = "outstanding_limit"
        else:
            last_attempt = now
            request.attempted_at = now
            record = encode_atr(config.test_id, request.seq, config.payload_size)

            def on_sent(at: float | None = None) -> None:
                nonlocal last_attempt
                observed = clock.now()
                stamp = observed if at is None else at
                if request.sent_at is not None or not math.isfinite(stamp) or not now <= stamp <= observed:
                    tracker.events.append(Event(observed, "timing_error", request.test_id, request.seq,
                                                detail="invalid or repeated send timestamp"))
                    return
                request.sent_at = stamp
                last_attempt = max(last_attempt, request.sent_at)

            try:
                await transport.send(record, on_sent)
                if request.sent_at is None:
                    raise OSError("adapter returned without reporting handoff")
            except OSError as exc:
                tracker.io_error(clock.now(), "send", exc, request)
                if request.sent_at is None:
                    request.unsent_reason = "send_error"


async def run_benchmark(config: RunConfig, transport: Transport,
                        clock: Clock | None = None) -> RunResult:
    """Own the transport for one run and return all observations."""
    clock = clock if clock is not None else LoopClock()
    limit = config.max_outstanding
    if transport.max_outstanding is not None:
        if type(transport.max_outstanding) is not int or transport.max_outstanding < 1:
            raise ValueError("adapter outstanding limit must be a positive integer")
        limit = min(limit, transport.max_outstanding)

    reader = None
    tracker = None
    try:
        try:
            await transport.connect()
        except OSError as exc:
            start = end = clock.now()
            tracker = ResponseTracker(config, start)
            tracker.io_error(start, "connect", exc)
            for request in tracker.requests.values():
                request.unsent_reason = "connect_error"
        else:
            start = clock.now()
            tracker = ResponseTracker(config, start)
            reader = asyncio.create_task(_receive(transport, clock, tracker))
            await _send_slots(transport, clock, tracker, reader, limit)
            end = clock.now() + config.response_deadline_s + config.post_send_window_s
            tracker.observation_end = end
            await clock.sleep_until(end)
            if reader.done():
                reader.result()
    finally:
        if reader is not None:
            reader.cancel()
            await asyncio.gather(reader, return_exceptions=True)
        try:
            await transport.close()
        except OSError as exc:
            # A cleanup error must not conceal cancellation or failed setup.
            if tracker is not None:
                tracker.io_error(clock.now(), "close", exc)

    return RunResult(config, start, end, limit, tuple(tracker.requests.values()), tuple(tracker.events))
