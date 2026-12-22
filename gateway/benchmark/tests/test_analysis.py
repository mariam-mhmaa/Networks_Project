from pathlib import Path
import tempfile
import unittest

from gateway.benchmark.analysis import aggregate, analyze, read_csv
from gateway.benchmark.config import Profile, RunConfig
from gateway.benchmark.export import export_run
from gateway.benchmark.runner import RunResult
from gateway.benchmark.tracking import Event, Request


class AnalysisTests(unittest.TestCase):
    def test_reconstructs_known_metrics_from_raw_rows(self):
        config = RunConfig(13, 16, 10, 1, Profile.TCP, message_count=3, software=True)
        run = RunResult(config, 10, 11, 3, (
            Request(13, 0, 10, 10, 10.01, True),
            Request(13, 1, 10.1, 10.1, 10.14, True),
            Request(13, 2, 10.2, 10.2),
        ), (Event(10.01, "valid", 13, 0, "aa"), Event(10.14, "valid", 13, 1, "bb"),
             Event(10.15, "duplicate", 13, 1, "bb")))
        with tempfile.TemporaryDirectory() as temp:
            data, output = Path(temp) / "run", Path(temp) / "analysis"
            export_run(run, data, adapter="mock")
            (data / "summary.csv").unlink()  # Analysis derives results from the raw record CSVs.
            row, = analyze(data, output)
            for key, expected in {"rtt_mean_ms": 25, "rtt_p95_ms": 40, "rtt_population_sd_ms": 15,
                                  "jitter_ms": 30, "goodput_bytes_s": 32, "achieved_rate_mps": 10,
                                  "delivery_success_pct": 200 / 3, "duplicates": 1, "missing": 1}.items():
                self.assertAlmostEqual(row[key], expected)
            self.assertEqual(read_csv(output / "per_run.csv")[0]["status"], "complete")
            figure = (output / "figures/software-achieved_rate_mps.svg").read_text(encoding="utf-8")
            self.assertIn("messages/s", figure)
            self.assertIn("red marker", figure)

    def test_excludes_failures_from_repetition_means_and_separates_modes(self):
        row = {"profile": "udp", "payload_size": 16, "rate": 10, "condition": "normal",
               "fault_scenario": "", "evidence_mode": "software"}
        summary = aggregate([
            {**row, "cell": 1, "status": "complete", "rtt_mean_ms": 15},
            {**row, "cell": 2, "status": "complete", "rtt_mean_ms": 25},
            {**row, "cell": 3, "status": "failed", "rtt_mean_ms": 1000},
            {**row, "cell": 2, "status": "aborted"},
            {**row, "cell": 4, "status": "pending"},
            {**row, "cell": 1, "status": "complete", "evidence_mode": "physical", "rtt_mean_ms": 100},
        ])
        physical, software = summary
        self.assertEqual(physical["rtt_mean_ms"], 100)
        self.assertEqual(software["rtt_mean_ms"], 20)
        self.assertEqual((software["planned_cells"], software["aborted_attempts"], software["pending_runs"],
                          software["failed_runs"], software["rtt_mean_ms_runs"]), (4, 1, 1, 1, 2))
