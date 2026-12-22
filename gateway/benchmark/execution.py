"""Shared single-run execution for the CLI and campaign planner."""

import asyncio
from dataclasses import dataclass
from pathlib import Path

from .config import Profile, RunConfig
from .diagnostics import compare_samples, sample
from .drivers.modbus import ModbusTransport
from .drivers.mqtt import MqttTransport
from .drivers.serial import SerialTransport
from .drivers.tcp import TcpTransport
from .drivers.udp import UdpTransport
from .export import export_run
from .faults import FaultPlan
from .mock import MockTransport
from .runner import RunResult, run_benchmark
from .transport import Clock


@dataclass(frozen=True)
class TransportOptions:
    serial_port: str | None = None
    baud: int = 115200
    serial_settle: float = 1.0
    host: str | None = None
    port: int | None = None
    local_port: int = 0
    connect_timeout: float = 3.0
    io_timeout: float = 1.0
    socket_buffer: int = 8192
    tcp_profile: str = "nodelay"
    mqtt_device: str = "a"
    modbus_poll: float = 0.01
    diagnostic_host: str | None = None
    diagnostic_port: int = 5103


def physical_adapter(profile: Profile, options: TransportOptions, clock: Clock):
    if profile is Profile.USB_SERIAL:
        if not options.serial_port:
            raise ValueError("USB serial requires --serial-port or serial_port")
        return SerialTransport(options.serial_port, clock, baud=options.baud,
                               write_timeout_s=options.io_timeout, settle_s=options.serial_settle)
    if not options.host:
        raise ValueError("network profiles require --host or host")
    default_port = {Profile.TCP: 5101, Profile.UDP: 5102, Profile.MODBUS_TCP: 1502}.get(profile, 1883)
    port = default_port if options.port is None else options.port
    io = {"io_timeout_s": options.io_timeout}
    if profile in (Profile.TCP, Profile.MODBUS_TCP) and port == 5001:
        raise ValueError("TCP port 5001 is reserved for Milestone 1 inspection")
    if profile is Profile.TCP:
        if options.tcp_profile not in ("nodelay", "nagle"):
            raise ValueError("TCP profile must be nodelay or nagle")
        return TcpTransport(options.host, port, clock, connect_timeout_s=options.connect_timeout,
                            nodelay=options.tcp_profile == "nodelay", buffer_bytes=options.socket_buffer, **io)
    if profile is Profile.UDP:
        return UdpTransport(options.host, port, clock, local_port=options.local_port,
                            setup_timeout_s=options.connect_timeout, buffer_bytes=options.socket_buffer, **io)
    if profile is Profile.MODBUS_TCP:
        return ModbusTransport(options.host, port, clock, connect_timeout_s=options.connect_timeout,
                               poll_s=options.modbus_poll, **io)
    return MqttTransport(options.host, port, clock, qos=int(profile is Profile.MQTT_QOS_1),
                         connect_timeout_s=options.connect_timeout, device=options.mqtt_device, **io)


async def execute_run(config: RunConfig, options: TransportOptions, clock: Clock, output: Path, *,
                      fault_plan: FaultPlan | None = None, stabilization_s: float = 0) -> RunResult:
    if output.exists():
        raise FileExistsError(f"output directory already exists: {output}")
    if config.software:
        transport = MockTransport(clock, max_outstanding=1 if config.profile is Profile.MODBUS_TCP else None)
        adapter = "mock-normal-v1" if fault_plan is None else "mock-fault-plan-v1"
    else:
        transport = physical_adapter(config.profile, options, clock)
        adapter = config.profile.value
    before = None
    if not config.software and options.diagnostic_host:
        before = await sample(options.diagnostic_host, options.diagnostic_port)
    result = await run_benchmark(config, transport, clock, fault_plan=fault_plan, stabilization_s=stabilization_s)
    settings = {} if config.software else transport.settings()
    settings["stabilization_s"] = stabilization_s
    if before is not None:
        after = await sample(options.diagnostic_host, options.diagnostic_port)
        settings["diagnostics"] = {"host": options.diagnostic_host, "port": options.diagnostic_port,
                                   **compare_samples(before, after)}
    await asyncio.to_thread(export_run, result, output, adapter=adapter, settings=settings)
    return result


def run_errors(result: RunResult) -> list[str]:
    return [event.detail for event in result.events if event.kind in ("transport_error", "timing_error")]
