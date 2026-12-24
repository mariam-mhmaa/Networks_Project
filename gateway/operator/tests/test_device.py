"""Bonus features: encrypted payloads, B's sleep reports and wireless updates."""
import asyncio
import json
import struct
import unittest

from gateway.inspection.carriers import MqttInspection, ROOT
from gateway.inspection.secure import Cipher
from gateway.inspection.wire import ProtocolError
from gateway.mqtt_session import Publication
from gateway.operator.device import CHUNK, DeviceMonitor

KEY = Cipher(bytes(range(32)))
OLD, NEW = "a" * 32, "b" * 32


class FakeB:
    """Follows bonus.c's rules; loses one piece to exercise the resend path."""
    def __init__(self, lose=None, refuse=None):
        self.out = asyncio.Queue()
        self.boot, self.clock, self.seq, self.after = OLD, 0, 0, "power_on"
        self.data, self.size, self.update, self.lose, self.refuse = b"", 0, "none", lose, refuse
        self.commands, self.sent = [], []

    async def connect(self, subscriptions): self.report()
    async def close(self): pass
    async def receive(self): return await self.out.get()

    def report(self, **changes):
        self.clock += 1
        body = dict(v=1, type="DEVICE", boot_id=self.boot, uptime_ms=self.clock, state="awake", reason="power_on",
                    sleep_ms=0, idle_in_ms=9, started_after=self.after, sleeps=0, sensor="ok", network="A", rssi=-40,
                    firmware="2.1.0" if self.boot == NEW else "2.0.0", slot="ota_0", confirmed=True,
                    update=self.update, update_offset=len(self.data)) | changes
        sealed = KEY.seal("status", json.dumps(body).encode())
        self.out.put_nowait(Publication(ROOT + "/status", sealed, False, 1))
        return sealed

    async def publish(self, topic, sealed):
        plain = KEY.open("request", sealed)
        self.sent.append(sealed)
        if plain[:1] not in (b"C", b"O"): return
        seq, = struct.unpack(">I", plain[33:37])
        if plain[1:33].decode() != self.boot or seq <= self.seq: return
        self.seq = seq
        kind, action, body = plain[:1], plain[37:38], plain[38:]
        if kind == b"C":
            self.commands.append(action)
        elif action == b"B":
            self.size, self.data = struct.unpack(">I", body)[0], b""
            self.update = self.refuse or "receiving"
        elif action == b"D":
            at, = struct.unpack(">I", body[:4])
            if at == self.lose: self.lose = None; return
            if at == len(self.data): self.data += body[4:]
        elif action == b"E" and len(self.data) == self.size:
            self.boot, self.after, self.clock, self.seq, self.update = NEW, "update", 0, 0, "none"
        self.report()


class DeviceTests(unittest.IsolatedAsyncioTestCase):
    async def monitor(self, **options):
        b = FakeB(**options)
        monitor = DeviceMonitor("x", 1, KEY, session=b)
        monitor.start()
        self.addAsyncCleanup(monitor.close)
        async with asyncio.timeout(2):
            while not monitor.info: await asyncio.sleep(.01)
        return b, monitor

    async def test_cipher_hides_and_authenticates(self):
        sealed = KEY.seal("request", b'{"type":"INSPECT"}')
        self.assertNotIn(b"INSPECT", sealed)
        self.assertNotEqual(sealed, KEY.seal("request", b'{"type":"INSPECT"}'))
        self.assertEqual(KEY.open("request", sealed), b'{"type":"INSPECT"}')
        for leaf, data, key in (("status", sealed, KEY), ("request", sealed[:-1] + b"x", KEY),
                                ("request", sealed, Cipher(bytes(32))), ("request", b"plain text", KEY)):
            with self.assertRaises(ProtocolError): key.open(leaf, data)

    async def test_carrier_skips_strangers_and_device_reports(self):
        carrier = MqttInspection("x", 1, cipher=KEY)
        carrier.session = b = FakeB()
        b.out.put_nowait(Publication(ROOT + "/status", b'{"v":1,"type":"HEARTBEAT"}', False, 1))
        b.report()
        wanted = {"v": 1, "type": "HEARTBEAT", "boot_id": OLD}
        b.out.put_nowait(Publication(ROOT + "/status", KEY.seal("status", json.dumps(wanted).encode()), False, 1))
        self.assertEqual(await asyncio.wait_for(carrier.read(), 1), wanted)
        await carrier.write(b'{"job":1}')
        self.assertNotIn(b"job", b.sent[-1])

    async def test_command_waits_for_wake_and_replay_is_ignored(self):
        b, monitor = await self.monitor()
        old = b.report()
        b.report(state="sleeping", reason="inactivity", sleep_ms=20000)
        await asyncio.sleep(.05)
        self.assertFalse(monitor.awake())
        monitor.command("stay_awake")
        b.out.put_nowait(Publication(ROOT + "/status", old, False, 1))
        await asyncio.sleep(.4)
        self.assertEqual(b.commands, [])
        self.assertFalse(monitor.planned_restart)
        b.boot, b.after, b.clock = NEW, "inactivity", 0
        b.report()
        await asyncio.sleep(.4)
        self.assertEqual(b.commands, [b"A"])
        self.assertTrue(monitor.planned_restart)
        b.out.put_nowait(Publication(ROOT + "/status", old, False, 1))
        await asyncio.sleep(.05)
        self.assertEqual(monitor.info["boot_id"], NEW)

    async def test_update_resends_a_lost_piece_and_confirms_new_boot(self):
        b, monitor = await self.monitor(lose=3 * CHUNK)
        image = b"\xe9" + bytes(20 * CHUNK + 77)
        monitor.install(image)
        with self.assertRaises(ValueError): monitor.install(image)
        with self.assertRaises(ValueError): monitor.command("sleep")
        await asyncio.wait_for(monitor.updating, 15)
        self.assertEqual(b.data, image)
        self.assertEqual((monitor.update["state"], monitor.update["to"]), ("installed", "2.1.0"))

    async def test_refused_update_is_reported(self):
        b, monitor = await self.monitor(refuse="batch_open")
        with self.assertRaises(ValueError): monitor.install(b"not firmware" * 200)
        monitor.install(b"\xe9" + bytes(2000))
        await asyncio.wait_for(monitor.updating, 15)
        self.assertEqual((monitor.update["state"], monitor.update["error"]), ("failed", "batch open"))


if __name__ == "__main__":
    unittest.main()
