"""Classify a bounded snapshot of the finalized Kafka metrics topic as JSON Lines."""

import argparse
import json
import math
import sys
from time import monotonic
from uuid import UUID, uuid4

from infrastructure.kafka.connection import bootstrap_servers
from services.streaming.read_telemetry import load_project_settings
from .congestion import classify_window, load_policy


def decode_value(value):
    try:
        return json.loads(value.decode("utf-8")) if value is not None else None
    except (ValueError, RecursionError):
        return None


def read_snapshot(consumer, topic, policy, timeout, run_id):
    from confluent_kafka import KafkaError, KafkaException, TopicPartition

    deadline = monotonic() + timeout

    def remaining():
        seconds = deadline - monotonic()
        if seconds <= 0:
            raise TimeoutError("metrics snapshot did not finish within the deadline")
        return seconds

    metadata = consumer.list_topics(timeout=remaining()).topics.get(topic)
    if metadata is None or metadata.error or not metadata.partitions:
        raise ValueError(f"Kafka topic unavailable: {topic}")
    assignments = []
    ends = {}
    for partition in sorted(metadata.partitions):
        start, end = consumer.get_watermark_offsets(TopicPartition(topic, partition), timeout=remaining())
        if start < end:
            assignments.append(TopicPartition(topic, partition, start))
            ends[partition] = end
    if assignments:
        consumer.assign(assignments)

    while ends:
        message = consumer.poll(min(remaining(), 1))
        if message is None:
            continue
        partition = message.partition()
        end = ends.get(partition)
        if error := message.error():
            if error.code() != KafkaError._PARTITION_EOF:
                raise KafkaException(error)
            if end is not None and message.offset() >= end:
                ends.pop(partition)
            continue
        if end is None:
            continue

        if message.offset() < end:
            record = decode_value(message.value())
            if run_id is None or not isinstance(record, dict) or record.get("run_id") in (None, run_id):
                result = classify_window(record, policy)
                result["kafka"] = {"topic": topic, "partition": partition, "offset": message.offset()}
                yield result
        if message.offset() >= end - 1:
            ends.pop(partition)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", type=UUID)
    parser.add_argument("--bootstrap-servers")
    parser.add_argument("--internal", action="store_true")
    parser.add_argument("--timeout", type=float, default=30)
    args = parser.parse_args()
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("timeout must be a finite positive number")

    try:
        from confluent_kafka import Consumer, KafkaException
    except ImportError:
        parser.error("install infrastructure/kafka/requirements.txt")

    consumer = None
    try:
        config = load_project_settings()
        topic = config["kafka_topics"]["intersection_metrics"]
        policy = load_policy(config)
        consumer = Consumer({
            "bootstrap.servers": bootstrap_servers(args.bootstrap_servers, args.internal),
            "group.id": f"wp13-snapshot-{uuid4()}",
            "enable.auto.commit": False,
            "enable.partition.eof": True,
            "auto.offset.reset": "error",
            "allow.auto.create.topics": False,
        })
        run_id = str(args.run_id) if args.run_id is not None else None
        for result in read_snapshot(consumer, topic, policy, args.timeout, run_id):
            print(json.dumps(result, allow_nan=False), flush=True)
    except (KafkaException, OSError, KeyError, TypeError, ValueError) as error:
        print(f"Classification failed: {error}", file=sys.stderr)
        return 1
    finally:
        if consumer is not None:
            consumer.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
