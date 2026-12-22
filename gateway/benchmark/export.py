"""Write versioned benchmark evidence to a new per-run directory."""

import csv
from collections.abc import Iterable, Mapping
from dataclasses import asdict
from datetime import datetime, timezone
import json
from pathlib import Path
import platform

from .metrics import recovery_intervals, summarize
from .runner import RunResult

SCHEMA_VERSION = 3

REQUEST_FIELDS = (
    "schema_version", "test_id", "seq", "scheduled_s", "sent_s", "first_valid_received_s",
    "schedule_delay_ms", "rtt_ms", "deadline_success", "outcome", "unsent_reason", "transport_error",
)
EVENT_FIELDS = (
    "schema_version", "run_test_id", "event_index", "observed_s", "kind", "response_test_id",
    "seq", "late", "out_of_order", "record_hex", "detail", "fault", "location", "executed",
)


def _write_csv(path: Path, fields: tuple[str, ...], rows: Iterable[Mapping[str, object]]) -> None:
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def export_run(result: RunResult, output: Path, *, adapter: str,
               settings: Mapping[str, object] | None = None) -> None:
    """Export raw observations, a summary and a manifest written last."""
    output.mkdir(parents=True, exist_ok=False)
    config = result.config
    start = result.started_at

    def elapsed(when: float | None) -> float | None:
        return None if when is None else when - start

    request_rows = []
    for request in result.requests:
        rtt = request.rtt_s
        request_rows.append({
            "schema_version": SCHEMA_VERSION,
            "test_id": request.test_id,
            "seq": request.seq,
            "scheduled_s": elapsed(request.scheduled_at),
            "sent_s": elapsed(request.sent_at),
            "first_valid_received_s": elapsed(request.received_at),
            "schedule_delay_ms": (1000 * (request.sent_at - request.scheduled_at)
                                  if request.sent_at is not None else None),
            "rtt_ms": 1000 * rtt if rtt is not None else None,
            "deadline_success": int(request.deadline_success),
            "outcome": request.outcome,
            "unsent_reason": request.unsent_reason,
            "transport_error": request.transport_error,
        })
    _write_csv(output / "requests.csv", REQUEST_FIELDS, request_rows)

    event_rows = ({
        "schema_version": SCHEMA_VERSION,
        "run_test_id": config.test_id,
        "event_index": index,
        "observed_s": elapsed(event.at),
        "kind": event.kind,
        "response_test_id": event.test_id if event.record_hex else None,
        "seq": event.seq,
        "late": int(event.late),
        "out_of_order": int(event.out_of_order),
        "record_hex": event.record_hex,
        "detail": event.detail,
        "fault": event.fault,
        "location": event.location,
        "executed": None if event.executed is None else int(event.executed),
    } for index, event in enumerate(result.events))
    _write_csv(output / "events.csv", EVENT_FIELDS, event_rows)

    summary = {
        "schema_version": SCHEMA_VERSION,
        "test_id": config.test_id,
        "profile": config.profile.value,
        "condition": config.condition.value,
        "fault_scenario": result.fault_plan.name if result.fault_plan is not None else "",
        "repetition": config.repetition,
        "payload_size": config.payload_size,
        "requested_rate_mps": config.rate,
        "software": int(config.software),
        "evidence_mode": "software" if config.software else ("physical-pilot" if config.pilot else "physical"),
        **summarize(result),
    }
    _write_csv(output / "summary.csv", tuple(summary), [summary])

    manifest = {
        "schema_version": SCHEMA_VERSION,
        "adapter": adapter,
        "transport_settings": dict(settings or {}),
        "evidence_mode": summary["evidence_mode"],
        "software": config.software,
        "config": asdict(config),
        "fault_plan": asdict(result.fault_plan) if result.fault_plan is not None else None,
        "clock": "gateway monotonic, seconds relative to run start in CSV",
        "observation_s": elapsed(result.observation_end),
        "effective_max_outstanding": result.outstanding_limit,
        "exported_utc": datetime.now(timezone.utc).isoformat(),
        "python_version": platform.python_version(),
        "recovery_intervals": [{
            "interrupted_s": elapsed(interval.interrupted_at),
            "reconnected_s": elapsed(interval.reconnected_at),
            "first_valid_s": elapsed(interval.first_valid_at),
            "duration_s": interval.duration_s,
        } for interval in recovery_intervals(result.events)],
        "files": ["requests.csv", "events.csv", "summary.csv"],
    }
    with (output / "manifest.json").open("x", encoding="utf-8") as stream:
        json.dump(manifest, stream, indent=2, allow_nan=False)
        stream.write("\n")
