"""Manual physical B reboot experiment; never synthesizes a reset or Wi-Fi loss."""

import argparse
import asyncio
import csv
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import subprocess
import threading
import time

from .client import BClient, Settings
from .evaluate import fresh_execution_count
from .wire import ProtocolError, Restarted


def assess(report):
    """Keep failed/late manual actions and unsafe accounting visible."""
    before, after = report.get("before", {}), report.get("after", {})
    original = report.get("original_outcome")
    checks = {
        "boot_changed": bool(before.get("boot_id") and after.get("boot_id") and
                             before["boot_id"] != after["boot_id"]),
        "new_boot_idle_closed": after.get("state") == "IDLE" and after.get("run_open") is False,
        "old_request_fenced": report.get("stale_replay", {}).get("state") == "UNRESOLVED",
        "fresh_job_completed": report.get("fresh_outcome", {}).get("state") == "COMPLETED",
        "fresh_verdict_correct": (report.get("fresh_outcome", {}).get("result") or {}).get("verdict") == "PASS",
        "duplicate_no_execution": report.get("duplicate", {}).get("verified") is True,
        "fresh_run_closed": report.get("closure", {}).get("state") == "COMPLETED",
        "ready_after_recovery": report.get("ready", {}).get("state") == "IDLE" and
                                report.get("ready", {}).get("run_open") is False,
        "no_experiment_errors": not report.get("errors"),
    }
    if report["scenario"] == "accepted-reboot":
        checks["accepted_before_fault"] = bool(report.get("accepted_ns"))
        checks["old_job_explicitly_unresolved"] = bool(original and original["state"] == "UNRESOLVED")
        checks["original_not_completed_before_reboot"] = report.get("completed_before_reboot") is False
    return {"checks": checks, "passed": all(checks.values()),
            "physical_wifi_loss_tested": False,
            "scope": "standalone physical reboot; no ESP32 A or operator validation"}


def provenance(repository):
    git = ["git", "-c", f"safe.directory={repository.as_posix()}", "-C", str(repository)]
    try:
        return {"gateway_commit": subprocess.check_output(
                    [*git, "rev-parse", "HEAD"], text=True, stderr=subprocess.PIPE).strip(),
                "gateway_worktree_dirty": bool(subprocess.check_output(
                    [*git, "status", "--porcelain"], text=True, stderr=subprocess.PIPE).strip())}
    except (OSError, subprocess.CalledProcessError) as exc:
        return {"gateway_commit": None, "provenance_warning": str(exc)}


async def wait_ready(client, timeout):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        try:
            return await client.connect()
        except (OSError, TimeoutError, ProtocolError, asyncio.IncompleteReadError) as exc:
            last = exc
            if isinstance(exc, Restarted):
                raise
            await asyncio.sleep(.25)
    raise TimeoutError(f"station greeting deadline: {last}")


async def experiment(args, emit):
    report = {"scenario": args.scenario, "errors": [], "physical_wifi_loss_tested": False,
              "operator_action": "press only B EN/RESET once after RESET_B_NOW",
              "firmware_sha256": args.firmware_sha256, "endpoint": {"host": args.host, "port": args.port}}
    accepted = asyncio.Event()
    request = None
    original_task = None
    fresh = None

    def observe(kind, message):
        emit(kind, message)
        if request and kind == "receive" and message.get("job_id") == request.get("job_id"):
            if message.get("type") == "ACCEPTED":
                report.setdefault("accepted_ns", time.perf_counter_ns())
                accepted.set()

    old = BClient(args.host, args.port, log=observe)
    report["policy"] = asdict(old.controller.policy)
    try:
        before = report["before"] = await wait_ready(old, 8)
        if before["state"] != "IDLE" or before["run_open"]:
            raise ValueError("B must be idle with no open run; reconcile existing work first")
        old.select_run(old.ids.new("REBOOT"), before["run_no"] + 1)
        if args.scenario == "accepted-reboot":
            setup = await old.configure(Settings(args.inspection_ms, 3, -1))
            report["setup"] = asdict(setup)
            if setup.state != "COMPLETED":
                raise ValueError("pre-fault configuration did not complete")
            request = old.inspection(1)
            report["original_request"] = request
            original_task = asyncio.create_task(old.controller.run(
                request, duration_ms=args.inspection_ms, expected_settings=old.settings.fields()))
            await asyncio.wait_for(accepted.wait(), 8)
        else:
            # Never transmitted; tests old-boot admission after an idle reset.
            request = old.request("CONFIGURE", **Settings(100, 3, -1).fields())
            report["stale_request"] = request
        report["action_requested_ns"] = time.perf_counter_ns()
        emit("RESET_B_NOW", {"scenario": args.scenario, "boot_id": before["boot_id"],
                             "timeout_s": args.action_timeout})
        deadline = time.monotonic() + args.action_timeout
        while time.monotonic() < deadline:
            if original_task and original_task.done():
                outcome = original_task.result()
                if outcome.state == "COMPLETED":
                    report["completed_before_reboot"] = True
            if not old.link.fresh:
                if "connection_loss_observed_ns" not in report:
                    report["connection_loss_observed_ns"] = time.perf_counter_ns()
                    emit("connection_not_fresh", {"failure": str(old.link.failure),
                                                 "boot_id": old.link.boot_id})
                try:
                    await old.connect()
                except Restarted:
                    report["reboot_detected_ns"] = time.perf_counter_ns()
                    break
                except (OSError, TimeoutError, ProtocolError, asyncio.IncompleteReadError):
                    pass
            await asyncio.sleep(.1)
        else:
            raise TimeoutError("No different B boot observed within the physical-action window")
        if original_task:
            report["original_outcome"] = asdict(await asyncio.wait_for(original_task, 5))
            report.setdefault("completed_before_reboot", False)
        await old.close()
        fresh = BClient(args.host, args.port, log=observe)
        after = report["after"] = await wait_ready(fresh, 15)
        emit("new_boot_discovered", after)
        if after["boot_id"] == before["boot_id"] or after["state"] != "IDLE" or after["run_open"]:
            raise ValueError("new boot must be different, idle, and closed")
        # An old immutable request must not be readdressed to the new boot.
        report["stale_replay"] = asdict(await fresh.controller.run(request))
        fresh.select_run(fresh.ids.new("FRESH"), after["run_no"] + 1)
        report["fresh_setup"] = asdict(await fresh.configure(Settings(100, 3, -1)))
        if report["fresh_setup"]["state"] != "COMPLETED":
            raise ValueError("fresh configuration did not complete")
        result = await fresh.inspect(2)
        report["fresh_outcome"] = asdict(result)
        baseline = await fresh_execution_count(fresh.link)
        replay = await fresh.inspect(2, identifier=result.identifier)
        count = await fresh_execution_count(fresh.link)
        report["duplicate"] = {"outcome": asdict(replay), "executions_before": baseline,
                               "executions_after": count,
                               "verified": result.state == replay.state == "COMPLETED" and
                               replay.result == result.result and baseline is not None and count == baseline}
        report["closure"] = asdict(await fresh.close_run())
        await fresh_execution_count(fresh.link)
        report["ready"] = dict(fresh.link.heartbeat or {})
        report["ready_ns"] = time.perf_counter_ns()
    except Exception as exc:
        report["errors"].append({"type": type(exc).__name__, "detail": str(exc)})
        emit("experiment_error", report["errors"][-1])
    finally:
        if original_task:
            if not original_task.done():
                original_task.cancel()
            result = await asyncio.gather(original_task, return_exceptions=True)
            if not isinstance(result[0], BaseException):
                report.setdefault("original_outcome", asdict(result[0]))
        # Best-effort close only the original boot's scope; never recover by
        # rewriting its identity. Preserve uncertainty if a physical action failed.
        if (report.get("setup", {}).get("state") == "COMPLETED" and old.link.fresh and
                old.link.boot_id == report.get("before", {}).get("boot_id")):
            try:
                report["original_scope_cleanup"] = asdict(await old.close_run())
            except Exception as exc:
                report["cleanup_error"] = str(exc)
        await old.close()
        if fresh:
            await fresh.close()
    report["assessment"] = assess(report)
    report["original_job_disposition"] = (report.get("original_outcome", {}).get("state", "UNRESOLVED")
                                          if args.scenario == "accepted-reboot" else "NOT_SUBMITTED")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--physical", action="store_true")
    parser.add_argument("--scenario", required=True, choices=("idle-reboot", "accepted-reboot"))
    parser.add_argument("--host", required=True)
    parser.add_argument("--port", type=int, default=5001)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--firmware-sha256", required=True)
    parser.add_argument("--serial-port")
    parser.add_argument("--dumpcap", type=Path)
    parser.add_argument("--capture-interface")
    parser.add_argument("--action-timeout", type=float, default=150)
    parser.add_argument("--inspection-ms", type=int, default=180000)
    args = parser.parse_args()
    if not args.physical or not re.fullmatch(r"[0-9a-fA-F]{64}", args.firmware_sha256):
        parser.error("--physical and a 64-character firmware SHA-256 are required")
    if not 1 <= args.port <= 65535 or not 1 <= args.action_timeout <= 300:
        parser.error("invalid port or action timeout")
    if not args.action_timeout * 1000 + 10000 < args.inspection_ms <= 600000:
        parser.error("inspection duration must exceed the manual-action window by more than 10 s")
    if bool(args.dumpcap) != bool(args.capture_interface):
        parser.error("provide both --dumpcap and --capture-interface")
    args.output.mkdir(parents=True, exist_ok=False)
    start = time.perf_counter_ns()
    events = []
    journal = (args.output / "events.jsonl").open("x", encoding="utf-8")

    def emit(kind, message):
        event = {"elapsed_ns": time.perf_counter_ns() - start,
                 "utc": datetime.now(timezone.utc).isoformat(), "event": kind, "message": message}
        events.append(event)
        journal.write(json.dumps(event) + "\n")
        journal.flush()
        if kind not in {"send", "receive", "heartbeat"}:
            print(json.dumps(event), flush=True)

    capture = None
    capture_log = None
    serial_stop = threading.Event()
    serial_thread = None
    port = None
    try:
        if args.serial_port:
            import serial
            port = serial.Serial(port=None, baudrate=115200, timeout=.2)
            port.dtr = port.rts = False
            port.port = args.serial_port
            port.open()

            def serial_worker():
                with (args.output / "b-serial.log").open("xb") as raw:
                    while not serial_stop.is_set():
                        try:
                            data = port.read(4096)
                            if data:
                                raw.write(data)
                                raw.flush()
                        except Exception:
                            return
            serial_thread = threading.Thread(target=serial_worker, daemon=True)
            serial_thread.start()
        if args.dumpcap:
            capture_log = (args.output / "capture.log").open("xb")
            capture = subprocess.Popen([str(args.dumpcap), "-i", args.capture_interface,
                                        "-f", f"host {args.host} and tcp port {args.port}",
                                        "-w", str(args.output / "capture.pcapng"), "-q"],
                                       stdout=capture_log, stderr=capture_log)
            time.sleep(.5)
            if capture.poll() is not None:
                raise RuntimeError("packet capture failed; inspect capture.log")
        report = asyncio.run(experiment(args, emit))
        report["recorded_utc"] = datetime.now(timezone.utc).isoformat()
        repository = Path(__file__).resolve().parents[2]
        report.update(provenance(repository))
        report["fixture_sha256"] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
        report["serial_port"] = args.serial_port
        report["capture_requested"] = bool(args.dumpcap)
        (args.output / "resilience.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        with (args.output / "checks.csv").open("x", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(("check", "passed"))
            writer.writerows(report["assessment"]["checks"].items())
        print(json.dumps(report["assessment"]), flush=True)
        return int(not report["assessment"]["passed"])
    finally:
        serial_stop.set()
        if serial_thread:
            serial_thread.join(2)
        if port:
            port.close()
        if capture:
            capture.terminate()
            try:
                capture.wait(timeout=5)
            except subprocess.TimeoutExpired:
                capture.kill()
                capture.wait()
        if capture_log:
            capture_log.close()
        journal.close()


if __name__ == "__main__":
    raise SystemExit(main())
