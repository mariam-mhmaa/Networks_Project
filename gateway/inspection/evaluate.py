"""Measure a real inspection lifecycle on an exclusively reserved B station."""

import argparse
import asyncio
import csv
from dataclasses import asdict
import json
from pathlib import Path
from statistics import mean, median
from time import perf_counter_ns

from .carriers import PROFILES, make_inspection_client
from .client import Settings
from .wire import encode


async def measure(client, settings, count, duplicate_part=None, reconnect_part=None):
    started = perf_counter_ns()
    events, results = [], []
    def observe(kind, message):
        events.append({"elapsed_ns": perf_counter_ns() - started, "event": kind,
                       "application_bytes": len(encode(message)) - 4 if kind in ("send", "receive") else "",
                       "message": message})
    client.link.log = observe
    batch = client.ids.new("EVAL")
    selected = False
    setup = closure = None
    try:
        heartbeat = await client.connect()
        if heartbeat["run_open"] or heartbeat["state"] != "IDLE":
            raise ValueError("B must be idle with no open run before an evaluation")
        client.select_run(batch, heartbeat["run_no"] + 1)
        selected = True
        setup = asdict(await client.configure(settings))
        if setup["state"] == "COMPLETED":
            for part in range(1, count + 1):
                identifier = client.ids.new("INSP")
                sent = perf_counter_ns()
                outcome = await client.inspect(part, identifier=identifier)
                row = {"part": part, "job_id": identifier, "outcome": outcome.state,
                       "request_to_outcome_ns": perf_counter_ns() - sent,
                       "result": outcome.result, "evidence": asdict(outcome.evidence)}
                results.append(row)
                if outcome.state != "COMPLETED":
                    break
                if part == duplicate_part or part == reconnect_part:
                    baseline = await client.query(identifier)
                    old = client.link.heartbeat.get("executions")
                    recovered_at = None
                    if part == reconnect_part:
                        disconnected = perf_counter_ns()
                        await client.close()
                        await client.connect()
                        recovered_at = disconnected
                    replay = await client.inspect(part, identifier=identifier)
                    recovered_reply = perf_counter_ns()
                    row["duplicate"] = {"outcome": replay.state, "result_unchanged": replay.result == outcome.result,
                                        "baseline_query": baseline.state, "executions_before": old}
                    # A new heartbeat verifies no extra execution. A timeout is recorded as unknown.
                    counter = client.link.heartbeat["heartbeat_no"]
                    try:
                        async with asyncio.timeout(2):
                            while client.link.heartbeat["heartbeat_no"] <= counter:
                                await asyncio.sleep(0.02)
                        row["duplicate"]["executions_after"] = client.link.heartbeat.get("executions")
                    except TimeoutError:
                        row["duplicate"]["executions_after"] = None
                    if recovered_at is not None and replay.state == "COMPLETED":
                        row["logical_recovery_ns"] = recovered_reply - recovered_at
    except Exception as exc:
        events.append({"elapsed_ns": perf_counter_ns() - started, "event": "error",
                       "application_bytes": "", "message": {"error": str(exc)}})
    finally:
        try:
            if selected:
                closure = asdict(await client.close_run())
        except Exception as exc:
            closure = {"state": "UNRESOLVED", "reason": str(exc)}
        finally:
            await client.close()
    return {"batch_id": batch, "settings": settings.fields(), "requested_jobs": count,
            "setup": setup, "closure": closure, "jobs": results, "events": events}


def export(path, profile, report):
    path.mkdir(parents=True, exist_ok=False)
    (path / "inspection.json").write_text(json.dumps({"profile": profile, **report}, indent=2) + "\n",
                                         encoding="utf-8")
    for name, rows, columns in (
        ("jobs", report["jobs"], ("part", "job_id", "outcome", "request_to_outcome_ns",
                                  "result", "evidence", "duplicate", "logical_recovery_ns")),
        ("events", report["events"], ("elapsed_ns", "event", "application_bytes", "message")),
    ):
        with (path / f"{name}.csv").open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=columns)
            writer.writeheader()
            writer.writerows({key: json.dumps(value) if isinstance(value, dict) else value
                              for key, value in row.items()} for row in rows)


def summarize(report):
    jobs = report["jobs"]
    completed = [row["request_to_outcome_ns"] / 1e6 for row in jobs if row["outcome"] == "COMPLETED"]
    counts = {"requested_jobs": report["requested_jobs"], "completed_jobs": len(completed),
              "closure": (report["closure"] or {}).get("state"),
              "mean_completed_ms": mean(completed) if completed else None,
              "median_completed_ms": median(completed) if completed else None}
    for stage in ("send", "receive"):
        counts[f"{stage}_application_bytes"] = sum(
            row["application_bytes"] for row in report["events"] if row["event"] == stage)
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--physical", action="store_true")
    parser.add_argument("--profile", choices=PROFILES)
    parser.add_argument("--host")
    parser.add_argument("--port", type=int)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--analyze", type=Path, nargs="+")
    parser.add_argument("--jobs", type=int, default=8)
    parser.add_argument("--inspection-ms", type=int, default=100)
    parser.add_argument("--n", type=int, default=3)
    parser.add_argument("--k", type=int, default=0)
    parser.add_argument("--duplicate-part", type=int)
    parser.add_argument("--reconnect-part", type=int)
    args = parser.parse_args()
    if args.analyze:
        for path in args.analyze:
            report = json.loads((path / "inspection.json").read_text(encoding="utf-8"))
            print(json.dumps({"source": str(path), "profile": report["profile"], **summarize(report)}))
        return 0
    if not all((args.physical, args.profile, args.host, args.output)) or not 1 <= args.jobs <= 64:
        parser.error("provide --physical, --profile, --host, --output and 1–64 jobs")
    if args.output.exists() or any(part is not None and not 1 <= part <= args.jobs
                                  for part in (args.duplicate_part, args.reconnect_part)):
        parser.error("use a new output path and fault targets within the run")
    report = asyncio.run(measure(make_inspection_client(args.profile, args.host, args.port),
                                 Settings(args.inspection_ms, args.n, args.k), args.jobs,
                                 args.duplicate_part, args.reconnect_part))
    export(args.output, args.profile, report)
    summary = summarize(report)
    print(json.dumps(summary))
    return int(summary["completed_jobs"] != args.jobs or summary["closure"] != "COMPLETED")


if __name__ == "__main__":
    raise SystemExit(main())
