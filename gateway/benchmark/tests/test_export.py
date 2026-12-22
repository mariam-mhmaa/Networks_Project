import csv
import json
from pathlib import Path
import tempfile
import unittest

from gateway.benchmark.config import Condition, Profile, RunConfig
from gateway.benchmark.export import EVENT_FIELDS, REQUEST_FIELDS, SCHEMA_VERSION, export_run
from gateway.benchmark.mock import MockTransport, fault_replies
from gateway.benchmark.runner import run_benchmark

from test_runner import ManualClock


def read_csv(path):
    with path.open(newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        return tuple(reader.fieldnames), list(reader)


class ExportTests(unittest.IsolatedAsyncioTestCase):
    async def test_consistent_versioned_export_and_no_overwrite(self):
        config = RunConfig(9, 64, 50, 2, Profile.MQTT_QOS_1, Condition.CONTROLLED_FAULT,
                           message_count=6, software=True)
        clock = ManualClock()
        result = await clock.run(run_benchmark(config, MockTransport(clock, fault_replies), clock))
        with tempfile.TemporaryDirectory() as scratch:
            output = Path(scratch) / "run"
            export_run(result, output, adapter="mock-controlled-v1", settings={"timeout_s": 2})
            request_fields, requests = read_csv(output / "requests.csv")
            event_fields, events = read_csv(output / "events.csv")
            _, (summary,) = read_csv(output / "summary.csv")
            manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
            with self.assertRaises(FileExistsError):
                export_run(result, output, adapter="mock-controlled-v1")

        self.assertEqual(request_fields, REQUEST_FIELDS)
        self.assertEqual(event_fields, EVENT_FIELDS)
        self.assertEqual({int(row["schema_version"]) for row in requests + events + [summary]}, {SCHEMA_VERSION})
        self.assertEqual(len(requests), int(summary["scheduled"]))
        self.assertEqual(sum(int(row["deadline_success"]) for row in requests), int(summary["deadline_successes"]))
        self.assertEqual(sum(row["outcome"] == "missing" for row in requests), int(summary["missing"]))
        self.assertEqual(sum(row["kind"] == "duplicate" for row in events), 1)
        self.assertEqual(sum(row["kind"] == "corrupted" for row in events), 1)
        corrupted = next(row for row in events if row["kind"] == "corrupted")
        self.assertEqual((corrupted["response_test_id"], corrupted["seq"]), ("", ""))
        self.assertEqual(int(summary["unique_payload_bytes"]), 4 * 64)
        self.assertEqual(summary["software"], "1")
        self.assertTrue(manifest["software"])
        self.assertEqual(manifest["config"]["profile"], "mqtt-qos-1")
        self.assertEqual(manifest["schema_version"], SCHEMA_VERSION)
        self.assertEqual(manifest["evidence_mode"], "software")
        self.assertEqual(manifest["transport_settings"], {"timeout_s": 2})
        self.assertEqual(manifest["files"], ["requests.csv", "events.csv", "summary.csv"])
        self.assertAlmostEqual(manifest["recovery_intervals"][0]["duration_s"], 0.013)
