"""Exclusive UART mode control and separately stored benchmark results."""

import asyncio
import os
from pathlib import Path
import secrets
import time

from gateway.benchmark.config import Condition, Profile, RunConfig
from gateway.benchmark.execution import TransportOptions, execute_run, run_errors
from gateway.benchmark.faults import demo_plan
from gateway.benchmark.metrics import summarize
from gateway.benchmark.transport import LoopClock
from gateway.production.framing import SlipDecoder, decode_atr, encode_atr, slip_encode

CONTROL_SEQ = 0xFFFFFFFE
MODE_ACTIONS = {"mode_benchmark", "mode_production", "benchmark_start"}


def serial_mode(port, destination):
    """Use a temporary exclusive handle, then confirm the post-restart mode."""
    import serial
    adapter = serial.Serial(baudrate=115200, timeout=0.05, write_timeout=0.25, exclusive=True)
    adapter.port = port
    adapter.dtr = adapter.rts = False
    adapter.open()
    try:
        if os.name == "posix":
            import fcntl
            import termios
            fcntl.ioctl(adapter.fileno(), termios.TIOCEXCL)
        decoder = SlipDecoder()

        def exchange(command, timeout):
            nonce = secrets.token_bytes(16)
            wire = slip_encode(encode_atr(0, CONTROL_SEQ, b"M2A" + command + nonce))
            if adapter.write(wire) != len(wire):
                raise OSError("short mode control write")
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                for frame in decoder.feed(adapter.read(256)):
                    try:
                        test_id, seq, body = decode_atr(frame)
                    except ValueError:
                        continue
                    if test_id == 0 and seq == CONTROL_SEQ and len(body) == 20 and body[:3] == b"M2R" and body[4:] == nonce:
                        return body[3:4]
            return None

        time.sleep(0.35)
        adapter.reset_input_buffer()
        if exchange(destination, 1) == b"!":
            raise OSError("A declined the mode switch")
        time.sleep(0.5)
        end = time.monotonic() + 4
        while time.monotonic() < end:
            if exchange(b"?", 0.4) == destination:
                return
        raise OSError("A did not confirm the requested mode after restart")
    finally:
        adapter.close()


class Modes:
    def __init__(self, port, output, *, station_host=None, broker_host=None, broker_port=1883, transition=serial_mode):
        self.port, self.output = port, Path(output)
        self.station_host, self.broker_host = station_host, broker_host
        self.broker_port = broker_port
        self.transition = transition
        self.state = "production"
        self.last = None
        self.next_id = 1 + secrets.randbelow(60000)

    def configuration(self, body):
        profile = Profile(body["profile"])
        mqtt = profile in (Profile.MQTT_QOS_0, Profile.MQTT_QOS_1)
        host = self.broker_host if mqtt else self.station_host
        if profile is not Profile.USB_SERIAL and not host:
            raise ValueError("this benchmark endpoint is not configured on the gateway")
        condition = Condition(body.get("condition", Condition.NORMAL.value))
        config = RunConfig(self.next_id, body["payload_size"], body["rate"], 1, profile, condition,
                           message_count=body["messages"], pilot=body["messages"] != 500)
        if condition is Condition.CONTROLLED_FAULT and config.message_count < 7:
            raise ValueError("The standard fault plan needs at least 7 messages")
        return config, TransportOptions(serial_port=self.port, host=host, serial_settle=0.2,
                                        port=self.broker_port if mqtt else None)

    async def switch(self, service, destination):
        self.state = "transition"
        try:
            async with service.station_access:
                await service.core.a.close()
                await asyncio.to_thread(self.transition, self.port, b"B" if destination == "benchmark" else b"P")
                if destination == "production":
                    replacement = service.factories["A"]()
                    try:
                        heartbeat = await replacement.connect()
                        if heartbeat["run_open"] or heartbeat["state"] != "IDLE" or not replacement.link.fresh:
                            raise OSError("A returned without a fresh closed production scope")
                    except BaseException:
                        await replacement.close()
                        raise
                    service.core.a = replacement
                    service._observe("A", replacement)
                self.state = destination
        except BaseException:
            self.state = "fault"
            raise

    async def benchmark(self, body):
        config, options = self.configuration(body)
        fault_plan = demo_plan(config.message_count) if config.condition is Condition.CONTROLLED_FAULT else None
        self.next_id = self.next_id % 65535 + 1
        run = "run-" + secrets.token_hex(12)
        self.last = {"run": run, "profile": config.profile.value, "payload_size": config.payload_size,
                     "rate": config.rate, "messages": config.message_count, "condition": config.condition.value,
                     "state": "running", "metrics": None}
        try:
            result = await execute_run(config, options, LoopClock(), self.output / run, fault_plan=fault_plan)
            self.last.update(metrics=summarize(result))
            errors = run_errors(result)
            if errors:
                raise OSError(errors[0])
            self.last.update(state="complete")
        except BaseException:
            self.last.update(state="failed")
            raise
        return run
