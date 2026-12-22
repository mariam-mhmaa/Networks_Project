"""Run an explicitly labelled software or ESP32 A benchmark."""

import argparse
import asyncio
from dataclasses import fields
import json
from pathlib import Path
import sys

from .config import Condition, Profile, RunConfig
from .execution import TransportOptions, execute_run, run_errors
from .faults import FaultPlan, demo_plan
from .transport import LoopClock


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--software", action="store_true", help="scripted mock transport")
    mode.add_argument("--physical", action="store_true", help="open a real ESP32 A transport")
    parser.add_argument("--pilot", action="store_true", help="label a short physical setup run")
    parser.add_argument("--output", required=True, type=Path, help="new directory for run evidence")
    parser.add_argument("--test-id", type=int, default=1)
    parser.add_argument("--payload-size", type=int, default=16)
    parser.add_argument("--rate", type=int, default=10)
    parser.add_argument("--repetition", type=int, default=1)
    parser.add_argument("--profile", choices=[p.value for p in Profile])
    parser.add_argument("--condition", choices=[c.value for c in Condition], default=Condition.NORMAL.value)
    parser.add_argument("--fault-file", type=Path)
    parser.add_argument("--stabilization", type=float, default=0)
    parser.add_argument("--messages", type=int, default=500)
    parser.add_argument("--deadline", type=float, default=0.25)
    parser.add_argument("--observation-window", type=float, default=0.25)
    parser.add_argument("--max-outstanding", type=int, default=32)
    defaults = TransportOptions()
    for item in fields(defaults):
        value = getattr(defaults, item.name)
        kind = (int if item.name == "port" else str) if value is None else type(value)
        parser.add_argument("--" + item.name.replace("_", "-"), default=value, type=kind)
    args = parser.parse_args(argv)
    try:
        if args.physical and args.profile is None:
            raise ValueError("physical runs require an explicit --profile")
        config = RunConfig(
            test_id=args.test_id, payload_size=args.payload_size, rate=args.rate,
            repetition=args.repetition, profile=Profile(args.profile or Profile.UDP.value),
            condition=Condition(args.condition),
            message_count=args.messages, response_deadline_s=args.deadline,
            post_send_window_s=args.observation_window, max_outstanding=args.max_outstanding,
            software=args.software, pilot=args.pilot,
        )
        plan = None
        if args.fault_file is not None:
            plan = FaultPlan(**json.loads(args.fault_file.read_text(encoding="utf-8")))
        elif config.condition is Condition.CONTROLLED_FAULT:
            plan = demo_plan(config.message_count)
        options = TransportOptions(**{item.name: getattr(args, item.name) for item in fields(defaults)})
        result = asyncio.run(execute_run(config, options, LoopClock(), args.output,
                                         fault_plan=plan, stabilization_s=args.stabilization))
    except (ValueError, TypeError, OSError) as exc:
        parser.error(str(exc))
    label = "Software-only" if args.software else ("Physical pilot" if args.pilot else "Physical")
    print(f"{label} benchmark exported to {args.output}")
    failures = run_errors(result)
    if failures:
        print(f"{len(failures)} benchmark errors. First error is {failures[0]}", file=sys.stderr)
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
