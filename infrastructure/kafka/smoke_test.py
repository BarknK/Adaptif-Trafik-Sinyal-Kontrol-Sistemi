"""Verify Kafka with an isolated, short-lived infrastructure probe."""

import argparse
import json
import sys
import time
from uuid import UUID, uuid4

from confluent_kafka import OFFSET_BEGINNING, Consumer, KafkaException, Producer, TopicPartition
from confluent_kafka.admin import AdminClient

from .admin import (
    RPC_TIMEOUT_S, KafkaSetupError, TopicSpec, add_connection_arguments, connect_settings,
    create_topics, verify_topics, wait_for_metadata,
)

PROBE_PREFIX = "traffic.dev.smoke."
PROBE_RETENTION_MS = 3_600_000
MESSAGE_TIMEOUT_S = 10


def probe_payload(probe_id: UUID) -> tuple[bytes, bytes]:
    return str(probe_id).encode("ascii"), json.dumps(
        {"type": "wp09_smoke_test", "probe_id": str(probe_id), "message": "Kafka round-trip"},
        separators=(",", ":"),
    ).encode("utf-8")


def publish(config: dict, topic: str, key: bytes, value: bytes):
    delivery = []
    producer = Producer({
        **config, "enable.idempotence": True, "acks": "all",
        "message.timeout.ms": MESSAGE_TIMEOUT_S * 1000,
        "allow.auto.create.topics": False,
    })
    try:
        producer.produce(topic, partition=0, key=key, value=value, on_delivery=lambda err, msg: delivery.append((err, msg)))
        pending = producer.flush(MESSAGE_TIMEOUT_S)
        if pending or not delivery:
            raise KafkaSetupError("Timed out waiting for Kafka delivery acknowledgement.")
        error, message = delivery[0]
        if error:
            raise KafkaSetupError(f"Probe delivery failed: {error}")
        return message.partition(), message.offset()
    finally:
        if len(producer):
            producer.purge()
            producer.poll(0)


def consume(config: dict, topic: str, probe_id: UUID, key: bytes, value: bytes):
    consumer = Consumer({
        **config, "group.id": f"wp09-smoke-{probe_id.hex}", "enable.auto.commit": False,
        "allow.auto.create.topics": False,
    })
    try:
        consumer.assign([TopicPartition(topic, 0, OFFSET_BEGINNING)])
        deadline = time.monotonic() + MESSAGE_TIMEOUT_S
        while (remaining := deadline - time.monotonic()) > 0:
            message = consumer.poll(min(0.5, remaining))
            if message is None:
                continue
            if message.error():
                raise KafkaSetupError(f"Probe consumption failed: {message.error()}")
            if message.key() != key or message.value() != value:
                raise KafkaSetupError("Received probe key or bytes did not match the expected message.")
            return message.partition(), message.offset()
        raise KafkaSetupError("Timed out waiting for the Kafka probe message.")
    finally:
        consumer.close()


def delete_probe(admin: AdminClient, topic: str) -> None:
    future = admin.delete_topics([topic], operation_timeout=RPC_TIMEOUT_S, request_timeout=RPC_TIMEOUT_S)[topic]
    future.result(timeout=RPC_TIMEOUT_S + 1)


def smoke_test(config: dict, topics: tuple[TopicSpec, ...], timeout: float, keep: bool, saved_probe: UUID | None) -> None:
    admin = AdminClient(config)
    metadata = verify_topics(admin, topics, timeout)
    endpoints = ", ".join(f"{broker.host}:{broker.port}" for broker in metadata.brokers.values())
    print(f"Required topics verified. Kafka brokers advertised: {endpoints}")

    probe_id = saved_probe or uuid4()
    topic = PROBE_PREFIX + probe_id.hex
    if topic in {spec.name for spec in topics}:
        raise KafkaSetupError("The smoke probe topic conflicts with a project topic.")
    key, value = probe_payload(probe_id)
    if saved_probe is not None:
        wait_for_metadata(admin, timeout, (topic,))
        partition, offset = consume(config, topic, probe_id, key, value)
        print(f"Persistence probe verified: {probe_id} ({topic}, partition {partition}, offset {offset})")
        return

    create_topics(admin, (TopicSpec(topic, 1, 1, PROBE_RETENTION_MS),))
    try:
        wait_for_metadata(admin, timeout, (topic,))
        sent = publish(config, topic, key, value)
        received = consume(config, topic, probe_id, key, value)
        if sent != received:
            raise KafkaSetupError(f"Probe was written to {sent} and read from {received}.")
    except BaseException:
        try:
            delete_probe(admin, topic)
        except (KafkaException, TimeoutError) as error:
            print(f"Could not clean up test topic {topic}: {error}", file=sys.stderr)
        raise

    if keep:
        print(f"Probe retained for restart verification: {probe_id} ({topic})")
    else:
        delete_probe(admin, topic)
        print(f"Temporary test topic deleted: {topic}")
    print(f"Kafka round trip passed: partition {sent[0]}, offset {sent[1]}, key and value bytes verified.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    add_connection_arguments(parser)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--keep-probe", action="store_true", help="Keep the isolated test topic for a restart check.")
    mode.add_argument("--verify-probe", type=UUID, help="Read a retained probe without writing a new message.")
    args = parser.parse_args(argv)
    try:
        config, topics = connect_settings(args)
        smoke_test(config, topics, args.timeout, args.keep_probe, args.verify_probe)
    except (KafkaException, KafkaSetupError, TimeoutError, ValueError) as error:
        print(f"Kafka smoke test failed: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
