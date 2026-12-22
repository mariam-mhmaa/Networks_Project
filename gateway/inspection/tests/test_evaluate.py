import unittest
from gateway.inspection.evaluate import summarize


class SummaryTests(unittest.TestCase):
    def test_reports_incomplete_work_separately(self):
        result = summarize({"requested_jobs": 3, "closure": {"state": "UNRESOLVED"},
                            "jobs": [{"outcome": "COMPLETED", "request_to_outcome_ns": 20_000_000},
                                     {"outcome": "UNRESOLVED", "request_to_outcome_ns": 90_000_000}],
                            "events": [{"event": "send", "application_bytes": 80}]})
        self.assertEqual(result, {"requested_jobs": 3, "completed_jobs": 1, "closure": "UNRESOLVED",
                                  "mean_completed_ms": 20, "median_completed_ms": 20,
                                  "send_application_bytes": 80, "receive_application_bytes": 0})
