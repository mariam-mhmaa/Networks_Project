"""Derive per-run metrics from the retained observations."""

from collections import Counter
from dataclasses import dataclass
from math import ceil
from statistics import mean, median, pstdev

from .runner import RunResult
from .tracking import Event


@dataclass(frozen=True)
class Recovery:
    interrupted_at: float
    reconnected_at: float | None = None
    first_valid_at: float | None = None

    @property
    def duration_s(self) -> float | None:
        if self.first_valid_at is None:
            return None
        return self.first_valid_at - self.interrupted_at


def recovery_intervals(events: tuple[Event, ...]) -> tuple[Recovery, ...]:
    """Find reported interruptions and their first unique valid response after reconnection."""
    intervals: list[Recovery] = []
    interrupted = reconnected = None
    for event in events:
        if event.kind == "interrupted" and (interrupted is None or reconnected is not None):
            if interrupted is not None:
                intervals.append(Recovery(interrupted, reconnected))
            interrupted, reconnected = event.at, None
        elif event.kind == "reconnected" and interrupted is not None and reconnected is None:
            reconnected = event.at
        elif event.kind == "valid" and interrupted is not None and reconnected is not None:
            intervals.append(Recovery(interrupted, reconnected, event.at))
            interrupted = reconnected = None
    if interrupted is not None:
        intervals.append(Recovery(interrupted, reconnected))
    return tuple(intervals)


def summarize(result: RunResult) -> dict[str, int | float | None]:
    """Use population SD, nearest-rank p95 and sequence-order absolute jitter."""
    requests = sorted(result.requests, key=lambda request: request.seq)
    sends = [req.sent_at for req in requests if req.sent_at is not None]
    delays = [req.sent_at - req.scheduled_at for req in requests if req.sent_at is not None]
    rtts = [1000 * rtt for req in requests if (rtt := req.rtt_s) is not None]
    outcomes = Counter(req.outcome for req in requests)
    events = Counter(event.kind for event in result.events)
    span = max(sends) - min(sends) if sends else 0
    duration = result.observation_end - result.started_at
    delivered_bytes = len(rtts) * result.config.payload_size
    intervals = recovery_intervals(result.events)
    recovery_times = [time for item in intervals if (time := item.duration_s) is not None]
    return {
        "observation_s": duration,
        "scheduled": len(requests),
        "sent": len(sends),
        "unsent": outcomes["unsent"],
        "deadline_successes": outcomes["on_time"],
        "deadline_failures": len(requests) - outcomes["on_time"],
        "delivery_success_pct": 100 * outcomes["on_time"] / len(requests) if requests else None,
        "missing": outcomes["missing"],
        "late_requests": outcomes["late"],
        "late_responses": sum(event.late for event in result.events),
        "out_of_order": sum(event.out_of_order for event in result.events),
        "corrupted": events["corrupted"],
        "duplicates": events["duplicate"],
        "wrong_test_id": events["wrong_test_id"],
        "unexpected_sequence": events["unexpected_sequence"],
        "transport_errors": events["transport_error"],
        "transport_rejections": events["transport_rejected"],
        "timing_errors": events["timing_error"],
        "stale_before_reconnect": events["stale_before_reconnect"],
        "faults_executed": sum(event.executed is True for event in result.events),
        "faults_not_executed": sum(event.executed is False for event in result.events),
        "responder_rejections": sum(event.kind == "diagnostic" and event.detail.startswith("rejected_atr")
                                    for event in result.events),
        "unique_payload_bytes": delivered_bytes,
        "goodput_bytes_s": delivered_bytes / duration if duration > 0 else None,
        "achieved_rate_mps": (len(sends) - 1) / span if span > 0 else None,
        "mean_schedule_delay_ms": 1000 * mean(delays) if delays else None,
        "max_schedule_delay_ms": 1000 * max(delays) if delays else None,
        "rtt_samples": len(rtts),
        "rtt_mean_ms": mean(rtts) if rtts else None,
        "rtt_median_ms": median(rtts) if rtts else None,
        "rtt_p95_ms": sorted(rtts)[ceil(0.95 * len(rtts)) - 1] if rtts else None,
        "rtt_population_sd_ms": pstdev(rtts) if rtts else None,
        "jitter_ms": mean(abs(b - a) for a, b in zip(rtts, rtts[1:])) if len(rtts) > 1 else None,
        "interruptions": len(intervals),
        "recoveries": len(recovery_times),
        "mean_recovery_s": mean(recovery_times) if recovery_times else None,
    }
