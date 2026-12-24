"""AES-256-GCM payloads shared with ESP32 B: nonce(12) | ciphertext | tag(16)."""
import os
from pathlib import Path
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from .wire import ProtocolError


class Cipher:
    def __init__(self, key: bytes):
        if len(key) != 32:
            raise ValueError("payload key must be 32 bytes")
        self._aes = AESGCM(key)

    @classmethod
    def from_file(cls, path):
        return cls(bytes.fromhex(Path(path).read_text(encoding="ascii").strip()))

    # The topic name is authenticated too, so a captured message is useless on another topic.
    def seal(self, leaf, plain):
        nonce = os.urandom(12)
        return nonce + self._aes.encrypt(nonce, plain, leaf.encode())

    def open(self, leaf, sealed):
        try:
            return self._aes.decrypt(sealed[:12], sealed[12:], leaf.encode())
        except (InvalidTag, ValueError):
            raise ProtocolError("payload is not encrypted with this system's key") from None
