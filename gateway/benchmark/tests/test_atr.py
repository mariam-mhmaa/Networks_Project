"""Host-only checks for the Python benchmark ATR and shared fixtures."""

import binascii
import csv
from pathlib import Path
import unittest

from gateway.benchmark import atr
from gateway.production import framing

ROOT = Path(__file__).resolve().parents[3]
VECTORS = ROOT / "shared/benchmark/vectors.csv"


class AtrTests(unittest.TestCase):
    def test_crc_reference(self):
        self.assertEqual(framing.crc16(b"123456789"), 0x29B1)
        self.assertEqual(binascii.crc_hqx(b"123456789", 0xFFFF), 0x29B1)

    def test_shared_vectors(self):
        with VECTORS.open(newline="", encoding="ascii") as stream:
            for row in csv.DictReader(stream):
                test_id, seq, size = (int(row[key]) for key in ("test_id", "seq", "payload_size"))
                with self.subTest(seq=seq, size=size):
                    record = bytes.fromhex(row["record_hex"])
                    payload = bytes(range(256))[seq % 256:] + bytes(range(256))
                    payload = payload[:size]
                    body = test_id.to_bytes(2, "big") + seq.to_bytes(4, "big") + size.to_bytes(2, "big") + payload
                    crc = binascii.crc_hqx(body, 0xFFFF).to_bytes(2, "big")
                    self.assertEqual(record, body + crc)
                    self.assertEqual(atr.encode_atr(test_id, seq, size), record)
                    self.assertEqual(atr.decode_atr(record), (test_id, seq, payload))
                    self.assertIs(atr.echo_atr(record), record)

    def test_invalid_records_do_not_echo(self):
        valid = atr.encode_atr(1, 499, 128)
        changed = bytearray(valid[:-2])
        changed[8] ^= 1
        changed.extend(binascii.crc_hqx(changed, 0xFFFF).to_bytes(2, "big"))
        wrong_length = valid[:7] + b"\x40" + valid[8:]
        cases = {
            "wrong declared length": wrong_length,
            "unsupported payload size with valid CRC": framing.encode_atr(1, 0, bytes(range(17))),
            "truncated header": valid[:7],
            "truncated record": valid[:-1],
            "oversized record": valid + b"\x00",
            "incorrect CRC": valid[:-1] + bytes([valid[-1] ^ 1]),
            "incorrect payload with valid CRC": bytes(changed),
            "reserved production test ID": framing.encode_atr(0, 499, valid[8:-2]),
        }
        for case, record in cases.items():
            with self.subTest(case=case):
                with self.assertRaises(ValueError):
                    atr.decode_atr(record)
                self.assertIsNone(atr.echo_atr(record))

    def test_encode_rejects_values_outside_benchmark_contract(self):
        for args in [(0, 0, 16), (65536, 0, 16), (1, -1, 16),
                     (1, 2**32, 16), (1, 0, 17)]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                atr.encode_atr(*args)

    def test_slip_round_trip_with_escaped_bytes_and_split_input(self):
        record = atr.encode_atr(1, 192, 128)
        wire = framing.slip_encode(record)
        self.assertIn(b"\xdb\xdc", wire)
        self.assertIn(b"\xdb\xdd", wire)
        split = wire.index(b"\xdb") + 1
        decoder = framing.SlipDecoder()
        self.assertEqual(decoder.feed(wire[:split]), [])
        self.assertEqual(decoder.feed(wire[split:]), [record])
        self.assertEqual(decoder.rejected, 0)
