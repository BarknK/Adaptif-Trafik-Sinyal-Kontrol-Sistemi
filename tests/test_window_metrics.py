import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from uuid import UUID

from services.producer.telemetry_schema import RunIdentity, make_record

from services.streaming.window_metrics import bind_checkpoint, intersection_sample, window_records


class WindowMetricsTests(unittest.TestCase):
    def setUp(self):
        fixture = Path(__file__).resolve().parents[1] / "docs/examples/telemetry-sumo-seed42.json"
        self.records = json.loads(fixture.read_text())

    def test_only_selected_run_and_intersection_snapshots(self):
        for record in self.records:
            message = SimpleNamespace(topic="raw", partition=0, offset=5, key=b"key",
                                      value=json.dumps(record).encode())
            self.assertIsNone(intersection_sample(message, "other run"))
            sample = intersection_sample(message, record["run_id"])
            if record["event_type"] == "intersection":
                self.assertEqual(sample[4:7], (record["intersection_id"], record["event_id"],
                                               int(record["simulation_time_s"] * 1_000_000)))
            else:
                self.assertIsNone(sample)

    def test_checkpoint_identity(self):
        with TemporaryDirectory() as directory:
            checkpoint = Path(directory)
            bind_checkpoint(checkpoint, {"run": 1})
            bind_checkpoint(checkpoint, {"run": 1})
            with self.assertRaisesRegex(ValueError, "different WP12 query"):
                bind_checkpoint(checkpoint, {"run": 2})

    def test_checkpoint_from_another_job(self):
        with TemporaryDirectory() as directory:
            checkpoint = Path(directory)
            (checkpoint / "offsets").mkdir()
            with self.assertRaisesRegex(ValueError, "empty"):
                bind_checkpoint(checkpoint, {"run": 1})

    @unittest.skipUnless(importlib.util.find_spec("pyspark"), "requires the streaming runtime")
    def test_fixed_boundaries_and_hand_computed_metrics(self):
        from pyspark.sql import SparkSession

        spark = (SparkSession.builder.master("local[2]").appName("test window metrics")
                 .config("spark.ui.enabled", "false").config("spark.sql.shuffle.partitions", "2")
                 .config("spark.sql.session.timeZone", "UTC").getOrCreate())
        self.addCleanup(spark.stop)
        run = RunIdentity("normal", 42, run_id=UUID(int=1))
        other = RunIdentity("normal", 123, run_id=UUID(int=2))

        def sample(identity, step, intersection, size, queue, occupancy, wait, speed):
            metrics = dict(vehicle_count=size, halting_vehicle_count=int(queue > 0),
                           queue_length_estimate_m=queue, occupancy_pct=occupancy,
                           mean_waiting_time_s=wait, mean_speed_mps=speed)
            payload = dict(intersection_id=intersection, traffic_light_id=intersection,
                           program_id="fixed_normal", phase_index=0, signal_state="G",
                           remaining_phase_duration_s=None, lane_count=1, **metrics)
            payload["approaches"] = [dict(approach_group="d130", approach_direction="toward_yalova",
                                          lane_count=1, **metrics)]
            return make_record(identity, "intersection", step, step, "2026-12-12T12:00:00Z", payload)

        first = sample(run, 1, "A", 2, 10, 30, 6, 4)
        inputs = [first, first, sample(run, 8, "A", 1, 2, 10, 12, 10),
                  sample(run, 10, "A", 0, 0, 0, None, None),
                  sample(run, 2, "B", 0, 0, 0, None, None),
                  sample(other, 1, "A", 1, 99, 90, 99, 1)]
        rows = [("raw", 0, i, b"k", json.dumps(record).encode()) for i, record in enumerate(inputs)]
        source = spark.createDataFrame(rows, "topic string, partition int, offset long, key binary, value binary")
        results = {(row.intersection_id, row.window_start_s): row for row in
                   window_records(source, str(run.run_id), 10, 5).collect()}
        self.assertEqual(results.keys(), {("A", 0), ("A", 10), ("B", 0)})
        populated = results["A", 0]
        self.assertEqual((populated.sample_count, populated.vehicle_observation_count, populated.window_end_s),
                         (2, 3, 10))
        self.assertEqual((populated.mean_queue_length_m, populated.mean_occupancy_pct,
                          populated.mean_waiting_time_s, populated.mean_speed_mps), (6, 20, 8, 6))
        empty = results["A", 10]
        self.assertEqual((empty.sample_count, empty.populated_sample_count, empty.mean_queue_length_m), (1, 0, 0))
        self.assertIsNone(empty.mean_waiting_time_s)
        self.assertIsNone(empty.mean_speed_mps)
