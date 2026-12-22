import asyncio
from types import SimpleNamespace
import unittest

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
