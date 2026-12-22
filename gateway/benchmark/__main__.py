"""Run an explicitly labelled software or ESP32 A benchmark."""

import argparse
import asyncio
from pathlib import Path
import sys

from .config import Condition, Profile, RunConfig
from .drivers.serial import SerialTransport
from .drivers.tcp import TcpTransport
from .drivers.udp import UdpTransport
from .export import export_run
from .mock import MockTransport, fault_replies, normal_replies
from .runner import run_benchmark
from .transport import LoopClock


def _physical_driver(args: argparse.Namespace, profile: Profile, clock: LoopClock
                     ) -> SerialTransport | TcpTransport | UdpTransport:
    if profile is Profile.USB_SERIAL:
        if not args.serial_port:
            raise ValueError("USB serial requires --serial-port")
        return SerialTransport(args.serial_port, clock, baud=args.baud,
                               write_timeout_s=args.io_timeout, settle_s=args.serial_settle)
    if profile not in (Profile.TCP, Profile.UDP):
        raise ValueError("physical runs support usb-serial, tcp and udp")
    if not args.host:
        raise ValueError("network profiles require --host")
    io = {"io_timeout_s": args.io_timeout, "buffer_bytes": args.socket_buffer}
    if profile is Profile.TCP:
        port = 5101 if args.port is None else args.port
        if port == 5001:
            raise ValueError("TCP port 5001 is reserved for Milestone 1 inspection")
        return TcpTransport(args.host, port, clock, connect_timeout_s=args.connect_timeout,
                            nodelay=args.tcp_profile == "nodelay", **io)
    return UdpTransport(args.host, 5102 if args.port is None else args.port, clock,
                        local_port=args.local_port, setup_timeout_s=args.connect_timeout, **io)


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
    parser.add_argument("--messages", type=int, default=500)
    parser.add_argument("--deadline", type=float, default=0.25)
    parser.add_argument("--observation-window", type=float, default=0.25)
    parser.add_argument("--max-outstanding", type=int, default=32)
    parser.add_argument("--serial-port", help="exclusive COM or tty device for ESP32 A")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--serial-settle", type=float, default=1.0)
    parser.add_argument("--host", help="ESP32 A IPv4 address or hostname")
    parser.add_argument("--port", type=int, help="remote port, default TCP 5101 or UDP 5102")
    parser.add_argument("--local-port", type=int, default=0, help="UDP source port, default ephemeral")
    parser.add_argument("--connect-timeout", type=float, default=3.0)
    parser.add_argument("--io-timeout", type=float, default=1.0)
    parser.add_argument("--socket-buffer", type=int, default=8192)
    parser.add_argument("--tcp-profile", choices=("nodelay", "nagle"), default="nodelay")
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
        if args.output.exists():
            parser.error("output directory already exists")
        clock = LoopClock()
        if args.software:
            controlled = config.condition == Condition.CONTROLLED_FAULT
            transport = MockTransport(clock, fault_replies if controlled else normal_replies)
            adapter = "mock-controlled-v1" if controlled else "mock-normal-v1"
        else:
            transport = _physical_driver(args, config.profile, clock)
            adapter = config.profile.value
        result = asyncio.run(run_benchmark(config, transport, clock))
        settings = {} if args.software else transport.settings()
        export_run(result, args.output, adapter=adapter, settings=settings)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    label = "Software-only" if args.software else ("Physical pilot" if args.pilot else "Physical")
    print(f"{label} benchmark exported to {args.output}")
    failures = [event.detail for event in result.events if event.kind == "transport_error"]
    if failures:
        print(f"{len(failures)} transport errors. First error: {failures[0]}", file=sys.stderr)
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
