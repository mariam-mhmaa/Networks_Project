import asyncio
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from gateway.benchmark.mock import MockTransport
from gateway.operator.mode import Modes
from gateway.operator.service import AdmissionError, OperatorService


class Handle:
    def __init__(self, trace, name):
        self.trace, self.name = trace, name
        self.link = SimpleNamespace(fresh=True, heartbeat={"run_open": False})

    async def close(self):
        self.trace.append(("close", self.name))

    async def connect(self):
        self.trace.append(("connect", self.name))
        return {"run_open": False, "state": "IDLE"}


class ModeTests(unittest.IsolatedAsyncioTestCase):
    def subject(self, trace, transition):
        service = object.__new__(OperatorService)
        service.core = SimpleNamespace(state="IDLE", active=None, a=Handle(trace, "original"),
            b=SimpleNamespace(active=None, client=Handle(trace, "inspection"), batch_id=None))
        service.modes = Modes("COM-test", "temp", transition=transition)
        service.station_access = asyncio.Lock()
        service.factories = {"A": lambda: Handle(trace, "replacement")}
        service._observe = lambda station, client: trace.append(("observe", station))
        return service

    async def test_active_production_fences_benchmark_and_restores_production(self):
        trace = []
        service = self.subject(trace, lambda port, mode: trace.append((port, mode)))
        body = {"schema_version": 1, "cmd_id": "id", "operator_id": "op", "gateway_id": "gw"}
        service.core.state = "RUNNING"
        with self.assertRaises(AdmissionError):
            service._validate("mode_benchmark", body)
        service.core.state = "IDLE"
        service._validate("mode_benchmark", body)
        await service.modes.switch(service, "benchmark")
        with self.assertRaises(AdmissionError):
            service._validate("start", body)
        await service.modes.switch(service, "production")
        self.assertEqual(service.modes.state, "production")
        self.assertEqual(trace, [("close", "original"), ("COM-test", b"B"),
                                 ("close", "original"), ("COM-test", b"P"),
                                 ("connect", "replacement"), ("observe", "A")])

    async def test_failure_is_visible_and_does_not_admit_production(self):
        def failed(port, mode):
            raise OSError("no response")
        service = self.subject([], failed)
        with self.assertRaises(OSError):
            await service.modes.switch(service, "benchmark")
        self.assertEqual(service.modes.state, "fault")
        with self.assertRaises(AdmissionError):
            service._validate("start", {})

    async def test_operator_fault_preset_exports_actual_run_events(self):
        service = self.subject([], lambda *_: None)
        service.modes.state = "benchmark"
        body = {"schema_version": 1, "cmd_id": "id", "operator_id": "op", "gateway_id": "gw",
                "profile": "usb-serial", "payload_size": 16, "rate": 50, "messages": 16}
        service._validate("benchmark_start", body)
        config, _ = service.modes.configuration(body)
        self.assertEqual(config.condition.value, "normal")
        with self.assertRaisesRegex(ValueError, "at least 7"):
            service._validate("benchmark_start", {**body, "condition": "controlled-fault", "messages": 6})
        with self.assertRaises(ValueError):
            service._validate("benchmark_start", {**body, "condition": "unknown"})

        body["condition"] = "controlled-fault"
        service._validate("benchmark_start", body)
        class FixtureTransport(MockTransport):
            def settings(self):
                return {}

        with TemporaryDirectory() as output:
            service.modes.output = Path(output)
            with patch("gateway.benchmark.execution.physical_adapter",
                       side_effect=lambda profile, options, clock: FixtureTransport(clock)):
                run_id = await service.modes.benchmark(body)
            run = Path(output) / run_id
            with (run / "events.csv").open(newline="", encoding="utf-8") as stream:
                faults = {row["fault"] for row in csv.DictReader(stream) if row["executed"] == "1"}
            manifest = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["config"]["condition"], "controlled-fault")
            self.assertEqual(manifest["fault_plan"]["name"], "standard")
            self.assertEqual(faults, {"omit", "corrupt", "duplicate", "interrupt"})
            self.assertEqual(service.modes.last["metrics"]["faults_executed"], 4)
