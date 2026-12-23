"""Measure a real inspection lifecycle on an exclusively reserved B station."""

import argparse
import asyncio
import csv
from dataclasses import asdict
import json
from pathlib import Path
from statistics import mean, median, stdev, quantiles
from time import perf_counter_ns
from datetime import datetime, timezone
import subprocess
import re

from .carriers import PROFILES, make_inspection_client
from .client import Settings
from .wire import ProtocolError, encode


async def fresh_execution_count(link):
    previous = (link.heartbeat or {}).get("heartbeat_no", 0)
    try:
        async with asyncio.timeout(2):
            while (link.heartbeat or {}).get("heartbeat_no", 0) <= previous:
                await asyncio.sleep(0.02)
            return link.heartbeat.get("executions")
    except TimeoutError:
        return None


async def measure(client, settings, count, duplicate_part=None, reconnect_part=None):
    started = perf_counter_ns()
    events, results = [], []
    disconnect_job = None
    interruption = None
    recovery = {}

    async def interrupt(identifier):
        await client.close()
        recovery["interrupted_ns"] = perf_counter_ns()
        events.append({"elapsed_ns": recovery["interrupted_ns"] - started, "event": "logical_interruption",
                       "application_bytes": "", "message": {"job_id": identifier}})
        await asyncio.sleep(0.05)
        await client.connect()
        recovery["reconnected_ns"] = perf_counter_ns()
        events.append({"elapsed_ns": recovery["reconnected_ns"] - started, "event": "logical_reconnection",
                       "application_bytes": "", "message": {"job_id": identifier}})

    def observe(kind, message):
        nonlocal interruption
        events.append({"elapsed_ns": perf_counter_ns() - started, "event": kind,
                       "application_bytes": len(encode(message)) - 4 if kind in ("send", "receive") else "",
                       "message": message})
        if (disconnect_job and interruption is None and kind == "receive" and
                message.get("type") == "ACCEPTED" and message.get("job_id") == disconnect_job):
            interruption = asyncio.create_task(interrupt(disconnect_job))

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
                if part == reconnect_part:
                    disconnect_job = identifier
                sent = perf_counter_ns()
                outcome = await client.inspect(part, identifier=identifier)
                received = perf_counter_ns()
                row = {"part": part, "job_id": identifier, "outcome": outcome.state,
                       "request_to_outcome_ns": received - sent,
                       "result": outcome.result, "evidence": asdict(outcome.evidence)}
                results.append(row)
                if part == reconnect_part:
                    fault = {"state": "no_acceptance_observed"}
                    row["recovery"] = fault
                    if interruption is not None:
                        try:
                            await interruption
                            fault["state"] = "reconnected"
                        except (OSError, ProtocolError, ValueError) as exc:
                            fault.update(state="reconnect_failed", detail=str(exc))
                        fault.update({key: stamp - started for key, stamp in recovery.items()})
                        if (outcome.state == "COMPLETED" and "reconnected_ns" in recovery and
                                received >= recovery["reconnected_ns"]):
                            row["logical_recovery_ns"] = received - recovery["interrupted_ns"]
                if outcome.state != "COMPLETED":
                    break
                if part == duplicate_part:
                    baseline = await client.query(identifier)
                    old = await fresh_execution_count(client.link)
                    replay = await client.inspect(part, identifier=identifier)
                    row["duplicate"] = {"outcome": replay.state, "result_unchanged": replay.result == outcome.result,
                                        "baseline_query": baseline.state, "executions_before": old}
                    after = await fresh_execution_count(client.link)
                    row["duplicate"]["executions_after"] = after
                    row["duplicate"]["verified"] = (old is not None and old == after and
                                                     replay.state == "COMPLETED" and replay.result == outcome.result)
    except Exception as exc:
        events.append({"elapsed_ns": perf_counter_ns() - started, "event": "error",
                       "application_bytes": "", "message": {"error": str(exc)}})
    finally:
        try:
            if interruption is not None and not interruption.done():
                interruption.cancel()
                await asyncio.gather(interruption, return_exceptions=True)
            if selected:
                closure = asdict(await client.close_run())
        except Exception as exc:
            closure = {"state": "UNRESOLVED", "reason": str(exc)}
        finally:
            await client.close()
    return {"batch_id": batch, "settings": settings.fields(), "requested_jobs": count,
            "fault_targets": {"duplicate_part": duplicate_part, "reconnect_part": reconnect_part},
            "setup": setup, "closure": closure, "jobs": results, "events": events}


async def check_commands(client, settings):
    """Exercise configuration semantics on a separate, exclusively owned B run."""
    started = perf_counter_ns()
    events, checks, jobs = [], [], []

    def observe(kind, message):
        events.append({"elapsed_ns": perf_counter_ns() - started, "event": kind,
                       "application_bytes": len(encode(message)) - 4 if kind in ("send", "receive") else "",
                       "message": message})

    def record(name, passed, **observed):
        checks.append({"name": name, "passed": bool(passed), "observed": observed})

    async def job(part, expected):
        identifier = client.ids.new("INSP")
        sent = perf_counter_ns()
        outcome = await client.inspect(part, identifier=identifier)
        elapsed = perf_counter_ns() - sent
        jobs.append({"part": part, "job_id": identifier, "outcome": outcome.state,
                     "request_to_outcome_ns": elapsed, "result": outcome.result,
                     "evidence": asdict(outcome.evidence)})
        result = outcome.result or {}
        verdict = "FAIL" if (part + expected.K) % expected.N == 0 else "PASS"
        record(f"job_{part}_applied_configuration",
               outcome.state == "COMPLETED" and result.get("settings") == expected.fields() and
               result.get("config_version") == client.config_version and result.get("verdict") == verdict,
               state=outcome.state, version=result.get("config_version"), verdict=result.get("verdict"),
               settings=result.get("settings"), expected_verdict=verdict)

    client.link.log = observe
    batch = client.ids.new("EVAL")
    selected = False
    setup = closure = None
    try:
        heartbeat = await client.connect()
        if heartbeat["run_open"] or heartbeat["state"] != "IDLE":
            raise ValueError("B must be idle with no open run before command checks")
        client.select_run(batch, heartbeat["run_no"] + 1)
        selected = True
        initial = await client.configure(settings)
        setup = asdict(initial)
        if initial.state == "COMPLETED":
            initial_version = client.config_version
            evidence = initial.evidence
            record("configuration_delivery_acceptance_completion",
                   all(value is not None for value in
                       (evidence.received_observed_at, evidence.accepted_observed_at,
                        evidence.completed_observed_at)),
                   received=evidence.received_observed_at is not None,
                   accepted=evidence.accepted_observed_at is not None,
                   completed=evidence.completed_observed_at is not None)
            original = client.request("CONFIGURE", identifier=initial.identifier, **settings.fields())
            replay = await client.controller.run(original)
            record("duplicate_valid_configuration",
                   replay.state == "COMPLETED" and replay.result == initial.result and
                   client.config_version == initial_version,
                   state=replay.state, version=(replay.result or {}).get("config_version"))

            for name, fields in (
                ("invalid_N_zero", {**settings.fields(), "N": 0}),
                ("invalid_duration_zero", {**settings.fields(), "inspection_time_ms": 0}),
                ("invalid_duration_above_max", {**settings.fields(), "inspection_time_ms": 600001}),
            ):
                request = client.request("CONFIGURE", **fields)
                rejected = await client.controller.run(request)
                record(name, rejected.state == "REJECTED", state=rejected.state, reason=rejected.reason)
                if name == "invalid_N_zero":
                    replay = await client.controller.run(request)
                    record("duplicate_invalid_configuration",
                           replay.state == "REJECTED" and replay.reason == rejected.reason,
                           state=replay.state, reason=replay.reason)

            conflicting = await client.controller.run({**original,
                "inspection_time_ms": 200 if settings.inspection_time_ms != 200 else 100})
            record("same_id_changed_content", conflicting.state == "UNRESOLVED" and
                   "ID_CONFLICT" in (conflicting.reason or ""),
                   state=conflicting.state, reason=conflicting.reason)

            await job(1, settings)
            updated_settings = Settings(200 if settings.inspection_time_ms != 200 else 100,
                                        2 if settings.N != 2 else 3,
                                        -1 if settings.K != -1 else 1)
            updated = await client.configure(updated_settings)
            record("runtime_configuration_change", updated.state == "COMPLETED" and
                   (updated.result or {}).get("settings") == updated_settings.fields() and
                   (updated.result or {}).get("config_version") == initial_version + 1,
                   state=updated.state, version=(updated.result or {}).get("config_version"),
                   settings=(updated.result or {}).get("settings"))
            if updated.state == "COMPLETED":
                await job(2, updated_settings)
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
    return {"batch_id": batch, "settings": settings.fields(), "requested_jobs": 2,
            "fault_targets": {"duplicate_part": None, "reconnect_part": None},
            "mode": "command_checks", "setup": setup, "closure": closure,
            "checks": checks, "jobs": jobs, "events": events}


def export(path, profile, report):
    path.mkdir(parents=True, exist_ok=False)
    root = Path(__file__).resolve().parents[2]
    try:
        revision = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True,
                                           cwd=root,
                                           stderr=subprocess.DEVNULL).strip()
        dirty = bool(subprocess.check_output(["git", "status", "--porcelain", "--untracked-files=no"],
                                             text=True, cwd=root, stderr=subprocess.DEVNULL).strip())
    except (OSError, subprocess.CalledProcessError):
        revision, dirty = None, None
    metadata = {"recorded_utc": datetime.now(timezone.utc).isoformat(),
                "gateway_commit": revision, "gateway_worktree_dirty": dirty, "profile": profile,
                "endpoint": report.get("endpoint"), "policy": report.get("policy"),
                "firmware_sha256": report.get("firmware_sha256")}
    (path / "inspection.json").write_text(json.dumps({**metadata, **report}, indent=2) + "\n",
                                         encoding="utf-8")
    for name, rows, columns in (
        ("jobs", report["jobs"], ("part", "job_id", "outcome", "request_to_outcome_ns",
                                  "result", "evidence", "duplicate", "recovery", "logical_recovery_ns")),
        ("events", report["events"], ("elapsed_ns", "event", "application_bytes", "message")),
    ):
        with (path / f"{name}.csv").open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=columns)
            writer.writeheader()
            writer.writerows({key: json.dumps(value) if isinstance(value, dict) else value
                              for key, value in row.items()} for row in rows)
    if "checks" in report:
        with (path / "checks.csv").open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=("name", "passed", "observed"))
            writer.writeheader()
            writer.writerows({**row, "observed": json.dumps(row["observed"])}
                             for row in report["checks"])


def summarize(report):
    jobs = report["jobs"]
    completed = [row["request_to_outcome_ns"] / 1e6 for row in jobs if row["outcome"] == "COMPLETED"]
    recoveries = [row["logical_recovery_ns"] / 1e6 for row in jobs if "logical_recovery_ns" in row]
    requested = report["requested_jobs"]
    targets = report.get("fault_targets", {})
    duplicate = [row["duplicate"] for row in jobs if "duplicate" in row]
    counts = {"requested_jobs": report["requested_jobs"], "completed_jobs": len(completed),
              "attempted_jobs": len(jobs), "unattempted_jobs": max(0, requested - len(jobs)),
              "unsuccessful_jobs": requested - len(completed),
              "unresolved_jobs": sum(row["outcome"] == "UNRESOLVED" for row in jobs),
              "run_error_count": sum(row["event"] == "error" for row in report["events"]),
              "duplicate_verified": (any(item.get("verified") for item in duplicate)
                                     if targets.get("duplicate_part") is not None else None),
              "logical_recovery_verified": (bool(recoveries)
                                            if targets.get("reconnect_part") is not None else None),
              "completion_rate_percent": 100 * len(completed) / requested if requested else None,
              "closure": (report["closure"] or {}).get("state"),
              "latency_samples": len(completed),
              "mean_completed_ms": mean(completed) if completed else None,
              "median_completed_ms": median(completed) if completed else None,
              "p95_completed_ms": (quantiles(completed, n=20, method="inclusive")[-1]
                                   if len(completed) > 1 else None),
              "stdev_completed_ms": stdev(completed) if len(completed) > 1 else None,
              "recovery_samples": len(recoveries),
              "mean_logical_recovery_ms": mean(recoveries) if recoveries else None,
              "median_logical_recovery_ms": median(recoveries) if recoveries else None,
              "p95_logical_recovery_ms": (quantiles(recoveries, n=20, method="inclusive")[-1]
                                          if len(recoveries) > 1 else None),
              "stdev_logical_recovery_ms": stdev(recoveries) if len(recoveries) > 1 else None}
    if "checks" in report:
        counts["command_checks_passed"] = sum(row["passed"] for row in report["checks"])
        counts["command_checks_total"] = len(report["checks"])
    for stage in ("send", "receive"):
        counts[f"{stage}_application_bytes"] = sum(
            row["application_bytes"] for row in report["events"] if row["event"] == stage)
    return counts


def export_analysis(paths, reports, output):
    """Write per-run counts and raw completed-job distributions without hiding failures."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    output.mkdir(parents=True, exist_ok=False)
    rows = []
    groups = {}
    for path, report in zip(paths, reports):
        condition = report.get("mode") or ("fault" if any(value is not None for value in
                                   report.get("fault_targets", {}).values()) else "normal")
        profile = report["profile"]
        rows.append({"run": path.name, "profile": profile, "condition": condition,
                     **summarize(report)})
        if condition in ("normal", "fault"):
            groups.setdefault((profile, condition), []).extend(
                row["request_to_outcome_ns"] / 1e6 for row in report["jobs"]
                if row["outcome"] == "COMPLETED")
    with (output / "comparison.csv").open("w", newline="", encoding="utf-8") as stream:
        columns = list(dict.fromkeys(key for row in rows for key in row))
        writer = csv.DictWriter(stream, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)

    keys = [(carrier, condition) for condition in ("normal", "fault")
            for carrier in PROFILES if groups.get((carrier, condition))]
    if keys:
        fig, ax = plt.subplots(figsize=(max(7, 1.4 * len(keys)), 4.5))
        ax.boxplot([groups[key] for key in keys], tick_labels=[f"{p}\n{c}\nn={len(groups[p, c])}"
                                                               for p, c in keys], showfliers=True)
        ax.set_ylabel("Request to completed result (ms)")
        ax.set_title("Completed inspection jobs only; missing jobs counted in comparison.csv")
        ax.grid(axis="y", alpha=.25)
        fig.tight_layout()
        fig.savefig(output / "latency.png", dpi=160)
        plt.close(fig)

    fig, ax = plt.subplots(figsize=(max(7, .7 * len(rows)), 4.5))
    ax.bar(range(len(rows)), [row["completion_rate_percent"] for row in rows])
    failed_fault_checks = [index for index, row in enumerate(rows)
                           if row["condition"] == "fault" and
                           (row["duplicate_verified"] is False or
                            row["logical_recovery_verified"] is False)]
    if failed_fault_checks:
        ax.scatter(failed_fault_checks, [101] * len(failed_fault_checks),
                   color="crimson", marker="x", s=65, linewidths=2,
                   label="Fault check failed")
        ax.legend(loc="lower left")
    ax.set_xticks(range(len(rows)), [row["run"] for row in rows], rotation=60, ha="right")
    ax.set_ylabel("Completed / requested (%)")
    ax.set_ylim(0, 105)
    ax.set_title("Per-run inspection completion")
    ax.grid(axis="y", alpha=.25)
    fig.tight_layout()
    fig.savefig(output / "completion.png", dpi=160)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--physical", action="store_true")
    parser.add_argument("--command-checks", action="store_true",
                        help="separate B run for valid, invalid, duplicate, and runtime CONFIGURE checks")
    parser.add_argument("--profile", choices=PROFILES)
    parser.add_argument("--host")
    parser.add_argument("--port", type=int)
    parser.add_argument("--ca", help="PEM CA for the gateway MQTT connection")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--firmware-sha256", help="SHA-256 of the B .bin actually flashed")
    parser.add_argument("--analyze", type=Path, nargs="+")
    parser.add_argument("--analysis-output", type=Path,
                        help="new directory for comparison.csv and plots with --analyze")
    parser.add_argument("--jobs", type=int, help="jobs per measured run (default: 8)")
    parser.add_argument("--inspection-ms", type=int, default=100)
    parser.add_argument("--n", type=int, default=3)
    parser.add_argument("--k", type=int, default=0)
    parser.add_argument("--duplicate-part", type=int)
    parser.add_argument("--reconnect-part", type=int)
    args = parser.parse_args()
    if args.analyze:
        reports = []
        for path in args.analyze:
            report = json.loads((path / "inspection.json").read_text(encoding="utf-8"))
            reports.append(report)
            print(json.dumps({"source": str(path), "profile": report["profile"], **summarize(report)}))
        if args.analysis_output:
            if args.analysis_output.exists():
                parser.error("use a new --analysis-output directory")
            export_analysis(args.analyze, reports, args.analysis_output)
        return 0
    if args.analysis_output:
        parser.error("--analysis-output requires --analyze")
    count = 8 if args.jobs is None else args.jobs
    if not all((args.physical, args.profile, args.host, args.output)) or not 1 <= count <= 64:
        parser.error("provide --physical, --profile, --host, --output and 1–64 jobs")
    if args.output.exists() or any(part is not None and not 1 <= part <= count
                                  for part in (args.duplicate_part, args.reconnect_part)):
        parser.error("use a new output path and fault targets within the run")
    if args.firmware_sha256 and not re.fullmatch(r"[0-9a-fA-F]{64}", args.firmware_sha256):
        parser.error("--firmware-sha256 must be exactly 64 hexadecimal characters")
    client = make_inspection_client(args.profile, args.host, args.port, ca=args.ca)
    if args.command_checks and any(part is not None for part in (args.duplicate_part, args.reconnect_part)):
        parser.error("--command-checks cannot be combined with job fault targets")
    if args.command_checks and args.jobs is not None:
        parser.error("--command-checks uses two jobs; omit --jobs")
    settings = Settings(args.inspection_ms, args.n, args.k)
    report = asyncio.run(check_commands(client, settings) if args.command_checks else
                         measure(client, settings, count, args.duplicate_part, args.reconnect_part))
    report["policy"] = asdict(client.controller.policy)
    report["firmware_sha256"] = args.firmware_sha256.lower() if args.firmware_sha256 else None
    report["endpoint"] = {"host": args.host, "port": args.port or {"tcp": 5001, "mqtt": 1883,
                                                                  "modbus": 5502}[args.profile]}
    export(args.output, args.profile, report)
    summary = summarize(report)
    if args.duplicate_part is not None:
        summary["duplicate_verified"] = any(row.get("duplicate", {}).get("verified") for row in report["jobs"])
    if args.reconnect_part is not None:
        summary["recovery_verified"] = any("logical_recovery_ns" in row for row in report["jobs"])
    print(json.dumps(summary))
    return int(summary["completed_jobs"] != report["requested_jobs"] or summary["closure"] != "COMPLETED" or
               summary.get("duplicate_verified") is False or summary.get("recovery_verified") is False or
               (args.command_checks and (summary["command_checks_passed"] != 10 or
                                         summary["command_checks_total"] != 10)))


if __name__ == "__main__":
    raise SystemExit(main())
