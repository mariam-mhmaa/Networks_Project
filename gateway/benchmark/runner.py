"""Pace benchmark sends independently of the response reader."""

import asyncio
from dataclasses import dataclass
import math

from .atr import encode_atr
from .config import Condition, RunConfig
from .faults import AppliedFaults, FaultPlan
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
    fault_plan: FaultPlan | None = None


async def _receive(transport: Transport, clock: Clock, tracker: ResponseTracker,
                   faults: AppliedFaults | None = None) -> None:
    response = faults.receive if faults is not None else tracker.response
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
                response(item.record, at)
            else:
                response(item, at)
            # Buffered receives may complete synchronously. Let the sender run.
            await asyncio.sleep(0)
    except OSError as exc:
        if clock.now() < tracker.observation_end:
            tracker.io_error(clock.now(), "receive", exc)


class _Receiver:
    def __init__(self, transport: Transport, clock: Clock, tracker: ResponseTracker,
                 faults: AppliedFaults | None):
        self.args = transport, clock, tracker, faults
        self.task: asyncio.Task | None = None

    def start(self) -> None:
        self.task = asyncio.create_task(_receive(*self.args))

    async def stop(self) -> None:
        if self.task is not None:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
            self.task = None


async def _interrupt(transport: Transport, clock: Clock, tracker: ResponseTracker,
                     receiver: _Receiver, faults: AppliedFaults, request: Request) -> None:
    request.unsent_reason = "logical_interruption"
    await receiver.stop()
    # Retire the earlier sequences even when the same physical device remains up.
    tracker.minimum_seq = request.seq + 1
    try:
        await transport.close()
        interrupted = clock.now()
        faults.record("interrupt", request.seq, interrupted, True, "logical adapter close completed")
        tracker.events.append(Event(interrupted, "interrupted", request.test_id, request.seq,
                                    detail="logical gateway transport interruption"))
        await clock.sleep_until(interrupted + faults.plan.outage_s)
        await transport.connect()
    except OSError as exc:
        tracker.io_error(clock.now(), "logical reconnect", exc, request)
        return
    tracker.events.append(Event(clock.now(), "reconnected", request.test_id, request.seq,
                                detail="logical adapter ready; earlier requests fenced"))
    receiver.start()


async def _send_slots(transport: Transport, clock: Clock, tracker: ResponseTracker,
                      receiver: _Receiver, limit: int, faults: AppliedFaults | None) -> None:
    config = tracker.config
    period = 1 / config.rate
    last_attempt = float("-inf")
    for request in tracker.requests.values():
        await clock.sleep_until(request.scheduled_at)
        now = clock.now()
        plan = faults.plan if faults is not None else None
        if receiver.task is None or receiver.task.done():
            if receiver.task is not None:
                receiver.task.result()
            request.unsent_reason = "receive_failed"
        elif plan and request.seq in plan.interrupt:
            await _interrupt(transport, clock, tracker, receiver, faults, request)
        elif now >= request.scheduled_at + period or now - last_attempt < period / 2:
            request.unsent_reason = "missed_slot"
        elif plan and request.seq in plan.omit:
            request.unsent_reason = "fault_omit"
            faults.record("omit", request.seq, now, True)
        elif tracker.outstanding(now) >= limit:
            request.unsent_reason = "outstanding_limit"
        else:
            last_attempt = now
            request.attempted_at = now
            record = encode_atr(config.test_id, request.seq, config.payload_size)
            corrupt = plan is not None and request.seq in plan.corrupt
            if corrupt:
                record = record[:8] + bytes([record[8] ^ 1]) + record[9:]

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
                if corrupt:
                    faults.record("corrupt", request.seq, stamp, True, "first payload byte flipped; CRC unchanged")

            try:
                await transport.send(record, on_sent)
                if request.sent_at is None:
                    raise OSError("adapter returned without reporting handoff")
                if plan is not None and request.seq in plan.wire_duplicate:
                    def duplicate_sent(at: float | None = None) -> None:
                        faults.record("wire_duplicate", request.seq, clock.now() if at is None else at,
                                      True, "second identical ATR handoff")
                    await transport.send(record, duplicate_sent)
            except OSError as exc:
                tracker.io_error(clock.now(), "send", exc, request)
                if request.sent_at is None:
                    request.unsent_reason = "send_error"


async def run_benchmark(config: RunConfig, transport: Transport,
                        clock: Clock | None = None, *, fault_plan: FaultPlan | None = None,
                        stabilization_s: float = 0) -> RunResult:
    """Own the transport for one run and return all observations."""
    clock = clock if clock is not None else LoopClock()
    if fault_plan is not None:
        if config.condition is not Condition.CONTROLLED_FAULT:
            raise ValueError("fault injection requires a controlled-fault run")
        fault_plan.validate_count(config.message_count)
    if not math.isfinite(stabilization_s) or not 0 <= stabilization_s <= 10:
        raise ValueError("stabilization_s must be in 0..10")
    limit = config.max_outstanding
    if transport.max_outstanding is not None:
        if type(transport.max_outstanding) is not int or transport.max_outstanding < 1:
            raise ValueError("adapter outstanding limit must be a positive integer")
        limit = min(limit, transport.max_outstanding)

    receiver = None
    tracker = None
    faults = None
    try:
        try:
            await transport.connect()
        except OSError as exc:
            start = end = clock.now()
            tracker = ResponseTracker(config, start)
            if fault_plan is not None:
                faults = AppliedFaults(fault_plan, tracker)
            tracker.io_error(start, "connect", exc)
            for request in tracker.requests.values():
                request.unsent_reason = "connect_error"
        else:
            if stabilization_s:
                await clock.sleep_until(clock.now() + stabilization_s)
            start = clock.now()
            tracker = ResponseTracker(config, start)
            if fault_plan is not None:
                faults = AppliedFaults(fault_plan, tracker)
            receiver = _Receiver(transport, clock, tracker, faults)
            receiver.start()
            await _send_slots(transport, clock, tracker, receiver, limit, faults)
            end = clock.now() + config.response_deadline_s + config.post_send_window_s
            tracker.observation_end = end
            await clock.sleep_until(end)
            if receiver.task is not None and receiver.task.done():
                receiver.task.result()
    finally:
        if receiver is not None:
            await receiver.stop()
        try:
            await transport.close()
        except OSError as exc:
            # A cleanup error must not conceal cancellation or failed setup.
            if tracker is not None:
                tracker.io_error(clock.now(), "close", exc)

    if faults is not None:
        faults.finish(end)
    return RunResult(config, start, end, limit, tuple(tracker.requests.values()), tuple(tracker.events), fault_plan)
