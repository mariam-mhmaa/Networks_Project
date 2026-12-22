"""Build and validate binary benchmark ATRs using the station wire codec."""

from gateway.production import framing

PAYLOAD_SIZES = (16, 64, 128)


def _check_test_id(test_id: int) -> None:
    if not 1 <= test_id <= 0xFFFF:
        raise ValueError("benchmark test ID must be in 1..65535")


def expected_payload(seq: int, size: int) -> bytes:
    """Generate the reference bytes for one benchmark sequence."""
    if size not in PAYLOAD_SIZES:
        raise ValueError("benchmark payload size must be 16, 64 or 128 bytes")
    if not 0 <= seq <= 0xFFFFFFFF:
        raise ValueError("sequence must be in 0..4294967295")
    return bytes((seq + offset) % 256 for offset in range(size))


def encode_atr(test_id: int, seq: int, size: int) -> bytes:
    """Encode a benchmark header, deterministic payload and CRC."""
    _check_test_id(test_id)
    return framing.encode_atr(test_id, seq, expected_payload(seq, size))


def decode_atr(record: bytes) -> tuple[int, int, bytes]:
    """Validate the wire record and its benchmark fields or raise ValueError."""
    test_id, seq, payload = framing.decode_atr(record)
    _check_test_id(test_id)
    if payload != expected_payload(seq, len(payload)):
        raise ValueError("benchmark payload does not match sequence")
    return test_id, seq, payload


def echo_atr(record: bytes) -> bytes | None:
    """Return the original valid record or signal that no reply should be sent."""
    try:
        decode_atr(record)
    except ValueError:
        return None
    return record
