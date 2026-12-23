import unittest
from pathlib import Path

from gateway.inspection.package_evidence import redact, selected, timed_runs


class EvidencePackagingTests(unittest.TestCase):
    def test_counting_keeps_extra_attempt_out_of_matched_set(self):
        attempts = timed_runs() + ["tcp-fault-04"]
        self.assertEqual(len(attempts), 19)
        self.assertEqual(sum(selected(name) for name in attempts), 18)
        self.assertFalse(selected("tcp-fault-03"))
        self.assertTrue(selected("tcp-fault-04"))

    def test_text_configuration_values_are_removed(self):
        text = 'password=example-secret\nSSID: private-network\njob_id=job-1\n'
        result = redact(text, Path("unused"))
        self.assertNotIn("example-secret", result)
        self.assertNotIn("private-network", result)
        self.assertIn("job_id=job-1", result)
