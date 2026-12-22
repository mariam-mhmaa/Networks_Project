import unittest

from gateway.benchmark.atr import encode_atr
from gateway.benchmark.config import Profile, RunConfig
from gateway.benchmark.tracking import ResponseTracker
from gateway.production.framing import encode_atr as encode_wire


class TrackingTests(unittest.TestCase):
    def setUp(self):
        config = RunConfig(1, 16, 10, 1, Profile.UDP, message_count=5, software=True)
        self.tracker = ResponseTracker(config, 1.0)
        self.requests = list(self.tracker.requests.values())
        for request in self.requests[:4]:
            request.sent_at = request.scheduled_at

    def test_boundary_order_duplicates_and_missing(self):
        for seq, at in ((1, 1.35), (0, 1.36), (1, 1.37), (2, 1.4)):
            self.tracker.response(encode_atr(1, seq, 16), at)
        self.assertEqual([req.outcome for req in self.requests],
                         ["late", "on_time", "on_time", "missing", "unsent"])
        self.assertEqual([e.kind for e in self.tracker.events], ["valid", "valid", "duplicate", "valid"])
        self.assertTrue(self.tracker.events[1].out_of_order)
        self.assertTrue(self.tracker.events[2].late)
        self.assertAlmostEqual(self.requests[0].rtt_s, 0.36)
        self.assertAlmostEqual(self.requests[1].rtt_s, 0.25)

    def test_corrupt_identity_is_never_attributed(self):
        valid = encode_atr(1, 0, 16)
        bad = valid[:-1] + bytes([valid[-1] ^ 1])
        valid_crc_wrong_bytes = encode_wire(1, 0, bytes(16))
        for record in (bad, valid_crc_wrong_bytes, encode_atr(1, 0, 64)):
            self.tracker.response(record, 1.1)
        self.assertEqual([e.kind for e in self.tracker.events], ["corrupted"] * 3)
        self.assertTrue(all(e.seq is None and e.test_id is None for e in self.tracker.events))
        self.assertIsNone(self.requests[0].received_at)

    def test_unexpected_records_and_transport_error(self):
        for test_id, seq in ((2, 0), (1, 40), (1, 4)):
            self.tracker.response(encode_atr(test_id, seq, 16), 1.5)
        self.tracker.io_error(1.5, "send", OSError("closed"), self.requests[4])
        self.assertEqual([e.kind for e in self.tracker.events],
                         ["wrong_test_id", "unexpected_sequence", "unexpected_sequence", "transport_error"])
        self.assertEqual(self.requests[4].transport_error, "send: closed")

    def test_outstanding_releases_at_deadline(self):
        tracker = self.tracker
        self.assertEqual(tracker.outstanding(1.24), 4)
        self.assertEqual(tracker.outstanding(1.25), 3)
        tracker.response(encode_atr(1, 1, 16), 1.26)
        self.assertEqual(tracker.outstanding(1.26), 2)
