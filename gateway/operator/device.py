"""Bonus: ESP32 B's own status, sleep control and wireless firmware updates.

It uses its own MQTT connection because B still reports here while it is
deliberately unavailable for inspection work (failed sensor, about to sleep).
"""
import asyncio
import json
import struct
from collections import deque
from gateway.inspection.carriers import ROOT
from gateway.inspection.wire import BOOT, ProtocolError
from gateway.mqtt_session import Session

COMMANDS = {"sleep": b"S", "stay_awake": b"A", "sensor_fail": b"F", "sensor_repair": b"R"}
CHUNK = 1024
MAX_IMAGE = 0x1E0000


class DeviceMonitor:
    def __init__(self, host, port, cipher, *, session=None):
        self.session = session or Session(host, port, "mct431-gateway-device",
                                          credential_prefix="MCT431_INSPECTION_MQTT", timeout=2.0, limit=2048)
        self.cipher = cipher
        self.info = None
        self.seen_at = 0.0
        self.online = False
        self.changed = asyncio.Event()
        self.old_boots = set()
        self.sequence = 0
        self.wanted = None          # command kept until B wakes
        self.update = {"state": "none", "progress": 0}
        self.events = deque(maxlen=40)
        self.sample = None          # last encrypted payload, for the dashboard
        self.tasks = []
        self.updating = None

    def note(self, text):
        self.events.appendleft({"at": asyncio.get_running_loop().time(), "text": text})

    def start(self):
        self.tasks = [asyncio.create_task(self._run()), asyncio.create_task(self._deliver())]

    async def close(self):
        tasks = [t for t in (*self.tasks, self.updating) if t]
        for task in tasks: task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await self.session.close()

    async def _run(self):
        while True:
            try:
                await self.session.connect([(ROOT + "/status", 1)])
                while True:
                    item = await self.session.receive()
                    try: self._message(item.payload)
                    except (ProtocolError, ValueError): pass
            except (OSError, TimeoutError):
                await self.session.close()
                await asyncio.sleep(1)

    def _message(self, sealed):
        message = json.loads(self.cipher.open("status", sealed))
        if message.get("type") != "DEVICE" or not BOOT.fullmatch(str(message.get("boot_id", ""))):
            return
        old, boot = self.info, message["boot_id"]
        if boot in self.old_boots or (old and old["boot_id"] == boot and message["uptime_ms"] <= old["uptime_ms"]):
            return  # replayed
        self.sample = sealed[:24].hex(" ")
        now = asyncio.get_running_loop().time()
        if not old or old["boot_id"] != boot:
            if old: self.old_boots.add(old["boot_id"])
            self.sequence = 0
            self.note(f"B started after {message['started_after'].replace('_', ' ')} · firmware {message['firmware']} · hotspot {message['network']}")
        elif not self.online:
            self.note(f"B is back · hotspot {message['network']}")
        if message["state"] != (old or {}).get("state"):
            if message["state"] == "sleeping":
                self.note(f"B sleeps {message['sleep_ms'] // 1000} s: {message['reason'].replace('_', ' ')}")
            elif message["state"] == "sensor_failed":
                self.note("Sensor failure reported; B takes no new work")
            elif old and old["state"] == "sensor_failed":
                self.note("Sensor repaired; B takes work again")
        self.info, self.seen_at, self.online = message, now, True
        self.changed.set()

    async def _send(self, kind, action, body=b""):
        if not self.info: raise OSError("B has not reported yet")
        self.sequence += 1
        plain = kind + self.info["boot_id"].encode() + struct.pack(">I", self.sequence) + action + body
        await self.session.publish(ROOT + "/request", self.cipher.seal("request", plain))

    def awake(self):
        now = asyncio.get_running_loop().time()
        if self.online and now - self.seen_at > 6: self.online = False
        return self.online and self.info["state"] != "sleeping"

    async def _deliver(self):
        """Send the operator's last request as soon as B is awake to receive it."""
        while True:
            await asyncio.sleep(.2)
            if self.wanted and self.awake():
                name, self.wanted = self.wanted, None
                try: await self._send(b"C", COMMANDS[name])
                except (OSError, TimeoutError): self.wanted = self.wanted or name

    def command(self, name):
        if name not in COMMANDS: raise ValueError("Unknown station command")
        if self.updating and not self.updating.done(): raise ValueError("Wait for the firmware update")
        self.wanted = name
        self.note({"sleep": "Operator asked B to sleep now", "stay_awake": "Operator asked B to wake / stay awake",
                   "sensor_fail": "Operator simulated a sensor failure", "sensor_repair": "Operator cleared the simulated failure"}[name])

    def install(self, image):
        if self.updating and not self.updating.done(): raise ValueError("An update is already running")
        if not self.awake(): raise ValueError("B must be awake")
        if not CHUNK <= len(image) <= MAX_IMAGE or image[0] != 0xE9: raise ValueError("This is not an ESP32 application image")
        self.updating = asyncio.create_task(self._install(image))

    async def _reply(self, wait):
        self.changed.clear()
        try:
            async with asyncio.timeout(wait): await self.changed.wait()
        except TimeoutError: pass

    async def _install(self, image):
        before = self.info["firmware"]
        self.update = {"state": "sending", "progress": 0, "from": before}
        self.note(f"Wireless update started: {len(image) // 1024} KB")
        try:
            await self._send(b"O", b"B", struct.pack(">I", len(image)))
            loop = asyncio.get_running_loop()
            started = loop.time()
            deadline = started + 15
            while self.info["update"] != "receiving" or self.info["update_offset"]:
                await self._reply(2)
                if loop.time() > started + 1.5 and self.info["update"] not in {"receiving", "none", "installed"}: raise OSError(self.info["update"].replace("_", " "))
                if loop.time() > deadline: raise OSError("B did not answer")
            # Eight pieces in flight; B's reply always names the next byte it needs.
            sent = confirmed = 0
            moved = loop.time()
            while confirmed < len(image):
                while sent < len(image) and sent - confirmed < 8 * CHUNK:
                    await self._send(b"O", b"D", struct.pack(">I", sent) + image[sent:sent + CHUNK])
                    sent += CHUNK
                await self._reply(3)
                if self.info["update"] != "receiving": raise OSError(self.info["update"].replace("_", " "))
                if self.info["update_offset"] > confirmed: confirmed, moved = self.info["update_offset"], loop.time()
                elif loop.time() - moved > 3: sent = confirmed  # a piece was lost: send again
                if loop.time() - moved > 18: raise OSError("the link was lost; B keeps its current firmware")
                self.update["progress"] = round(100 * confirmed / len(image))
            boot = self.info["boot_id"]
            await self._send(b"O", b"E")
            self.update["state"] = "restarting"
            deadline = loop.time() + 90
            while self.info["boot_id"] == boot:
                if self.info["update"] not in {"receiving", "installed"}: raise OSError(self.info["update"].replace("_", " "))
                if loop.time() > deadline: raise OSError("B has not returned yet")
                await self._reply(2)
            if self.info["started_after"] != "update": raise OSError("B returned with its previous firmware")
            self.update.update(state="installed", progress=100, to=self.info["firmware"])
            self.note(f"Update confirmed: {before} → {self.info['firmware']} ({self.info['slot']})")
        except (OSError, TimeoutError) as exc:
            self.update.update(state="failed", error=str(exc) or "timed out")
            self.note("Update stopped: " + self.update["error"])

    @property
    def planned_restart(self):
        """B itself reported (authenticated) why it has a new boot identity."""
        return bool(self.online and self.info and self.info["started_after"] != "power_on")

    def snapshot(self):
        now = asyncio.get_running_loop().time()
        awake = self.awake()
        info = dict(self.info) if self.info else None
        if info:
            info["age_ms"] = int((now - self.seen_at) * 1000)
            if info["state"] == "sleeping":
                info["wakes_in_ms"] = max(0, info["sleep_ms"] - info["age_ms"])
        return {"awake": awake, "info": info, "waiting_command": self.wanted, "update": dict(self.update),
                "encryption": "AES-256-GCM", "sample": self.sample,
                "events": [{"age_ms": int((now - e["at"]) * 1000), "text": e["text"]} for e in self.events]}
