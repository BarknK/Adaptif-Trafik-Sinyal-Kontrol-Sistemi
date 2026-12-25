import json
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from services.producer.kafka_publisher import Publisher, PublishError, encode_record, open_publisher

ROOT = Path(__file__).resolve().parents[1]


class PublisherTests(unittest.TestCase):
    def setUp(self):
        self.rows = json.loads((ROOT / "docs/examples/telemetry-sumo-seed42.json").read_text())
        self.client = Mock()
        self.client.flush.return_value = 0
        self.publisher = Publisher(self.client, "traffic.telemetry.raw")

    def test_messages(self):
        fields = dict(vehicle="vehicle_id", lane="lane_id", intersection="intersection_id", simulation="run_id")
        self.assertEqual({row["event_type"] for row in self.rows}, set(fields))
        for row in self.rows:
            kind = row["event_type"]
            if kind == "vehicle":
                row = dict(row, acceleration_mps2=None)
            key, value = encode_record(row)
            self.assertEqual(key.decode(), f"{kind}:{row[fields[kind]]}")
            self.assertEqual(json.loads(value), row)
            with self.assertRaises(ValueError):
                self.publisher.publish(dict(row, event_id="invalid"))
        self.client.produce.assert_not_called()

    def test_queue_recovery_and_flush(self):
        self.client.produce.side_effect = [BufferError(), None]
        with self.publisher as publisher:
            publisher.publish(self.rows[0])
            self.client.flush.assert_not_called()
        self.client.flush.assert_called_once_with(12)

    def test_delivery_error_and_unconfirmed_flush(self):
        with self.assertRaisesRegex(PublishError, "outstanding"):
            with self.publisher:
                self.client.flush.return_value = 1
        with self.assertRaisesRegex(PublishError, "delivery failed"):
            with self.publisher:
                self.publisher.delivered("broker error", None)

    @patch("services.producer.kafka_publisher.monotonic", side_effect=[0, 6])
    def test_queue_timeout(self, clock):
        self.client.produce.side_effect = BufferError()
        with self.assertRaisesRegex(PublishError, "queue remained full"):
            self.publisher.publish(self.rows[0])

    @patch("confluent_kafka.Producer")
    def test_project_config_and_endpoint(self, producer):
        publisher = open_publisher(ROOT, "example:1234", False)
        self.assertEqual(publisher.topic, "traffic.telemetry.raw")
        self.assertEqual(producer.call_args.args[0]["bootstrap.servers"], "example:1234")

    @patch("confluent_kafka.Producer")
    def test_configurable_topic(self, _producer):
        import tempfile
        import os
        with tempfile.TemporaryDirectory() as temp:
            config = json.loads((ROOT / "config/project.json").read_text())
            config["kafka_topics"]["raw_telemetry"] = "demo.road.raw"
            file = Path(temp) / "cfg.json"
            file.write_text(json.dumps(config))
            with patch.dict(os.environ, TRAFFIC_CONFIG_PATH=str(file)):
                self.assertEqual(open_publisher(ROOT, "localhost:9092", False).topic, "demo.road.raw")
