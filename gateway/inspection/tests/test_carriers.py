import asyncio
from collections import deque
from contextlib import suppress
import struct
import unittest

from gateway.inspection.carriers import ChannelLink, MqttInspection, ROOT
from gateway.inspection.client import BClient, Settings
from gateway.inspection.modbus import Mailbox
from gateway.inspection.wire import Restarted, encode
from gateway.inspection.wire import decode, receive
from gateway.mqtt_session import Publication


def heartbeat(counter, boot="a" * 32):
    return dict(v=1, type="HEARTBEAT", station="B", boot_id=boot, heartbeat_no=counter,
                run_no=0, query_high_water=0, config_version=0, run_open=False, state="IDLE", batch_id="")


class Fixture:
    def __init__(self):
        self.items = asyncio.Queue()
        self.writes = []
        self.closed = True

    async def connect(self):
        self.closed = False

    async def close(self):
        self.closed = True

    def is_closing(self):
        return self.closed

    async def read(self):
        return await self.items.get()

    async def write(self, body):
        self.writes.append(body)


class CarrierTests(unittest.IsolatedAsyncioTestCase):
    async def test_application_envelope_and_boot_fence(self):
        channel = Fixture()
        link = ChannelLink("fixture", 1883, channel)
        self.addAsyncCleanup(link.close)
        channel.items.put_nowait(heartbeat(3))
        await link.connect()
        request = {**heartbeat(3), "type": "INSPECT", "job_id": "same-job"}
        payload = encode(request)
        await link.send(request, payload)
        self.assertEqual(channel.writes, [payload[4:]])
        routed = asyncio.Queue()
        link.route("same-job", routed)
        channel.items.put_nowait({**request, "type": "ACCEPTED"})
        self.assertEqual((await asyncio.wait_for(routed.get(), 1))["type"], "ACCEPTED")
        channel.items.put_nowait(heartbeat(2))
        channel.items.put_nowait(heartbeat(1, "b" * 32))
        self.assertIsInstance((await asyncio.wait_for(routed.get(), 1))["error"], Restarted)
        self.assertEqual(link.heartbeat["heartbeat_no"], 3)

    async def test_mqtt_rejects_retained_and_low_qos_frames(self):
        channel = MqttInspection("localhost", 1883)
        frames = asyncio.Queue()
        channel.session.receive = frames.get
        for retained, qos, seq in ((True, 1, 1), (False, 0, 2), (False, 1, 3)):
            frames.put_nowait(Publication(f"{ROOT}/status", encode(heartbeat(seq))[4:], retained, qos))
        self.assertEqual((await asyncio.wait_for(channel.read(), 1))["heartbeat_no"], 3)

    async def test_configure_inspect_replay_close_across_carriers(self):
        for profile in ("tcp", "mqtt", "modbus"):
            with self.subTest(profile=profile):
                await self.lifecycle(profile)

    async def lifecycle(self, profile):
        loop = asyncio.get_running_loop()
        settings = Settings(1, 2, 0)
        applied = settings
        version = 0
        executed = set()
        terminal = {}

        def application(request):
            nonlocal applied, version
            action = request["type"]
            envelope = {name: request[name] for name in ("v", "boot_id", "run_no", "batch_id")}
            envelope["action"] = action
            key = "job_id" if action == "INSPECT" else "cmd_id"
            envelope[key] = request[key]
            if request[key] in terminal:
                return [terminal[request[key]]]
            if action == "CONFIGURE":
                try:
                    proposed = Settings(request["inspection_time_ms"], request["N"], request["K"])
                except ValueError:
                    rejected = {**envelope, "type": "REJECTED", "error": "INVALID_SETTINGS"}
                    terminal[request[key]] = rejected
                    return [{**envelope, "type": "RECEIVED"}, rejected]
                applied = proposed
                version += 1
            result = dict(envelope, config_version=version, state="COMPLETED", elapsed_ms=0,
                          settings=applied.fields())
            if action == "INSPECT":
                envelope["part_id"] = request["part_id"]
                verdict = "FAIL" if (request["part_id"] + applied.K) % applied.N == 0 else "PASS"
                result.update(part_id=request["part_id"], verdict=verdict,
                              elapsed_ms=applied.inspection_time_ms)
                if request[key] in executed:
                    return [{**envelope, "type": "COMPLETED", "result": result}]
                executed.add(request[key])
            elif action == "CLOSE":
                result["closed"] = True
            completed = {**envelope, "type": "COMPLETED", "result": result}
            terminal[request[key]] = completed
            return [{**envelope, "type": "RECEIVED"}, {**envelope, "type": "ACCEPTED"}, completed]

        async def tcp_peer(reader, writer):
            try:
                writer.write(encode(heartbeat(1)))
                await writer.drain()
                while True:
                    for response in application(await receive(reader)):
                        writer.write(encode(response))
                    await writer.drain()
            except (asyncio.IncompleteReadError, OSError):
                pass
            finally:
                writer.close()
                with suppress(OSError):
                    await writer.wait_closed()

        class MqttFixture:
            def __init__(self):
                self.events = asyncio.Queue()
                self.closed = True

            async def connect(self, subscriptions):
                self.closed = False
                self.events.put_nowait(Publication(f"{ROOT}/status", encode(heartbeat(1))[4:], False, 1))

            async def close(self):
                self.closed = True

            def is_closing(self):
                return self.closed

            async def receive(self):
                return await self.events.get()

            async def publish(self, topic, body):
                for response in application(decode(body)):
                    leaf = "result" if response["type"] in {"COMPLETED", "REJECTED"} else "ack"
                    self.events.put_nowait(Publication(f"{ROOT}/{leaf}", encode(response)[4:], False, 1))

        async def modbus_peer(reader, writer):
            events = deque([encode(heartbeat(1))[4:]])
            request = bytearray()
            length = 0
            token = 1
            beat = 1
            last_beat = loop.time()
            try:
                while True:
                    tid, _, size, unit = struct.unpack(">HHHB", await reader.readexactly(7))
                    pdu = await reader.readexactly(size - 1)
                    address, words = struct.unpack(">HH", pdu[1:5])
                    if pdu[0] == 16:
                        if address == 0:
                            length = int.from_bytes(pdu[10:12], "big")
                            request.clear()
                        elif address == 600:
                            events.extend(encode(item)[4:] for item in application(decode(request[:length])))
                        elif address == 1200:
                            events.popleft()
                            token += 1
                        else:
                            request.extend(pdu[6:])
                        reply = pdu[:5]
                    else:
                        size = 2 * words
                        if address == 640:
                            if not events and loop.time() - last_beat >= 0.25:
                                beat += 1
                                events.append(encode(heartbeat(beat))[4:])
                                last_beat = loop.time()
                            body = struct.pack(">IH", token if events else 0, len(events[0]) if events else 0)
                        else:
                            offset = 2 * (address - 656)
                            body = events[0][offset:offset + size].ljust(size, b"\0")
                        reply = bytes([3, size]) + body
                    writer.write(struct.pack(">HHHB", tid, 0, len(reply) + 1, unit) + reply)
                    await writer.drain()
            except (asyncio.IncompleteReadError, OSError):
                pass
            finally:
                writer.close()
                with suppress(OSError):
                    await writer.wait_closed()

        server = await asyncio.start_server(modbus_peer if profile == "modbus" else tcp_peer, "127.0.0.1", 0)
        async with server:
            host, port = server.sockets[0].getsockname()[:2]
            link = None
            if profile == "mqtt":
                mqtt = MqttInspection(host, port)
                mqtt.session = MqttFixture()
                link = ChannelLink(host, port, mqtt)
            elif profile == "modbus":
                link = ChannelLink(host, port, Mailbox(host, port))
            client = BClient(host, port, link=link)
            try:
                await client.connect()
                client.select_run("batch", 1)
                self.assertEqual((await client.configure(settings)).state, "COMPLETED")
                first = await client.inspect(2, identifier="same-job")
                again = await client.inspect(2, identifier="same-job")
                self.assertEqual(first.state, "COMPLETED", first.reason)
                self.assertEqual(again.state, "COMPLETED", again.reason)
                self.assertEqual((first.result["verdict"], again.result), ("FAIL", first.result))
                self.assertEqual(executed, {"same-job"})
                bad = client.request("CONFIGURE", identifier="bad-config",
                                     inspection_time_ms=1, N=0, K=0)
                self.assertEqual((await client.controller.run(bad)).state, "REJECTED")
                self.assertEqual((await client.controller.run(bad)).state, "REJECTED")
                updated = await client.configure(Settings(2, 3, -1))
                self.assertEqual(updated.state, "COMPLETED")
                self.assertEqual(updated.result["settings"], Settings(2, 3, -1).fields())
                changed = await client.inspect(3, identifier="later-job")
                self.assertEqual(changed.state, "COMPLETED")
                self.assertEqual(changed.result["verdict"], "PASS")
                self.assertEqual(changed.result["settings"], Settings(2, 3, -1).fields())
                self.assertEqual(executed, {"same-job", "later-job"})
                self.assertEqual((await client.close_run()).state, "COMPLETED")
            finally:
                await client.close()
