"""Recompute benchmark comparisons from raw records without mixing evidence modes."""

import argparse
from collections import defaultdict
import csv
import math
from pathlib import Path
from statistics import mean
from xml.sax.saxutils import escape

from .campaign import attempts, read_json
from .config import Condition, Profile, RunConfig
from .metrics import summarize
from .runner import RunResult
from .tracking import Event, Request

GROUP = ("evidence_mode", "profile", "payload_size", "rate", "condition", "fault_scenario")
MEASURES = {
    "rtt_mean_ms": "Mean RTT (ms)", "rtt_median_ms": "Median RTT (ms)", "rtt_p95_ms": "P95 RTT (ms)",
    "rtt_population_sd_ms": "RTT population SD (ms)", "jitter_ms": "Jitter (ms)",
    "goodput_bytes_s": "Goodput (B/s)", "delivery_success_pct": "On-time delivery (%)",
    "achieved_rate_mps": "Achieved and requested sending rate (messages/s)",
    "corrupted": "Corrupted replies (count)", "responder_rejections": "Responder rejection events (count)",
    "missing": "Missing replies (count)", "duplicates": "Duplicate replies (count)",
    "out_of_order": "Out-of-order replies (count)", "late_responses": "Late replies (count)",
    "mean_recovery_s": "Mean completed recovery (s)",
}


def read_csv(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def _time(value: str) -> float | None:
    if not value:
        return None
    number = float(value)
    if not math.isfinite(number) or number < 0:
        raise ValueError("invalid elapsed timestamp")
    return number


def load_run(path: Path) -> tuple[dict, dict]:
    """Reconstruct observations using relative times plus the manifest configuration."""
    manifest = read_json(path / "manifest.json")
    version = manifest["schema_version"]
    if version not in (2, 3):
        raise ValueError("unsupported run schema version")
    options = dict(manifest["config"])
    options["profile"] = Profile(options["profile"])
    options["condition"] = Condition(options["condition"])
    config = RunConfig(**options)
    request_rows = read_csv(path / "requests.csv")
    event_rows = read_csv(path / "events.csv")
    if any(int(row["schema_version"]) != version for row in request_rows + event_rows):
        raise ValueError("raw rows disagree with manifest schema")
    requests = []
    for row in request_rows:
        request = Request(int(row["test_id"]), int(row["seq"]), _time(row["scheduled_s"]),
                          _time(row["sent_s"]), _time(row["first_valid_received_s"]),
                          row["deadline_success"] == "1", row["unsent_reason"], row["transport_error"])
        if (request.test_id != config.test_id or request.scheduled_at is None or
                (request.received_at is not None and request.rtt_s is None) or
                (request.deadline_success and request.received_at is None) or request.outcome != row["outcome"]):
            raise ValueError("inconsistent request outcome or timestamp")
        requests.append(request)
    if sorted(item.seq for item in requests) != list(range(config.message_count)):
        raise ValueError("request coverage does not match manifest")
    events = []
    for index, row in enumerate(event_rows):
        at = _time(row["observed_s"])
        if int(row["run_test_id"]) != config.test_id or int(row["event_index"]) != index or at is None:
            raise ValueError("inconsistent event index or identity")
        events.append(Event(at, row["kind"], int(row["response_test_id"]) if row["response_test_id"] else None,
                            int(row["seq"]) if row["seq"] else None, row["record_hex"],
                            row["late"] == "1", row["out_of_order"] == "1", row["detail"],
                            row.get("fault", ""), row.get("location", ""),
                            None if not row.get("executed") else row["executed"] == "1"))
    checked = {event.seq: event.at for event in events if event.kind == "valid"}
    if checked != {request.seq: request.received_at for request in requests if request.received_at is not None}:
        raise ValueError("valid receive events disagree with request outcomes")
    duration = _time(str(manifest["observation_s"]))
    if any(request.received_at is not None and request.received_at >= duration for request in requests):
        raise ValueError("valid response outside observation interval")
    result = RunResult(config, 0, duration, manifest["effective_max_outstanding"], tuple(requests), tuple(events))
    return manifest, summarize(result)


def _identity(config: dict, mode: str, fault: dict | None) -> dict:
    return {"evidence_mode": mode, "profile": config["profile"], "payload_size": config["payload_size"],
            "rate": config["rate"], "condition": config["condition"],
            "fault_scenario": fault["name"] if fault else "", "repetition": config["repetition"]}


def _run_row(root: Path, row: dict, payload: Path) -> dict:
    row["run_path"] = payload.relative_to(root).as_posix()
    try:
        manifest, metrics = load_run(payload)
        actual = _identity(manifest["config"], manifest["evidence_mode"], manifest.get("fault_plan"))
        if any(row.get(key, value) != value for key, value in actual.items()):
            raise ValueError("run does not match campaign cell")
        test_id = manifest["config"]["test_id"]
        if row.get("test_id", test_id) != test_id:
            raise ValueError("run does not match attempt ID")
        status = ("failed" if row.get("status") == "failed" or metrics["transport_errors"] or
                  metrics["timing_errors"] else "complete")
        return {**row, **actual, "test_id": test_id, "status": status, **metrics}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return {**row, "status": "incomplete", "detail": str(exc)}


def collect(source: Path) -> list[dict]:
    plan_path = source / "campaign.json"
    if not plan_path.is_file():
        return [_run_row(source, {"cell": 1}, source)]
    plan = read_json(plan_path)
    planned = {item["number"]: _identity(item["config"], plan["mode"], item["fault"]) for item in plan["cells"]}
    rows = []
    seen = set()
    for folder, state in attempts(source):
        cell = state["cell"]
        seen.add(cell)
        row = {**planned[cell], **state, "run_path": (folder / "data").relative_to(source).as_posix()}
        payload = folder / "data"
        if state["status"] == "complete" or (payload / "manifest.json").is_file():
            row = _run_row(source, row, payload)
        rows.append(row)
    rows.extend({**identity, "cell": cell, "status": "pending"}
                for cell, identity in planned.items() if cell not in seen)
    return rows


def aggregate(rows: list[dict]) -> list[dict]:
    grouped = defaultdict(list)
    for row in rows:
        if all(key in row for key in GROUP):
            grouped[tuple(row[key] for key in GROUP)].append(row)
    summary = []
    for identity, group in sorted(grouped.items()):
        complete = [run for run in group if run["status"] == "complete"]
        metrics = {}
        for metric in MEASURES:
            values = [run[metric] for run in complete if run.get(metric) is not None]
            metrics[metric] = mean(values) if values else None
            metrics[f"{metric}_runs"] = len(values)
        summary.append({
            **dict(zip(GROUP, identity)),
            "planned_cells": len({run["cell"] for run in group}),
            "complete_runs": len(complete),
            "failed_runs": sum(run["status"] == "failed" for run in group),
            "aborted_attempts": sum(run["status"] in ("running", "aborted") for run in group),
            "incomplete_runs": sum(run["status"] == "incomplete" for run in group),
            "pending_runs": sum(run["status"] == "pending" for run in group),
            **metrics,
        })
    return summary


def write_table(path: Path, rows: list[dict], first: tuple[str, ...]) -> None:
    columns = list(dict.fromkeys([*first, *(key for row in rows for key in row)]))
    with path.open("x", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def figure(path: Path, title: str, measure: str, rows: list[dict], limit: float) -> None:
    width, label, length = 1080, 450, 575
    height = 83 + len(rows) * 23
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
             f'viewBox="0 0 {width} {height}"><rect width="100%" height="100%" fill="white"/>',
             '<g font-family="sans-serif" font-size="13" fill="#183247">',
             f'<text x="14" y="25" font-size="18">{escape(title)}</text>']
    for n in range(6):
        x = label + length * n / 5
        parts.append(f'<path d="M{x} 57 V{height - 10}" stroke="#e1e9ec"/>')
        parts.append(f'<text x="{x}" y="52" text-anchor="middle">{limit * n / 5:.3g}</text>')
    for index, row in enumerate(rows):
        y = 73 + index * 23
        scenario = row["fault_scenario"] or row["condition"]
        names = f'{row["profile"]} / {row["payload_size"]} B / {row["rate"]} msg/s / {scenario}'
        parts.append(f'<text x="14" y="{y + 4}">{escape(names)}</text>')
        value = row.get(measure)
        if value is None:
            parts.append(f'<text x="{label + 5}" y="{y + 4}" fill="#667788">no sample</text>')
        else:
            bar = length * value / limit
            parts.append(f'<rect x="{label}" y="{y - 7}" width="{bar}" height="14" fill="#287781"/>')
        if measure == "achieved_rate_mps":
            x = label + length * row["rate"] / limit
            parts.append(f'<path d="M{x} {y - 9} v18" stroke="#b0442c" stroke-width="2"/>')
    parts.append("</g></svg>")
    path.write_text("\n".join(parts) + "\n", encoding="utf-8")


def analyze(source: Path, output: Path) -> list[dict]:
    rows = collect(source)
    summary = aggregate(rows)
    output.mkdir(parents=True, exist_ok=False)
    write_table(output / "per_run.csv", rows, ("cell", "test_id", "status", "run_path", *GROUP))
    write_table(output / "repetitions.csv", summary, GROUP)
    figures = output / "figures"
    figures.mkdir()
    for key, title in MEASURES.items():
        values = [row[key] for row in summary if row[key] is not None]
        limit = max([1.0, *values, *(row["rate"] for row in summary if key == "achieved_rate_mps")])
        for mode in sorted({row["evidence_mode"] for row in summary}):
            group = [row for row in summary if row["evidence_mode"] == mode]
            note = " · red marker = requested" if key == "achieved_rate_mps" else ""
            figure(figures / f"{mode}-{key}.svg", f"{title} · {mode}{note}", key, group, limit)
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        rows = analyze(args.input, args.output)
    except (ValueError, KeyError, OSError) as exc:
        parser.error(str(exc))
    print(f"Wrote {len(rows)} run or attempt rows to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
