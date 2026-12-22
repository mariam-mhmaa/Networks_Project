"""Small shared IPv4 socket setup helpers."""

import asyncio
import math
import socket


def validate_endpoint(host: str, port: int, timeout: float, buffer_bytes: int) -> None:
    if not host.strip() or type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("provide an IPv4 host and port in 1..65535")
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("network timeouts must be finite and positive")
    if type(buffer_bytes) is not int or not 1024 <= buffer_bytes <= 1048576:
        raise ValueError("socket buffer must be in 1024..1048576 bytes")


async def resolve_ipv4(host: str, port: int, kind: socket.SocketKind) -> tuple[str, int]:
    entries = await asyncio.get_running_loop().getaddrinfo(host, port, family=socket.AF_INET, type=kind)
    return entries[0][4]


def configure_buffers(sock: socket.socket, size: int) -> dict[str, int]:
    actual = {}
    for option, name in ((socket.SO_SNDBUF, "send_buffer_bytes"), (socket.SO_RCVBUF, "receive_buffer_bytes")):
        sock.setsockopt(socket.SOL_SOCKET, option, size)
        actual[name] = sock.getsockopt(socket.SOL_SOCKET, option)
    return actual
