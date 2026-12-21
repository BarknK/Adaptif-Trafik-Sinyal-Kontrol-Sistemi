from collections import Counter
import hashlib
import json
from pathlib import Path
import unittest
from uuid import UUID

from services.controller.congestion import IDENTITY, classify_window, load_policy
from services.controller.decision import DecisionEngine, load_rules
from services.controller.replay_decisions import replay_key

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config/project.json"
TLS = "1625834504"


def classification(start, level, run=1, intersection=TLS, width=10):
    identity = dict(schema_version=1, run_id=str(UUID(int=run)), scenario_id="normal", seed=42,
                    control_mode="fixed_time", intersection_id=intersection,
                    window_start_s=start, window_end_s=start + width)
    assert tuple(identity)[1:] == IDENTITY
    metric_id = hashlib.sha256(json.dumps(identity, separators=(",", ":")).encode()).hexdigest()
    queue, wait = {"low": (0, 0), "medium": (80, 0), "high": (80, 35), "insufficient": (80, 35)}[level]
    metric = dict(identity, metric_id=metric_id, sample_count=1 if level == "insufficient" else 2,
                  populated_sample_count=1, vehicle_observation_count=1,
                  first_simulation_step=start + 1, last_simulation_step=start + 2,
                  first_produced_at_utc="2026-12-12T12:00:00.000123Z",
                  last_produced_at_utc="2026-12-12T12:00:00.000456Z",
                  mean_queue_length_m=queue, mean_waiting_time_s=wait,
                  mean_occupancy_pct=0, mean_speed_mps=12)
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    return classify_window(metric, load_policy(config))


class DecisionTests(unittest.TestCase):
    def setUp(self):
        self.config = json.loads(CONFIG.read_text(encoding="utf-8"))
        self.rules = load_rules(self.config, ROOT)
        self.engine = DecisionEngine(self.rules)

    def test_consecutive_high_boundary_and_no_duplicate_plan(self):
        decisions = [self.engine.decide(classification(step, "high")) for step in (0, 10, 20, 30)]
        self.assertEqual([d["reason"] for d in decisions],
                         ["high_streak_pending", "high_streak_pending", "consecutive_high_windows", "same_program"])
        self.assertEqual([d["recommended_program"] for d in decisions], [None, None, "adaptive_high", None])
        self.assertEqual(decisions[0]["state_before"]["reference_program"], "fixed_normal")
        self.assertEqual(decisions[2]["last_produced_at_utc"], "2026-12-12T12:00:00.000456Z")

    def test_recovery_and_minimum_interval_are_inclusive(self):
        levels = ("high", "high", "high", "low", "low", "low", "medium", "medium", "medium")
        decisions = [self.engine.decide(classification(10 * i, level)) for i, level in enumerate(levels)]
        self.assertEqual([d["reason"] for d in decisions][3:],
                         ["recovery_pending", "cooldown", "consecutive_recovery_windows",
                          "cooldown", "cooldown", "classified_level"])
        self.assertEqual([d["recommended_program"] for d in decisions if d["outcome"] == "recommend"],
                         ["adaptive_high", "adaptive_low", "adaptive_medium"])

    def test_recovery_requires_same_level_and_high_clears_it(self):
        for i, level in enumerate(("high", "high", "high", "medium", "low", "high", "low", "low")):
            decision = self.engine.decide(classification(i * 10, level))
            if i in (3, 4, 6):
                self.assertEqual(decision["reason"], "recovery_pending")
        self.assertEqual(decision["recommended_program"], "adaptive_low")

    def test_gaps_and_unclassified_windows_reset_streak(self):
        first = self.engine.decide(classification(0, "high"))
        gap = self.engine.decide(classification(20, "high"))
        skipped = self.engine.decide(classification(30, "insufficient"))
        after = self.engine.decide(classification(40, "high"))
        self.assertFalse(first["gap"])
        self.assertTrue(gap["gap"])
        self.assertEqual(gap["state_after"]["high_streak"], 1)
        self.assertEqual(skipped["reason"], "unclassified_window")
        self.assertEqual(skipped["state_after"]["high_streak"], 0)
        self.assertEqual(after["state_after"]["high_streak"], 1)

    def test_duplicates_stale_and_corrupt_records_do_not_count(self):
        original = classification(0, "high")
        self.engine.decide(original)
        duplicate = self.engine.decide(original)
        self.assertEqual((duplicate["reason"], duplicate["decision_id"]), ("duplicate_window", None))
        self.engine.decide(classification(10, "high"))
        stale = self.engine.decide(original)
        self.assertEqual(stale["reason"], "out_of_order_window")
        self.assertEqual(stale["state_after"]["high_streak"], 2)
        invalid = classification(20, "low") | {"congestion_level": "high"}
        bad = self.engine.decide(invalid)
        self.assertEqual(bad["reason"], "invalid_classification_evidence")
        self.assertEqual(bad["state_after"]["high_streak"], 0)
        bad_id = self.engine.decide(classification(30, "high") | {"source_metric_id": "bad"})
        self.assertEqual((bad_id["reason"], bad_id["outcome"]), ("invalid_metric_id", "ignored"))

    def test_separate_runs_and_intersections_and_fixed_context(self):
        first = self.engine.decide(classification(0, "high"))
        second = self.engine.decide(classification(0, "high", run=2))
        other_tls = self.engine.decide(classification(0, "high", intersection="5553356464"))
        self.assertEqual([x["state_after"]["high_streak"] for x in (first, second, other_tls)], [1, 1, 1])
        self.assertEqual(len({x["decision_id"] for x in (first, second, other_tls)}), 3)
        self.assertEqual(self.engine.decide(classification(20, "high", width=20))["reason"],
                         "inconsistent_run_context")
        self.assertEqual(self.engine.decide(classification(0, "high", intersection="unknown"))["reason"],
                         "unknown_intersection")

    def test_validation_and_replay(self):
        rows = [classification(20, "high"), classification(0, "high"), classification(10, "high")]
        def replay(records):
            engine = DecisionEngine(self.rules)
            return [engine.decide(row) for row in sorted(records, key=replay_key)]
        decisions = replay(rows)
        self.assertEqual(decisions, replay(rows[::-1]))
        self.assertEqual(Counter(r["outcome"] for r in decisions), {"hold": 2, "recommend": 1})
        for key, value in (("consecutive_high_windows", 0), ("recovery_windows", True),
                           ("min_control_interval_seconds", -1)):
            with self.subTest(key=key):
                config = json.loads(CONFIG.read_text())
                config["control"][key] = value
                with self.assertRaisesRegex(ValueError, key):
                    load_rules(config, ROOT)
        self.config["control"]["signal_plans"]["alternative_programs"][2] = "nonexistent"
        with self.assertRaisesRegex(ValueError, "nonexistent"):
            load_rules(self.config, ROOT)
