import asyncio
import os
import unittest
from unittest.mock import patch

from gateway.benchmark.drivers.mqtt import field, packet, read_packet
from gateway.mqtt_session import Publication, Session
from gateway.operator.mqtt import OperatorMqtt, ROOT


class Service:
    def __init__(self):
        self.records = {}
        self.executions = 0

    async def submit(self, action, body):
        identifier = body["cmd_id"]
        if identifier not in self.records:
            self.executions += 1
            self.records[identifier] = {"cmd_id": identifier, "command": action, "accepted": True}
        return 202, self.records[identifier]

    def lookup(self, identifier):
        return {**self.records[identifier], "received_at": 12}


class OperatorMqttTests(unittest.IsolatedAsyncioTestCase):
    async def test_production_publish_honors_cancellation_when_drain_completes(self):
        session = Session("127.0.0.1", 1883, "fixture", credential_prefix="MCT431_TEST")
        entered = asyncio.Event()
        drained = asyncio.get_running_loop().create_future()

        class Writer:
            def is_closing(self):
                return False

            def write(self, data):
                pass

            async def drain(self):
                entered.set()
                await drained

        session.writer = Writer()
        task = asyncio.create_task(session.publish("lab/status", b"ready", qos=0))
        await entered.wait()
        drained.set_result(None)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task

    async def test_production_receive_honors_cancellation_when_publish_arrives(self):
        session = Session("127.0.0.1", 1883, "fixture", credential_prefix="MCT431_TEST")
        entered = asyncio.Event()
        incoming = asyncio.get_running_loop().create_future()

        async def read():
            entered.set()
            return await incoming

        with patch.object(session, "_read", read):
            task = asyncio.create_task(session.receive())
            await entered.wait()
            incoming.set_result((0x30, field(b"lab/status") + b"ready"))
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task

    async def test_authenticated_connect_and_broker_refusal_fixture(self):
        async def broker(reader, writer):
            try:
                header, body = await read_packet(reader, 1)
                allowed = (header == 0x10 and body[7] == 0xc2 and
                           body.endswith(field(b"lab-operator") + field(b"example-only")))
                writer.write(packet(0x20, b"\0\0" if allowed else b"\0\x05"))
                await writer.drain()
                if allowed:
                    header, body = await read_packet(reader, 1)
                    if header == 0x82:
                        writer.write(packet(0x90, body[:2] + b"\1"))
                        await writer.drain()
                        await reader.read()
            finally:
                writer.close()
                await writer.wait_closed()

        async with await asyncio.start_server(broker, "127.0.0.1", 0) as server:
            host, port = server.sockets[0].getsockname()[:2]
            session = Session(host, port, "fixture", credential_prefix="MCT431_TEST")
            try:
                with patch.dict(os.environ, MCT431_TEST_USERNAME="lab-operator", MCT431_TEST_PASSWORD="incorrect"):
                    with self.assertRaisesRegex(OSError, "refused"):
                        await session.connect([("lab/status", 1)])
                with patch.dict(os.environ, MCT431_TEST_USERNAME="lab-operator", MCT431_TEST_PASSWORD="example-only"):
                    await session.connect([("lab/status", 1)])
                    self.assertFalse(session.is_closing())
            finally:
                await session.close()

    async def test_retained_wrong_role_and_malformed_commands_do_not_execute(self):
        service = Service()
        bridge = OperatorMqtt(service, "localhost", 1883)
        published = []

        async def publish(topic, data, qos=1):
            published.append((topic, data))
        bridge._publish = publish
        topic = f"{ROOT}/command/start"
        valid = b'{"cmd_id":"same-id","operator_id":"OP-MQTT"}'
        for message in (Publication(topic, valid, True, 1), Publication(topic, valid, False, 0),
                        Publication(topic, b'{"operator_id":"other"}', False, 1),
                        Publication(topic, b'{"operator_id":"OP-MQTT","operator_id":"OP-MQTT"}', False, 1)):
            await bridge.dispatch(message)
        self.assertEqual(service.executions, 0)
        self.assertTrue(all(not ack["accepted"] for _, ack in published))
        for _ in range(2):
            await bridge.dispatch(Publication(topic, valid, False, 1))
        self.assertEqual(service.executions, 1)
        self.assertEqual(published[-2][0], "receipt")
        self.assertEqual(published[-2][1]["phase"], "received")
        self.assertEqual(published[-2:], published[-4:-2])
