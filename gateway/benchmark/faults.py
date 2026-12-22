"""Explicit, sequence-indexed faults shared by all benchmark transports."""

from dataclasses import dataclass
import math
import re

from .tracking import Event, ResponseTracker

LOCATIONS = {"omit": "request-before-send", "corrupt": "request-after-crc",
             "duplicate": "response-before-tracker", "wire_duplicate": "request-transport",
             "interrupt": "gateway-adapter"}


@dataclass(frozen=True)
class FaultPlan:
    name: str
    omit: tuple[int, ...] = ()
    corrupt: tuple[int, ...] = ()
    duplicate: tuple[int, ...] = ()
    interrupt: tuple[int, ...] = ()
    wire_duplicate: tuple[int, ...] = ()
    outage_s: float = 0.12

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,40}", self.name):
            raise ValueError("invalid fault scenario name")
        for operation in LOCATIONS:
            values = getattr(self, operation)
            if not isinstance(values, (list, tuple)) or any(type(seq) is not int or seq < 0 for seq in values):
                raise ValueError(f"invalid sequence list for {operation}")
            if len(set(values)) != len(values):
                raise ValueError(f"repeated sequence target for {operation}")
            object.__setattr__(self, operation, tuple(sorted(values)))
        if type(self.outage_s) not in (int, float) or not math.isfinite(self.outage_s) or not 0 < self.outage_s <= 60:
            raise ValueError("outage_s must be in (0, 60]")
        outbound = self.omit + self.corrupt + self.interrupt + self.wire_duplicate
        if len(set(outbound)) != len(outbound):
            raise ValueError("outbound faults cannot share a sequence")
        if not any(True for _ in self.targets()):
            raise ValueError("fault scenario is empty")

    def targets(self):
        for kind in LOCATIONS:
            for seq in getattr(self, kind):
                yield kind, seq

    def validate_count(self, count: int) -> None:
        if any(seq >= count for _, seq in self.targets()):
            raise ValueError("fault target is outside the scheduled run")


def demo_plan(count: int) -> FaultPlan:
    return FaultPlan("standard", omit=(count // 5,),
                     corrupt=(count // 5 + 1,) if count >= 3 else (),
                     duplicate=(count // 5 + 2,) if count >= 5 else (),
                     interrupt=(count // 2 + 2,) if count >= 7 else ())


class AppliedFaults:
    def __init__(self, plan: FaultPlan, tracker: ResponseTracker):
        self.plan = plan
        self.tracker = tracker
        self.executed: set[tuple[str, int]] = set()

    def record(self, kind: str, seq: int, at: float, executed: bool, detail: str = "") -> None:
        if executed:
            self.executed.add((kind, seq))
        self.tracker.events.append(Event(at, "fault", self.tracker.config.test_id, seq,
                                         detail=detail, fault=kind, location=LOCATIONS[kind],
                                         executed=executed))

    def receive(self, record: bytes, at: float) -> None:
        self.tracker.response(record, at)
        event = self.tracker.events[-1]
        if event.kind == "valid" and event.seq in self.plan.duplicate:
            self.record("duplicate", event.seq, at, True, "cloned application response")
            self.tracker.response(record, at)

    def finish(self, at: float) -> None:
        for kind, seq in self.plan.targets():
            if (kind, seq) not in self.executed:
                self.record(kind, seq, at, False, "no eligible handoff, reply or interruption")
