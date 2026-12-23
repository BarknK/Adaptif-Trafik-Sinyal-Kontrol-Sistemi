"""Read a bounded Kafka snapshot without advancing any consumer group offsets."""

from datetime import datetime, timedelta, timezone
import json
from time import monotonic
from uuid import uuid4

from infrastructure.kafka.connection import bootstrap_servers
from services.streaming.read_telemetry import load_project_settings


def capture(args):
    from confluent_kafka import Consumer, KafkaError, KafkaException, TopicPartition

    config = load_project_settings()["kafka_topics"]
    sources = {config[name]: stream for name, stream in (
        ("raw_telemetry", "raw"), ("intersection_metrics", "metrics"), ("control_events", "control"),
    )}
    if len(sources) != 3:
        raise ValueError("measurement requires three distinct configured topics")
    deadline = monotonic() + args.kafka_timeout

    def remaining():
        seconds = deadline - monotonic()
        if seconds <= 0:
            raise TimeoutError("Kafka snapshot deadline exceeded")
        return seconds

    consumer = Consumer({
        "bootstrap.servers": bootstrap_servers(args.bootstrap_servers, args.internal),
        "group.id": f"wp19-snapshot-{uuid4()}", "enable.auto.commit": False,
        "enable.auto.offset.store": False, "allow.auto.create.topics": False,
        "auto.offset.reset": "error", "enable.partition.eof": True,
    })
    try:
        metadata = consumer.list_topics(timeout=remaining()).topics
        ends = {}
        assignments = []
        offset_span = 0
        for topic in sources:
            if topic not in metadata or metadata[topic].error or not metadata[topic].partitions:
                raise ValueError(f"Kafka topic is unavailable: {topic}")
            for partition in metadata[topic].partitions:
                tp = TopicPartition(topic, partition)
                low, high = consumer.get_watermark_offsets(tp, timeout=remaining())
                offset_span += high - low
                if high > low:
                    assignments.append(TopicPartition(topic, partition, low))
                    ends[topic, partition] = high
        if offset_span > args.max_records:
            raise ValueError(f"retained snapshot spans {offset_span} offsets, limit is {args.max_records}")
        if not ends:
            return []
        consumer.assign(assignments)
        rows = []
        epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
        while ends:
            message = consumer.poll(min(1.0, remaining()))
            if message is None:
                continue
            topic = message.topic()
            partition = message.partition()
            key = topic, partition
            end = ends.get(key)
            offset = message.offset()
            error = message.error()
            if error is not None and error.code() != KafkaError._PARTITION_EOF:
                raise RuntimeError(f"Kafka read failed: {error}")
            if end is None:
                continue
            if error is None and offset < end:
                try:
                    row = json.loads(message.value().decode("utf-8"))
                except (AttributeError, TypeError, ValueError, RecursionError):
                    row = None
                timestamp_type, milliseconds = message.timestamp()
                stamp = None
                if milliseconds is not None and milliseconds >= 0:
                    try:
                        stamp = (epoch + timedelta(milliseconds=milliseconds)).isoformat()
                    except (ValueError, OverflowError):
                        pass
                rows.append(dict(stream=sources[topic], topic=topic, partition=partition,
                                 offset=offset, kafka_timestamp_type=timestamp_type, kafka_timestamp_utc=stamp, record=row))
            if offset >= end - (error is None):
                ends.pop(key)
                if ends:
                    # An active producer may keep writing to a partition we already finished.
                    consumer.pause([TopicPartition(topic, partition)])
        return rows
    except KafkaException as error:
        raise RuntimeError(f"Kafka snapshot failed: {error}") from error
    finally:
        consumer.close()
