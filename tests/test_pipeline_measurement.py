from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from uuid import UUID, uuid5

from experiments.measurement import measure, summary
from experiments.measurement_audit import measure_window_publication, reconcile_raw
from services.producer.telemetry_schema import RunIdentity, make_record

ROOT = Path(__file__).resolve().parents[1]
RUN = "00000000-0000-0000-0000-000000000015"
TLS = "1625834504"
BASE = datetime(2026, 12, 12, tzinfo=timezone.utc)


def stamp(seconds):
    return (BASE + timedelta(seconds=seconds)).isoformat()


def box(stream, row, seconds=5):
    return dict(stream=stream, record=row, kafka_timestamp_utc=stamp(seconds) if seconds is not None else None)


class MeasurementTests(unittest.TestCase):
    def setUp(self):
        fixture = ROOT / "docs/examples/adaptive-metrics-replay.jsonl"
        self.metric = json.loads(fixture.read_text().splitlines()[0])
        self.metric.update(first_produced_at_utc=stamp(1), last_produced_at_utc=stamp(3))
        self.event = {
            **{key: self.metric[key] for key in ("run_id", "intersection_id", "scenario_id", "seed",
                                                "control_mode", "window_start_s", "window_end_s",
                                                "first_produced_at_utc", "last_produced_at_utc")},
            "schema_version": 1, "event_id": str(uuid5(UUID(RUN), "control:2")), "sequence": 2,
            "proposal_id": str(uuid5(UUID(RUN), "control:1")), "decision_id": "a" * 64,
            "source_metric_id": self.metric["metric_id"], "status": "applied",
            "reason": "program_phase_and_clock_verified", "recorded_at_utc": stamp(7),
            "simulation_time_s": 11, "old_program": "fixed_normal", "new_program": "adaptive_low",
            "phase_index": 0, "signal_state": "GGGrr", "next_switch_s": 40,
        }
        self.args = SimpleNamespace(run_id=RUN, control_mode="adaptive", start=BASE, end=BASE + timedelta(seconds=10),
                                    first_step=1, last_step=11, sample_every_steps=5,
                                    include_final_step=True, max_latency_seconds=120)

    def report(self, *rows):
        return measure(rows, self.args, [TLS, "5553356464"])

    def test_known_intervals_rates_and_duplicate(self):
        measurement = self.report(box("metrics", self.metric), box("control", self.event, 7),
                                  box("control", self.event, 11))
        latest = measurement["latency_s"]["from_newest"]
        self.assertEqual(latest, {"n": 1, "min": 4, "mean": 4, "p50": 4, "p95": 4, "max": 4})
        self.assertEqual(measurement["latency_s"]["from_earliest"]["mean"], 6)
        self.assertEqual(measurement["rates"]["control"], {"records": 1, "records_per_wall_second": 0.1})
        self.assertEqual(measurement["diagnostics"]["control"]["identical_redeliveries"], 1)
        self.assertEqual(measurement["published_metric_ids_without_matched_verified_application"], 0)

    def test_inconsistent_missing_negative_and_suspect_times(self):
        for changes, metric, disposition in (
            ({}, None, "unmatched_metric"),
            ({"recorded_at_utc": None}, self.metric, "missing_or_invalid_applied_utc"),
            ({"last_produced_at_utc": stamp(4)}, self.metric, "inconsistent_source_utc"),
            ({"recorded_at_utc": stamp(2)}, self.metric, "negative_or_reversed_clock"),
            ({}, dict(self.metric, last_produced_at_utc=None), "missing_or_invalid_source_utc"),
            ({"simulation_time_s": 1}, self.metric, "invalid_simulation_time"),
            ({"reason": "incorrect"}, self.metric, "unverified_application"),
        ):
            with self.subTest(changes=changes, disposition=disposition):
                report = self.report(box("metrics", metric), box("control", self.event | changes))
                self.assertEqual(report["latency_s"]["events"][0]["disposition"], disposition)
                self.assertEqual(report["latency_s"]["from_newest"]["n"], 0)
                self.assertIsNone(report["latency_s"]["from_newest"]["p95"])
        self.args.max_latency_seconds = 5
        report = self.report(box("metrics", self.metric), box("control", self.event))
        self.assertEqual(report["latency_s"]["events"][0]["disposition"], "suspect_elapsed")
        self.assertEqual(report["latency_s"]["from_earliest"]["n"], 0)

    def test_other_runs_modes_and_conflicting_ids(self):
        another = self.event | {"run_id": str(UUID(int=20))}
        fixed = self.event | {"control_mode": "fixed_time"}
        report = self.report(box("metrics", self.metric), box("control", another), box("control", fixed),
                             box("control", self.event), box("control", self.event | {"new_program": "adaptive_high"}))
        self.assertEqual(report["diagnostics"]["control"], {"mode_mismatch": 1, "conflicting_ids": 1})
        self.assertEqual(report["rates"]["control"]["records"], 0)
        self.assertEqual(report["latency_s"]["events"], [])

    def test_baseline_and_missing_samples_are_not_zero_latency(self):
        self.args.control_mode = "fixed_time"
        run = RunIdentity("normal", 42, "fixed_time", UUID(RUN))
        traffic = dict(vehicle_count=0, halting_vehicle_count=0, mean_speed_mps=None, mean_waiting_time_s=None,
                       occupancy_pct=0, queue_length_estimate_m=0)
        approach = dict(traffic, approach_group="d130", approach_direction="toward_yalova", lane_count=1)
        payload = dict(traffic, intersection_id=TLS, traffic_light_id=TLS, program_id="fixed_normal",
                       phase_index=0, signal_state="G", remaining_phase_duration_s=None, lane_count=1,
                       approaches=[approach])
        raw = [box("raw", make_record(run, "intersection", step, step, stamp(seconds), payload), seconds)
               for step, seconds in ((5, 0), (10, 10), (11, 9))]
        report = self.report(*raw)
        self.assertEqual(report["continuity"][TLS]["missing_steps_first_50"], [10])
        self.assertEqual(report["continuity"][TLS]["observed_samples"], 2)
        self.assertEqual(report["continuity"]["5553356464"]["longest_missing_streak"], 3)
        self.assertEqual(report["rates"]["raw"]["records"], 2)
        self.assertIsNone(report["latency_s"]["from_newest"]["min"])

    def test_nearest_rank_endpoints(self):
        self.assertEqual(summary(list(range(1, 21)))["p95"], 19)
        self.assertEqual(summary([1, 2])["p50"], 1)


    def test_window_publication_latency_follows_kafka_clock(self):
        rows = [box("metrics", self.metric, 5), box("metrics", self.metric, 7)]
        report = measure_window_publication(rows, self.args)
        self.assertEqual(report["latest_sample_to_metric_kafka_timestamp"]["p95"], 2)
        self.assertEqual(report["latest_sample_to_metric_kafka_timestamp"]["n"], 1)
        self.assertEqual(measure_window_publication([box("metrics", self.metric, 2)], self.args)["excluded"],
                         {"invalid_or_reversed_clocks": 1})
        self.assertEqual(measure_window_publication([box("metrics", self.metric, None)], self.args)["excluded"],
                         {"missing_kafka_timestamp": 1})

    def test_raw_reconciliation_checks_ids_and_payloads(self):
        fixture = ROOT / "docs/examples/telemetry-sumo-seed42.json"
        samples = json.loads(fixture.read_text(encoding="utf-8"))
        sample = next(row for row in samples if row["event_type"] == "intersection")
        payload = {key: value for key, value in sample.items() if key not in (
            "schema_version", "event_id", "event_type", "run_id", "scenario_id", "seed", "control_mode",
            "simulation_step", "simulation_time_s", "produced_at_utc",
        )}
        run = RunIdentity("normal", 42, "adaptive", UUID(RUN))
        self.args.max_records = 20
        raw = [make_record(run, "intersection", step, step, stamp(step), payload) for step in (1, 3, 5)]
        with TemporaryDirectory() as temp:
            path = Path(temp) / "producer.jsonl"
            path.write_text(json.dumps(raw[0]) + "\n" + json.dumps(raw[1]) + "\n")
            matched = reconcile_raw([box("raw", raw[0]), box("raw", raw[1]), box("raw", raw[1])], self.args, path)
            self.assertTrue(matched["matches"])
            self.assertEqual(matched["matched"], 2)
            changed = dict(raw[0], phase_index=raw[0]["phase_index"] + 1)
            mismatch = reconcile_raw([box("raw", changed), box("raw", raw[2])], self.args, path)
            self.assertFalse(mismatch["matches"])
            self.assertEqual((mismatch["different_payload"], mismatch["missing"], mismatch["unexpected"]), (1, 1, 1))
