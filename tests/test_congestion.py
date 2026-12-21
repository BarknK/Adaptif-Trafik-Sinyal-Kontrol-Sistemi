from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path
import unittest
from uuid import UUID

from services.controller.congestion import IDENTITY, INDICATORS, classify_window, load_policy, severity

ROOT = Path(__file__).resolve().parents[1]


class CongestionTests(unittest.TestCase):
    def setUp(self):
        self.config = json.loads((ROOT / "config/project.json").read_text())
        self.policy = load_policy(self.config)
        self.row = dict(
            schema_version=1, run_id=str(UUID(int=1)), scenario_id="normal", seed=42, control_mode="fixed_time",
            intersection_id="1625834504", window_start_s=0, window_end_s=10,
            first_simulation_step=1, last_simulation_step=8,
            sample_count=2, populated_sample_count=2, vehicle_observation_count=3,
            first_produced_at_utc="2026-12-12T12:00:00.123456Z", last_produced_at_utc="2026-12-12T12:00:01.234567Z",
            mean_queue_length_m=6, mean_waiting_time_s=8, mean_speed_mps=6, mean_occupancy_pct=20,
        )
        identity = {"schema_version": 1, **{name: self.row[name] for name in IDENTITY}}
        self.row["metric_id"] = hashlib.sha256(json.dumps(identity, separators=(",", ":")).encode()).hexdigest()

    def test_each_boundary_and_ordinal_direction(self):
        for field in INDICATORS:
            medium, high = (self.policy[field][key] for key in ("medium", "high"))
            worsening = -1 if field == "mean_speed_mps" else 1
            checks = [(medium - worsening / 10, "low"), (medium, "medium"),
                      (high - worsening / 10, "medium"), (high, "high"), (high + worsening / 10, "high")]
            for value, level in checks:
                with self.subTest(field=field, value=value):
                    self.assertEqual(severity(field, value, self.policy[field]), level)

    def test_conflicting_indicators_and_reproducibility(self):
        row = dict(self.row, mean_queue_length_m=0, mean_waiting_time_s=0, mean_speed_mps=12, mean_occupancy_pct=0)
        low = classify_window(row, self.policy)
        medium = classify_window(dict(row, mean_queue_length_m=80), self.policy)
        high = classify_window(dict(row, mean_queue_length_m=80, mean_waiting_time_s=35), self.policy)
        self.assertEqual([r["congestion_level"] for r in (low, medium, high)], ["low", "medium", "high"])
        self.assertEqual(classify_window(self.row, self.policy),
                         classify_window(dict(reversed(list(self.row.items()))), self.policy))
        self.assertEqual(classify_window(self.row, self.policy)["source_metric_id"], self.row["metric_id"])

    def test_empty_and_insufficient_are_distinct(self):
        empty = dict(self.row, populated_sample_count=0, vehicle_observation_count=0, mean_queue_length_m=0,
                     mean_waiting_time_s=None, mean_speed_mps=None, mean_occupancy_pct=0)
        result = classify_window(empty, self.policy)
        self.assertEqual((result["disposition"], result["congestion_level"]), ("classified", "low"))
        self.assertTrue(result["reason"]["empty_window"])
        self.assertIsNone(result["indicators"]["mean_speed_mps"])
        empty.pop("mean_speed_mps")
        result = classify_window(empty, self.policy)
        self.assertEqual((result["disposition"], result["congestion_level"]), ("insufficient_data", None))
        small = classify_window(dict(self.row, sample_count=1, populated_sample_count=1), self.policy)
        self.assertEqual(small["reason"]["code"], "too_few_samples")
        missing = classify_window(dict(self.row, mean_waiting_time_s=None), self.policy)
        self.assertEqual(missing["reason"]["code"], "missing_indicators")

    def test_invalid_input_never_votes(self):
        for changes in (dict(mean_speed_mps=math.nan), dict(mean_waiting_time_s=True),
                        dict(mean_occupancy_pct=101), dict(mean_queue_length_m=-1),
                        dict(sample_count=1), dict(metric_id="bad"), dict(schema_version=2),
                        dict(first_produced_at_utc="2026-12-12T12:00:00")):
            with self.subTest(changes=changes):
                result = classify_window(dict(self.row, **changes), self.policy)
                self.assertEqual((result["disposition"], result["congestion_level"]), ("invalid", None))
                json.dumps(result, allow_nan=False)

    def test_policy_validation_and_override(self):
        for name, value in (("min_samples", True), ("mean_waiting_time_s", {"medium": 2, "high": 1}),
                            ("mean_speed_mps", {"medium": 4, "high": 4}),
                            ("mean_queue_length_m", {"medium": 4, "high": float("inf")}),
                            ("mean_occupancy_pct", {"medium": 20, "high": 110})):
            with self.subTest(name=name):
                config = deepcopy(self.config)
                config["control"]["thresholds"][name] = value
                with self.assertRaises(ValueError):
                    load_policy(config)
        self.config["control"]["thresholds"]["min_samples"] = 3
        self.assertEqual(classify_window(self.row, load_policy(self.config))["disposition"], "insufficient_data")
