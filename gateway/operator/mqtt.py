"""Authenticated MQTT entry point sharing HTTP command admission and lease state."""

import asyncio
import json
import logging

from gateway.inspection.wire import ID
from gateway.mqtt_session import Session
from .service import AdmissionError

ROOT = "mct431/operator/v1"
LOG = logging.getLogger(__name__)
TERMINAL = {"completed", "unresolved", "rejected"}


def unique_fields(items):
    value = dict(items)
    if len(value) != len(items):
        raise ValueError("duplicate JSON field")
    return value


def invalid_number(value):
    raise ValueError("non-JSON number")


class OperatorMqtt:
    def __init__(self, service, host, port, *, ca=None, operator_id="OP-MQTT"):
        if not ID.fullmatch(operator_id):
            raise ValueError("invalid MQTT operator ID")
        self.service = service
        self.operator_id = operator_id
        self.session = Session(host, port, "mct431-gateway-operator",
                               credential_prefix="MCT431_OPERATOR_GATEWAY", ca=ca)
        self.pending = {}
        self.task = None

    async def _publish(self, topic, data, qos=1):
        await self.session.publish(f"{ROOT}/{topic}",
                                   json.dumps(data, separators=(",", ":"), allow_nan=False).encode(), qos)

    async def _reject(self, identifier, action, reason, status):
        LOG.warning("Rejected operator MQTT publication action=%s status=%d", action, status)
        capture = getattr(self.service, "evidence", None)
        if capture:
            capture.emit("operator-mqtt", "rejected", {"action": action, "status": status, "reason": reason})
        await self._publish("ack", {"cmd_id": identifier, "command": action, "accepted": False,
                                    "phase": "rejected", "status": status, "message": reason})

    async def dispatch(self, message):
        identifier = None
        action = message.topic.removeprefix(f"{ROOT}/command/")
        try:
            if message.retained or message.qos != 1 or len(message.payload) > 4096:
                raise AdmissionError("Expected a live bounded QoS 1 message", 400)
            body = json.loads(message.payload.decode(), object_pairs_hook=unique_fields, parse_constant=invalid_number)
            if not isinstance(body, dict) or body.get("operator_id") != self.operator_id:
                raise AdmissionError("Wrong MQTT operator identity", 403)
            if message.topic == f"{ROOT}/alive":
                if set(body) != {"operator_id", "gateway_id", "status_seq"}:
                    raise AdmissionError("Wrong liveness schema", 400)
                if not self.service.alive(body["operator_id"], body["gateway_id"], body["status_seq"]):
                    raise AdmissionError("Another operator holds the lease", 409)
                return
            if message.topic != f"{ROOT}/command/{action}" or "/" in action:
                raise AdmissionError("Unexpected MQTT command topic", 400)
            if isinstance(body.get("cmd_id"), str) and ID.fullmatch(body["cmd_id"]):
                identifier = body["cmd_id"]
            if len(self.pending) >= 32 and identifier not in self.pending:
                raise AdmissionError("MQTT completion capacity reached", 503)
            status, ack = await self.service.submit(action, body)
        except (AdmissionError, ValueError, UnicodeError, RecursionError) as exc:
            await self._reject(identifier, action[:100], str(exc), getattr(exc, "status", 400))
            return
        if ack.get("accepted"):
            self.pending[identifier] = None
        else:
            LOG.warning("Operator MQTT command rejected by shared admission, status=%d", status)
        registered = self.service.lookup(identifier)
        if registered:
            await self._publish("receipt", {"gateway_id": registered.get("gateway_id"), "cmd_id": identifier,
                                            "command": action, "phase": "received",
                                            "received_at": registered["received_at"]})
        await self._publish("ack", {**ack, "status": status})

    async def _status(self):
        while True:
            view = self.service.snapshot()
            keys = ("schema_version", "gateway_id", "status_seq", "state", "mode", "benchmark",
                    "inspection_protocol", "counts", "batch", "operator", "control_pending", "stations", "ready")
            await self._publish("status", {key: view[key] for key in keys if key in view}, 0)
            for identifier in tuple(self.pending):
                result = self.service.lookup(identifier)
                if result and result["phase"] in TERMINAL:
                    await self._publish("result", result)
                    self.pending.pop(identifier, None)
            await asyncio.sleep(0.25)

    async def _run(self):
        while True:
            status = reader = None
            try:
                await self.session.connect([(f"{ROOT}/command/+", 1), (f"{ROOT}/alive", 1)])
                self.service.mqtt_connected = True
                async def commands():
                    while True:
                        await self.dispatch(await self.session.receive())
                status, reader = asyncio.create_task(self._status()), asyncio.create_task(commands())
                done, _ = await asyncio.wait((status, reader), return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    task.result()
            except (OSError, ValueError) as exc:
                LOG.warning("Operator MQTT disconnected: %s", exc)
            finally:
                self.service.mqtt_connected = False
                for task in (status, reader):
                    if task:
                        task.cancel()
                await asyncio.gather(*(task for task in (status, reader) if task), return_exceptions=True)
                await self.session.close()
            await asyncio.sleep(1)

    def start(self):
        self.task = asyncio.create_task(self._run())

    async def close(self):
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
