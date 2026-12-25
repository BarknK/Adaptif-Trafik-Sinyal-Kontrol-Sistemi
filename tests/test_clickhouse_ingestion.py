import json
from pathlib import Path
import unittest
from unittest.mock import Mock
from uuid import UUID, uuid5

from infrastructure.clickhouse.ingest import ClickHouse, StorageError, process_batch, subscribe
from infrastructure.clickhouse.records import EVENTS, METRICS, REJECTIONS, route_record

ROOT = Path(__file__).resolve().parents[1]


def message(topic, row, offset=0, partition=0):
    mock = Mock()
    mock.topic.return_value = topic
    mock.partition.return_value = partition
    mock.offset.return_value = offset
    mock.timestamp.return_value = (1, 1760000000123)
    mock.value.return_value = row if isinstance(row, bytes) else json.dumps(row).encode()
    mock.error.return_value = None
    return mock


class IngestionTests(unittest.TestCase):
    def setUp(self):
        fixture = ROOT / "docs/examples/adaptive-metrics-replay.jsonl"
        self.metric = json.loads(fixture.read_text().splitlines()[0])
        self.metric.update(vehicle_observation_count=0, populated_sample_count=0, mean_queue_length_m=0,
                           mean_waiting_time_s=None, mean_speed_mps=None)
        self.topics = {"metrics": METRICS, "events": EVENTS}
        self.event = {
            "schema_version": 1, "event_id": str(uuid5(UUID(self.metric["run_id"]), "control:1")),
            "run_id": self.metric["run_id"], "scenario_id": "normal", "seed": 42, "control_mode": "adaptive",
            "sequence": 1, "status": "finished", "reason": "simulation_finished",
            "recorded_at_utc": "2026-12-12T12:00:00.123456+00:00", "simulation_time_s": 145,
            "eligible_metric_count": 39,
        }

    def test_normalization_keeps_nulls_offsets_and_source_time(self):
        table, metric = route_record(message("metrics", self.metric, offset=73), METRICS)
        self.assertEqual(table, METRICS)
        self.assertIsNone(metric["mean_speed_mps"])
        self.assertEqual(metric["kafka_offset"], 73)
        self.assertTrue(metric["kafka_timestamp_utc"].endswith(".123000"))
        table, event = route_record(message("events", self.event), EVENTS)
        self.assertEqual(table, EVENTS)
        self.assertEqual(event["recorded_at_utc"], "2026-12-12 12:00:00.123456")
        self.assertIsNone(event["new_program"])

    def test_invalid_records_are_quarantined_with_location(self):
        for table, topic, payload in [(METRICS, "metrics", b"{"),
                                      (METRICS, "metrics", dict(self.metric, mean_speed_mps=0)),
                                      (EVENTS, "events", dict(self.event, status="applied")),
                                      (EVENTS, "events", dict(self.event, event_id=str(UUID(int=0))))]:
            with self.subTest(table=table, payload=payload):
                destination, row = route_record(message(topic, payload, 12, 2), table)
                self.assertEqual(destination, REJECTIONS)
                self.assertEqual((row["kafka_topic"], row["kafka_partition"], row["kafka_offset"]), (topic, 2, 12))
                self.assertEqual(len(row["payload_sha256"]), 64)

    def test_commit_follows_both_tables_and_rejections(self):
        order = Mock()
        rows = [message("metrics", self.metric, 5), message("events", self.event, 9),
                message("metrics", b"{", 6)]
        result = process_batch(rows, self.topics, order.sink, order.commit, order.report)
        self.assertEqual(result, {METRICS: 1, EVENTS: 1, REJECTIONS: 1})
        self.assertEqual([x[0] for x in order.mock_calls],
                         ["sink.insert", "sink.insert", "sink.insert", "commit", "report"])
        order.commit.assert_called_once_with({("metrics", 0): 7, ("events", 0): 10})

    def test_insert_error_leaves_offsets_uncommitted(self):
        sink, commit = Mock(), Mock()
        sink.insert.side_effect = [None, StorageError("insert did not complete")]
        with self.assertRaises(StorageError):
            process_batch([message("metrics", self.metric), message("events", self.event)],
                          self.topics, sink, commit, Mock())
        commit.assert_not_called()

    def test_retained_beginning_and_out_of_range_commit(self):
        try:
            from confluent_kafka import OFFSET_INVALID, TopicPartition
        except ImportError:
            self.skipTest("Kafka integration dependency is missing")
        c = Mock()
        c.get_watermark_offsets.return_value = (10, 20)
        subscribe(c, self.topics, 8)
        callback = c.subscribe.call_args.kwargs["on_assign"]
        c.committed.return_value = [TopicPartition("metrics", 0, OFFSET_INVALID)]
        callback(c, [TopicPartition("metrics", 0)])
        self.assertEqual(c.assign.call_args.args[0][0].offset, 10)
        c.committed.return_value = [TopicPartition("metrics", 0, 9)]
        c.assign.reset_mock()
        with self.assertRaisesRegex(StorageError, "outside"):
            callback(c, [TopicPartition("metrics", 0)])
        c.assign.assert_not_called()

    def test_validate_http_and_insert_parameters(self):
        for endpoint in ("ftp://example.test", "http://user:secret@example.test"):
            with self.assertRaises(ValueError):
                ClickHouse(endpoint, "traffic", "default", "", 8)
        database = ClickHouse("http://localhost:8123", "traffic", "default", "", 8)
        database.execute = Mock()
        database.insert(METRICS, [{"mean_speed_mps": None}])
        query, payload = database.execute.call_args.args
        self.assertEqual(query, "INSERT INTO traffic.intersection_metrics FORMAT JSONEachRow")
        self.assertIsNone(json.loads(payload)["mean_speed_mps"])

    def test_observed_program_and_skipped_offsets(self):
        from infrastructure.clickhouse.records import SIGNALS
        rows = json.loads((ROOT / "docs/examples/telemetry-sumo-seed42.json").read_text())
        data = next(r for r in rows if r["event_type"] == "intersection")
        skip = next(r for r in rows if r["event_type"] == "vehicle")
        sink, commit = Mock(), Mock()
        counts = process_batch([message("raw", data, 1), message("raw", skip, 2)],
                               {"raw": SIGNALS}, sink, commit, Mock())
        self.assertEqual(counts, {SIGNALS: 1})
        self.assertEqual(sink.insert.call_args.args[1][0]["program_id"], data["program_id"])
        commit.assert_called_once_with({("raw", 0): 3})
        self.assertEqual(route_record(message("raw", dict(data, program_id="")), SIGNALS)[0], REJECTIONS)
