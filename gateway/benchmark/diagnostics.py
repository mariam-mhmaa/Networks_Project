"""Read optional ESP32 boot identity and cumulative responder counters out of band."""

import asyncio
import secrets
import socket
import struct

from .drivers.net import resolve_ipv4

MAGIC = b"MCT4"
SIZE = 100
TRANSPORT_NAMES = ("serial", "tcp", "udp", "mqtt", "modbus")
COUNTER_NAMES = ("valid", "invalid", "framing", "tx_errors")


def decode_sample(data: bytes, challenge: bytes) -> dict:
    if len(data) != SIZE or not data.startswith(challenge):
        raise ValueError("wrong diagnostic record or challenge")
    boot, mask, *values = struct.unpack(">22I", data[12:])
    if mask >> len(TRANSPORT_NAMES):
        raise ValueError("unknown diagnostic counter layout")
    return {"boot_id": f"{boot:08x}", "counters": {
        name: dict(zip(COUNTER_NAMES, values[4 * index:4 * index + 4]))
        for index, name in enumerate(TRANSPORT_NAMES) if mask & (1 << index)
    }}


async def sample(host: str, port: int) -> dict:
    if not host.strip() or not 1 <= port <= 65535:
        raise ValueError("invalid diagnostic host or port")
    token = MAGIC + secrets.token_bytes(8)
    loop = asyncio.get_running_loop()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.setblocking(False)
            sock.bind(("0.0.0.0", 0))
            async with asyncio.timeout(0.5):
                peer = await resolve_ipv4(host, port, socket.SOCK_DGRAM)
                await loop.sock_sendto(sock, token.ljust(SIZE, b"\0"), peer)
                while True:
                    data, source = await loop.sock_recvfrom(sock, 65536)
                    if source == peer and data.startswith(token):
                        return decode_sample(data, token)
    except TimeoutError:
        return {"error": "diagnostic timeout"}
    except (OSError, ValueError) as exc:
        return {"error": str(exc)}


def compare_samples(before: dict, after: dict) -> dict:
    """Only difference counters from the same observed boot."""
    first, last = before.get("boot_id"), after.get("boot_id")
    evidence = "unverified" if not first or not last else ("reboot_observed" if first != last else "same_boot")
    delta = {}
    if evidence == "same_boot":
        for link, counters in before["counters"].items():
            if link in after["counters"]:
                delta[link] = {key: (after["counters"][link][key] - value) % (1 << 32)
                               for key, value in counters.items()}
    return {"before": before, "after": after, "boot_evidence": evidence, "counter_delta": delta}
