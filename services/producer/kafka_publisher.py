"""Bounded asynchronous transport for the WP08 record contract."""

import json
import os
from pathlib import Path
from time import monotonic

from .telemetry_schema import validate_record


class PublishError(RuntimeError):
    pass


def encode_record(row):
    validate_record(row)
    kind = row["event_type"]
    field = {"simulation": "run_id", "lane": "lane_id", "intersection": "intersection_id",
             "vehicle": "vehicle_id"}[kind]
    key = f"{kind}:{row[field]}".encode("utf-8")
    value = json.dumps(row, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return key, value.encode("utf-8")


class Publisher:
    def __init__(self, client, topic):
        self.client = client
        self.topic = topic
        self.error = None

    def delivered(self, error, message):
        if error is not None and self.error is None:
            self.error = str(error)

    def check(self):
        if self.error is not None:
            raise PublishError(f"Kafka delivery failed: {self.error}")

    def publish(self, row):
        self.publish_bytes(*encode_record(row))

    def publish_bytes(self, key, value):
        deadline = monotonic() + 5
        self.client.poll(0)
        while True:
            self.check()
            try:
                self.client.produce(self.topic, key=key, value=value, on_delivery=self.delivered)
                return
            except BufferError:
                if monotonic() >= deadline:
                    raise PublishError("Kafka queue remained full for 5 seconds")
                self.client.poll(0.1)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        remaining = self.client.flush(12)
        self.check()
        if remaining:
            raise PublishError(f"Kafka flush timed out with {remaining} outstanding messages")


def open_publisher(root, explicit, internal):
    try:
        from infrastructure.kafka.admin import bootstrap_servers
    except ImportError as error:
        raise PublishError("Install infrastructure/kafka/requirements.txt for --kafka") from error
    path = root / Path(os.environ.get("TRAFFIC_CONFIG_PATH") or "config/project.json")
    try:
        topic = json.loads(path.read_text(encoding="utf-8"))["kafka_topics"]["raw_telemetry"]
    except (KeyError, TypeError) as error:
        raise PublishError(f"Missing raw telemetry topic in {path}") from error
    if topic != "traffic.telemetry.raw":
        raise PublishError(f"Unexpected raw telemetry topic in {path}")
    return open_topic_publisher(bootstrap_servers(explicit, internal), topic)


def open_topic_publisher(brokers, topic):
    try:
        from confluent_kafka import Producer
    except ImportError as error:
        raise PublishError("Install infrastructure/kafka/requirements.txt for Kafka output") from error
    return Publisher(Producer({
        "bootstrap.servers": brokers,
        "enable.idempotence": True, "acks": "all", "delivery.timeout.ms": 10000,
        "queue.buffering.max.messages": 10000, "queue.buffering.max.kbytes": 8192,
        "allow.auto.create.topics": False,
    }), topic)
