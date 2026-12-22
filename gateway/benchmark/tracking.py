"""Correlate validated ATRs and retain request outcomes and response events."""

from dataclasses import dataclass

from .atr import decode_atr
from .config import RunConfig


@dataclass
class Request:
    test_id: int
    seq: int
    scheduled_at: float
    sent_at: float | None = None
    received_at: float | None = None
    deadline_success: bool = False
    unsent_reason: str = ""
    transport_error: str = ""
    attempted_at: float | None = None

    @property
    def rtt_s(self) -> float | None:
        if self.sent_at is None or self.received_at is None or self.received_at < self.sent_at:
            return None
        return self.received_at - self.sent_at

    @property
    def outcome(self) -> str:
        if self.sent_at is None:
            return "unsent"
        if self.received_at is None:
            return "missing"
        return "on_time" if self.deadline_success else "late"


@dataclass(frozen=True)
class Event:
    at: float
    kind: str
    test_id: int | None = None
    seq: int | None = None
    record_hex: str = ""
    late: bool = False
    out_of_order: bool = False
    detail: str = ""
    fault: str = ""
    location: str = ""
    executed: bool | None = None


class ResponseTracker:
    def __init__(self, config: RunConfig, start: float):
        self.config = config
        self.requests = {
            (config.test_id, seq): Request(config.test_id, seq, start + seq / config.rate)
            for seq in range(config.message_count)
        }
        self.events: list[Event] = []
        self.observation_end = float("inf")
        self.highest_seq = -1
        self.minimum_seq = 0

    def outstanding(self, now: float) -> int:
        """Count sent requests still waiting inside their deadline."""
        return sum(
            req.sent_at is not None and req.received_at is None
            and now < req.sent_at + self.config.response_deadline_s
            for req in self.requests.values()
        )

    def response(self, record: bytes, at: float) -> None:
        raw = record.hex()
        try:
            test_id, seq, payload = decode_atr(record)
        except ValueError as exc:
            self.events.append(Event(at, "corrupted", record_hex=raw, detail=str(exc)))
            return

        if test_id != self.config.test_id:
            self.events.append(Event(at, "wrong_test_id", test_id, seq, raw))
            return
        request = self.requests.get((test_id, seq))
        if request is not None and seq < self.minimum_seq:
            self.events.append(Event(at, "stale_before_reconnect", test_id, seq, raw))
            return
        if request is None or (request.sent_at is None and request.attempted_at is None):
            self.events.append(Event(at, "unexpected_sequence", test_id, seq, raw))
            return
        if request.sent_at is None or at < request.sent_at:
            self.events.append(Event(at, "timing_error", test_id, seq, raw,
                                     detail="receive preceded recorded handoff"))
            return
        if len(payload) != self.config.payload_size:
            self.events.append(Event(at, "corrupted", record_hex=raw, detail="wrong run payload size"))
            return

        late = at > request.sent_at + self.config.response_deadline_s
        if request.received_at is not None:
            self.events.append(Event(at, "duplicate", test_id, seq, raw, late=late))
            return
        out_of_order = seq < self.highest_seq
        self.highest_seq = max(self.highest_seq, seq)
        request.received_at = at
        request.deadline_success = not late
        self.events.append(Event(at, "valid", test_id, seq, raw, late, out_of_order))

    def io_error(self, at: float, operation: str, error: OSError,
                 request: Request | None = None) -> None:
        detail = f"{operation}: {error}"
        if request is None:
            self.events.append(Event(at, "transport_error", detail=detail))
        else:
            request.transport_error = detail
            self.events.append(Event(at, "transport_error", request.test_id, request.seq, detail=detail))
