import csv
import json
from pathlib import Path
import tempfile
import unittest

from gateway.inspection.ota_layout_audit import audit
from gateway.inspection.prepare_integration import cases, prepare

ROOT = Path(__file__).resolve().parents[3]


class PreparationTests(unittest.TestCase):
    def test_recording_sheet_uses_all_actual_cases_and_wont_overwrite_attempt(self):
        checklist = ROOT / "docs/inspection-integration-checklist.md"
        self.assertEqual([row["test_id"] for row in cases(checklist)], [f"J{i:02d}" for i in range(1, 13)])
        with tempfile.TemporaryDirectory() as scratch:
            output = Path(scratch) / "attempt"
            prepare(output, checklist)
            with (output / "acceptance-record.csv").open(newline="") as stream:
                records = list(csv.DictReader(stream))
            self.assertEqual(len(records), 12)
            self.assertTrue(all(row["status"] == "NOT RUN" for row in records))
            config = json.loads((output / "00-configuration/integration.template.json").read_text())
            self.assertEqual((config["b"]["carrier"], config["b"]["port"]), ("tcp", 5001))
            self.assertEqual((config["operator_mqtt"]["port"], config["benchmark"]["broker_port"]), (1883, 1884))
            self.assertIsNone(config["a"]["serial_port"])
            self.assertIsNone(config["b"]["ip"])
            self.assertTrue((output / config["gateway"]["state_file"]).parent.is_dir())
            self.assertTrue((output / config["benchmark"]["output_dir"]).is_dir())
            with self.assertRaises(FileExistsError):
                prepare(output, checklist)

    def test_four_megabyte_layout_does_not_fit_two_megabyte_flash(self):
        table = ROOT / "docs/examples/ota-4mb-design.csv"
        result = audit(table)
        self.assertEqual(result["slot_bytes"], 1966080)
        self.assertEqual(result["images"][0]["headroom_bytes"], 1160544)
        with self.assertRaises(ValueError):
            audit(table, 2 * 1024 * 1024)

    def test_overlap_is_rejected(self):
        with tempfile.TemporaryDirectory() as scratch:
            table = Path(scratch) / "overlap.csv"
            table.write_text("nvs,data,nvs,0x9000,0x6000,\notadata,data,ota,0xa000,0x2000,\n")
            with self.assertRaises(ValueError):
                audit(table)

    def test_final_archive_checksum_and_traversal_are_rejected(self):
        from gateway.inspection.finalize_evidence import sha, verify
        import zipfile
        with tempfile.TemporaryDirectory() as scratch:
            archive = Path(scratch) / "unsafe.zip"
            with zipfile.ZipFile(archive, "w") as bundle:
                bundle.writestr("../unsafe.txt", "must never be extracted")
            with self.assertRaisesRegex(ValueError, "checksum"):
                verify(archive, "0" * 64)
            with self.assertRaisesRegex(ValueError, "unsafe archive path"):
                verify(archive, sha(archive.read_bytes()))
