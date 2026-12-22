"""Run or resume a versioned benchmark plan without reusing attempt IDs."""

import argparse
import asyncio
from contextlib import contextmanager
import csv
from dataclasses import asdict, dataclass, replace
from itertools import product
import json
import math
import os
from pathlib import Path

from .atr import PAYLOAD_SIZES
from .config import Condition, Profile, RunConfig
from .execution import TransportOptions, execute_run, physical_adapter, run_errors
from .faults import FaultPlan, demo_plan
from .transport import LoopClock


@dataclass(frozen=True)
class Cell:
    number: int
    config: RunConfig
    options: TransportOptions
    fault: FaultPlan | None


@dataclass(frozen=True)
class Campaign:
    mode: str
    first_test_id: int
    stabilization_s: float
    cells: tuple[Cell, ...]

    def plan(self) -> dict:
        return {"schema": 1, **asdict(self)}


def _choices(data, name, default):
    values = data.get(name, list(default))
    if not isinstance(values, list) or not values or len(set(values)) != len(values):
        raise ValueError(f"{name} must be a nonempty unique list")
    return values


def make_campaign(data: dict) -> Campaign:
    """Expand a selection in a fixed order, keeping fault scenarios separate."""
    allowed = {"mode", "profiles", "payload_sizes", "rates", "repetitions", "conditions",
               "message_count", "first_test_id", "response_deadline_s", "post_send_window_s",
               "max_outstanding", "stabilization_s", "fault_scenarios", "transports"}
    if set(data) - allowed:
        raise ValueError(f"unknown campaign settings: {sorted(set(data) - allowed)}")
    mode = data.get("mode", "software")
    if mode not in ("software", "physical-pilot", "physical"):
        raise ValueError("invalid campaign mode")
    count = data.get("message_count", 500)
    first_id = data.get("first_test_id", 1)
    stabilization = data.get("stabilization_s", 0)
    if type(stabilization) not in (int, float) or not math.isfinite(stabilization) or not 0 <= stabilization <= 10:
        raise ValueError("stabilization_s must be in 0..10")
    profiles = tuple(Profile(p) for p in _choices(data, "profiles", Profile))
    conditions = tuple(Condition(c) for c in _choices(data, "conditions", Condition))
    options = {Profile(key): TransportOptions(**value) for key, value in data.get("transports", {}).items()}
    plans = tuple(FaultPlan(**item) for item in data.get("fault_scenarios", []))
    if len({plan.name for plan in plans}) != len(plans):
        raise ValueError("fault scenario names must be unique")
    cells = []
    for profile, size, rate, repetition, condition in product(
        profiles, _choices(data, "payload_sizes", PAYLOAD_SIZES), _choices(data, "rates", (10, 50)),
        _choices(data, "repetitions", (1, 2, 3)), conditions,
    ):
        config = RunConfig(first_id, size, rate, repetition, profile, condition, message_count=count,
                           response_deadline_s=data.get("response_deadline_s", 0.25),
                           post_send_window_s=data.get("post_send_window_s", 0.25),
                           max_outstanding=data.get("max_outstanding", 32),
                           software=mode == "software", pilot=mode == "physical-pilot")
        selected = (None,) if condition is Condition.NORMAL else (plans or (demo_plan(count),))
        for plan in selected:
            if plan is not None:
                plan.validate_count(count)
            planned_id = first_id + len(cells)
            if planned_id > 65535:
                raise ValueError("campaign exceeds available test IDs")
            cells.append(Cell(len(cells) + 1, replace(config, test_id=planned_id),
                              options.get(profile, TransportOptions()), plan))
    if mode != "software":
        for profile in profiles:
            physical_adapter(profile, options.get(profile, TransportOptions()), LoopClock())
    return Campaign(mode, first_id, stabilization, tuple(cells))


def write_json(path: Path, document: dict) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(document, sort_keys=True, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


@contextmanager
def campaign_lock(output: Path):
    """Release the single-writer lock automatically on process exit or crash."""
    with (output / ".lock").open("a+b") as stream:
        stream.seek(0, os.SEEK_END)
        if stream.tell() == 0:
            stream.write(b"\0")
            stream.flush()
        stream.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise OSError("campaign output is already locked") from exc
        yield


def attempts(output: Path):
    """Read reserved attempt IDs even if an interruption prevented a state write."""
    runs = output / "runs"
    if not runs.is_dir():
        return
    for directory in sorted(runs.iterdir()):
        if not directory.is_dir():
            continue
        cell, test_id = (int(part) for part in directory.name.split("-"))
        state = directory / "attempt.json"
        yield directory, (read_json(state) if state.exists() else {
            "cell": cell, "test_id": test_id, "status": "running",
        })


async def execute_campaign(campaign: Campaign, output: Path, *, resume: bool = False,
                           max_runs: int | None = None, work=execute_run) -> int:
    plan_path = output / "campaign.json"
    if resume and not plan_path.is_file():
        raise ValueError("resume requires an existing campaign manifest")
    output.mkdir(parents=True, exist_ok=resume)
    with campaign_lock(output):
        plan = json.loads(json.dumps(campaign.plan()))
        if resume:
            if read_json(plan_path) != plan:
                raise ValueError("resume configuration differs from the saved campaign plan")
        else:
            write_json(plan_path, plan)
        (output / "runs").mkdir(exist_ok=True)

        next_id = campaign.first_test_id
        completed: set[int] = set()
        failures: set[int] = set()
        for directory, state in attempts(output):
            next_id = max(next_id, state["test_id"] + 1)
            if state["status"] == "running":
                manifest = directory / "data/manifest.json"
                if manifest.is_file():
                    # A finished export survived; keep it instead of rerunning the cell.
                    try:
                        with (directory / "data/summary.csv").open(newline="", encoding="utf-8") as stream:
                            summary = next(csv.DictReader(stream))
                        state["status"] = ("failed" if int(summary["transport_errors"]) or
                                           int(summary["timing_errors"]) else "complete")
                    except (OSError, ValueError, KeyError, StopIteration):
                        state["status"] = "failed"
                else:
                    state["status"] = "aborted"
                state["detail"] = "recovered interrupted campaign state"
                write_json(directory / "attempt.json", state)
            if state["status"] in ("complete", "failed"):
                completed.add(state["cell"])
            if state["status"] == "failed":
                failures.add(state["cell"])

        started = 0
        for cell in campaign.cells:
            if cell.number in completed:
                continue
            if max_runs is not None and started == max_runs:
                break
            if next_id > 65535:
                raise ValueError("campaign test IDs exhausted")
            config = replace(cell.config, test_id=next_id)
            directory = output / "runs" / f"{cell.number:06d}-{next_id:05d}"
            directory.mkdir()
            state = {"cell": cell.number, "test_id": next_id, "status": "running"}
            state_path = directory / "attempt.json"
            write_json(state_path, state)
            print(f"{cell.number}/{len(campaign.cells)} test ID {next_id} {config.profile.value} "
                  f"{config.condition.value} {config.payload_size} B {config.rate} msg/s", flush=True)
            next_id += 1
            started += 1
            try:
                result = await work(config, cell.options, LoopClock(), directory / "data",
                                    fault_plan=cell.fault, stabilization_s=campaign.stabilization_s)
                errors = run_errors(result)
                state.update(status="failed" if errors else "complete", detail=errors[0] if errors else "")
            except (ValueError, OSError) as exc:
                state.update(status="failed", detail=str(exc))
            except asyncio.CancelledError:
                state.update(status="aborted", detail="execution cancelled")
                write_json(state_path, state)
                raise
            write_json(state_path, state)
            print(f"  {state['status']}", flush=True)
            if state["status"] == "failed":
                failures.add(cell.number)
        return len(failures)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--execute-physical", action="store_true")
    parser.add_argument("--max-runs", type=int)
    args = parser.parse_args(argv)
    try:
        campaign = make_campaign(read_json(args.config))
        if args.dry_run:
            print(json.dumps(campaign.plan(), indent=2))
            return 0
        if args.output is None or (args.max_runs is not None and args.max_runs < 1):
            raise ValueError("execution requires --output and a positive --max-runs if supplied")
        if campaign.mode != "software" and not args.execute_physical:
            raise ValueError("physical execution requires --execute-physical")
        return int(bool(asyncio.run(execute_campaign(campaign, args.output, resume=args.resume,
                                                     max_runs=args.max_runs))))
    except (ValueError, TypeError, OSError) as exc:
        parser.error(str(exc))
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
