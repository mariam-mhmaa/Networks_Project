import asyncio
import unittest

from gateway.inspection.carriers import ChannelLink, MqttInspection, ROOT
from gateway.inspection.wire import Restarted, encode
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
