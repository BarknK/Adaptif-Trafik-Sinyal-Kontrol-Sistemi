import unittest

from infrastructure.grafana.smoke import inspect_frames, timestamp


def response(fields):
    return {"results": {"A": {"frames": [{
        "schema": {"fields": [{"name": name} for name in fields]},
        "data": {"values": list(fields.values())},
    }]}}}


class GrafanaSmokeTests(unittest.TestCase):
    def test_table_with_null_metrics(self):
        payload = response({"time": [1000, 2000], "metric_id": ["one", "two"],
                            "mean_speed_mps": [None, 0], "mean_waiting_time_s": [None, 0]})
        self.assertEqual(inspect_frames(payload, "metric_id"), (2, 1))

    def test_duplicate_event_is_a_failure(self):
        payload = response({"time": [1000, 2000], "event_id": ["one", "one"]})
        with self.assertRaisesRegex(ValueError, "duplicated event_id"):
            inspect_frames(payload, "event_id")

    def test_utc_and_offset_produce_same_bounds(self):
        self.assertEqual(timestamp("2026-12-12T22:00:00Z"), timestamp("2026-12-13T01:00:00+03:00"))


    def test_baseline_applied_events_must_be_empty(self):
        empty = response({"time": [], "event_id": []})
        self.assertEqual(inspect_frames(empty, "event_id", expect_empty=True), (0, 0))
        with self.assertRaisesRegex(ValueError, "no rows returned"):
            inspect_frames(empty, "event_id")
        with self.assertRaisesRegex(ValueError, "expected no rows"):
            inspect_frames(response({"time": [1000], "event_id": ["one"]}), "event_id", expect_empty=True)
