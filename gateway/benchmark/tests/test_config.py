from dataclasses import replace
import unittest

from gateway.benchmark.config import Condition, Profile, RunConfig, test_matrix


class ConfigTests(unittest.TestCase):
    def test_validation_and_software_label(self):
        normal = RunConfig(1, 16, 10, 1, Profile.UDP)
        self.assertEqual(normal.message_count, 500)
        self.assertEqual(replace(normal, message_count=2, software=True).message_count, 2)
        self.assertTrue(replace(normal, message_count=2, pilot=True).pilot)
        for change in (
            {"test_id": 0}, {"payload_size": 32}, {"rate": 11}, {"repetition": 0},
            {"pilot": True, "software": True},
            {"profile": "other"}, {"condition": "other"}, {"message_count": 2},
            {"message_count": 0, "software": True}, {"max_outstanding": 0},
            {"response_deadline_s": 0}, {"response_deadline_s": float("inf")},
            {"post_send_window_s": -1}, {"post_send_window_s": float("nan")},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                replace(normal, **change)

    def test_full_matrix(self):
        runs = test_matrix()
        self.assertEqual(len(runs), 216)
        self.assertEqual(len({run.test_id for run in runs}), 216)
        keys = {(r.profile, r.payload_size, r.rate, r.repetition, r.condition) for r in runs}
        self.assertEqual(len(keys), 216)
        self.assertEqual({r.profile for r in runs}, set(Profile))
        self.assertEqual({r.condition for r in runs}, set(Condition))
        self.assertTrue(all(r.message_count == 500 and not r.software for r in runs))
