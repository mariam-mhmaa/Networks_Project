"""Select a B transport without changing the inspection controller."""

from gateway.mqtt_session import Session
from .client import BClient
from .controller import Policy
from .modbus import Mailbox
from .wire import Link, ProtocolError, decode

PROFILES = ("tcp", "mqtt", "modbus")
ROOT = "mct431/inspection/v1/b"


class MqttInspection:
    def __init__(self, host, port, ca=None, cipher=None):
        self.cipher = cipher
        self.session = Session(host, port, "mct431-gateway-b", credential_prefix="MCT431_INSPECTION_MQTT",
                               ca=ca, timeout=0.8, limit=2048)

    async def connect(self):
        await self.session.connect([(f"{ROOT}/{leaf}", 1) for leaf in ("ack", "result", "status")])

    def is_closing(self):
        return self.session.is_closing()

    async def close(self):
        await self.session.close()

    async def write(self, body):
        await self.session.publish(f"{ROOT}/request", self.cipher.seal("request", body) if self.cipher else body)

    async def read(self):
        while True:
            item = await self.session.receive()
            if item.retained or item.qos != 1:
                continue
            leaf = item.topic.removeprefix(ROOT + "/")
            if self.cipher:
                try:
                    message = decode(self.cipher.open(leaf, item.payload))
                except ProtocolError:
                    continue  # Not ours: a stranger on a relay cannot disturb the connection.
                if message["type"] == "DEVICE":
                    continue  # DeviceMonitor's report, not an inspection message.
            else:
                message = decode(item.payload)
            expected = {"HEARTBEAT": "status", "STATUS": "status", "COMPLETED": "result",
                        "REJECTED": "result", "RECEIVED": "ack", "ACCEPTED": "ack", "ERROR": "ack"}
            if expected.get(message["type"]) != leaf:
                raise ProtocolError("inspection response on unexpected MQTT topic")
            return message


class ChannelLink(Link):
    def __init__(self, host, port, channel, *, log=None):
        super().__init__(host, port, log=log)
        self.channel = channel

    async def _open(self):
        await self.channel.connect()
        return self.channel, self.channel

    async def _read_message(self, reader):
        return await reader.read()

    async def _write_payload(self, writer, payload):
        await writer.write(payload[4:])

    async def _disconnect(self, writer):
        await writer.close()


def make_inspection_client(profile, host, port=None, *, ca=None, policy=None, log=None, cipher=None):
    defaults = dict(tcp=5001, mqtt=1883, modbus=5502)
    if profile not in defaults or (port is not None and not 1 <= port <= 65535):
        raise ValueError("invalid inspection profile or port")
    port = defaults[profile] if port is None else port
    if cipher and profile != "mqtt":
        raise ValueError("encrypted payloads use the MQTT inspection profile")
    if profile == "tcp":
        return BClient(host, port, policy=policy, log=log)
    channel = MqttInspection(host, port, ca, cipher) if profile == "mqtt" else Mailbox(host, port)
    link = ChannelLink(host, port, channel, log=log)
    if cipher:  # The second hotspot is reached through the internet: allow its longer delays.
        link.heartbeat_age, link.greeting_s = 4.0, 2.5
        policy = policy or Policy(receipt_s=2.5, acceptance_s=2.5, completion_allowance_s=4.0, query_window_s=2.5)
    return BClient(host, port, policy=policy, link=link)
