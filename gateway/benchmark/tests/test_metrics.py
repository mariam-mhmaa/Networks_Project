from math import sqrt
import unittest

from gateway.benchmark.config import Profile, RunConfig
from gateway.benchmark.metrics import recovery_intervals, summarize
from gateway.benchmark.runner import RunResult
from gateway.benchmark.tracking import Event, Request


def result(requests, events=()):
    config = RunConfig(1, 16, 10, 1, Profile.UDP, message_count=5, software=True)
    return RunResult(config, 0.0, 2.0, 5, tuple(requests), tuple(events))


class MetricsTests(unittest.TestCase):
    def test_metrics_match_independent_expected_values(self):
        run = result([
            Request(1, 0, 0.0, 0.0, 0.100, True),
            Request(1, 1, 0.1, 0.1, 0.400),
            Request(1, 2, 0.2, 0.2, 0.250, True),
            Request(1, 3, 0.3, 0.31),
            Request(1, 4, 0.4, unsent_reason="missed_slot"),
        ], [Event(0.40, "valid", late=True), Event(0.41, "duplicate", late=True),
            Event(0.42, "corrupted"), Event(0.43, "valid", out_of_order=True),
            Event(0.44, "wrong_test_id"), Event(0.45, "unexpected_sequence"),
            Event(0.46, "transport_error")])
        summary = summarize(run)
        expected = {
            "rtt_samples": 3, "rtt_mean_ms": 150, "rtt_median_ms": 100, "rtt_p95_ms": 300,
            "rtt_population_sd_ms": sqrt((50**2 + 150**2 + 100**2) / 3),
            "jitter_ms": (200 + 250) / 2, "achieved_rate_mps": 3 / 0.31,
            "mean_schedule_delay_ms": 2.5, "max_schedule_delay_ms": 10,
            "goodput_bytes_s": 24, "delivery_success_pct": 40, "deadline_failures": 3,
            "unique_payload_bytes": 48, "missing": 1, "unsent": 1,
            "late_requests": 1, "late_responses": 2, "duplicates": 1, "out_of_order": 1,
            "corrupted": 1, "wrong_test_id": 1, "unexpected_sequence": 1, "transport_errors": 1,
        }
        for name, value in expected.items():
            with self.subTest(metric=name):
                self.assertAlmostEqual(summary[name], value)

    def test_empty_and_single_sample(self):
        empty = summarize(result([Request(1, 0, 0, 0)]))
        self.assertEqual(empty["rtt_samples"], 0)
        self.assertEqual(empty["goodput_bytes_s"], 0)
        for metric in ("rtt_mean_ms", "rtt_median_ms", "rtt_p95_ms",
                       "rtt_population_sd_ms", "jitter_ms", "achieved_rate_mps"):
            self.assertIsNone(empty[metric])
        single = summarize(result([Request(1, 0, 0, 0, 0.1, True)]))
        self.assertEqual(single["rtt_samples"], 1)
        self.assertEqual(single["rtt_p95_ms"], 100)
        self.assertEqual(single["rtt_population_sd_ms"], 0)
        self.assertIsNone(single["jitter_ms"])

    def test_recovery_requires_interruption_reconnection_and_valid_response(self):
        self.assertEqual(recovery_intervals((Event(1, "reconnected"), Event(2, "valid"))), ())
        events = (
            Event(1, "interrupted"), Event(1.1, "interrupted"), Event(1.2, "valid"),
            Event(2, "reconnected"), Event(2.1, "corrupted"), Event(2.2, "duplicate"),
            Event(3, "valid"), Event(4, "interrupted"), Event(5, "reconnected"),
            Event(6, "interrupted"),
        )
        intervals = recovery_intervals(events)
        self.assertEqual([interval.duration_s for interval in intervals], [2, None, None])
        self.assertEqual([interval.reconnected_at for interval in intervals], [2, 5, None])
        summary = summarize(result([], events))
        self.assertEqual(summary["interruptions"], 3)
        self.assertEqual(summary["recoveries"], 1)
        self.assertEqual(summary["mean_recovery_s"], 2)
