"""Load finalized Kafka metrics and control events into ClickHouse."""

import argparse
from collections import defaultdict
from contextlib import closing
from http.client import HTTPConnection, HTTPSConnection, HTTPException
import json
import math
import os
from pathlib import Path
import re
import sys
from time import monotonic
from urllib.parse import urlencode, urlsplit

from infrastructure.kafka.connection import bootstrap_servers
from services.streaming.read_telemetry import load_project_settings
from .records import EVENTS, METRICS, REJECTIONS, SIGNALS, route_record


class StorageError(RuntimeError):
    pass


class ClickHouse:
    def __init__(self, endpoint, database, username, password, timeout):
        self.endpoint = urlsplit(endpoint)
        if (self.endpoint.scheme not in ("http", "https") or not self.endpoint.hostname
                or self.endpoint.username is not None or self.endpoint.query or self.endpoint.fragment):
            raise ValueError("CLICKHOUSE_URL must be an HTTP(S) endpoint without credentials, query or fragment")
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,62}", database):
            raise ValueError("invalid ClickHouse database identifier")
        self.database = database
        self.username = username
        self.password = password
        self.timeout = timeout

    def execute(self, query, data=b""):
        connect = HTTPSConnection if self.endpoint.scheme == "https" else HTTPConnection
        params = urlencode({"query": query, "async_insert": 0, "wait_end_of_query": 1,
                            "max_execution_time": self.timeout, "date_time_input_format": "best_effort"})
        path = (self.endpoint.path or "/") + "?" + params
        headers = {"X-ClickHouse-User": self.username, "X-ClickHouse-Key": self.password,
                   "Content-Type": "application/x-ndjson"}
        try:
            with closing(connect(self.endpoint.hostname, self.endpoint.port, timeout=self.timeout + 2)) as connection:
                connection.request("POST", path, body=data, headers=headers)
                with connection.getresponse() as response:
                    message = response.read(8192)
                    status = response.status
        except (HTTPException, OSError) as error:
            raise StorageError(f"ClickHouse request failed: {error}") from error
        if status != 200 or message.strip():
            detail = message.decode("utf-8", errors="replace").strip()
            raise StorageError(f"ClickHouse returned HTTP {status}: {detail[:800]}")

    def init_schema(self):
        sql = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
        for statement in sql.replace("__DATABASE__", self.database).split(";"):
            if statement.strip():
                self.execute(statement.strip())

    def insert(self, table, rows):
        if table not in (METRICS, EVENTS, REJECTIONS, SIGNALS):
            raise ValueError(f"unknown analytics table {table}")
        body = "\n".join(json.dumps(row, ensure_ascii=False, allow_nan=False) for row in rows).encode()
        self.execute(f"INSERT INTO {self.database}.{table} FORMAT JSONEachRow", body)


def process_batch(messages, topics, sink, commit, report):
    """Persist every outcome before acknowledging any Kafka offset in a batch."""
    batches = defaultdict(list)
    offsets = {}
    for message in messages:
        if message.error():
            raise StorageError(f"Kafka consume failed: {message.error()}")
        location = (message.topic(), message.partition())
        table, row = route_record(message, topics[message.topic()])
        if table is not None:
            batches[table].append(row)
        offsets[location] = max(offsets.get(location, 0), message.offset() + 1)
    for table, rows in batches.items():
        sink.insert(table, rows)
    commit(offsets)
    for row in batches.get(REJECTIONS, ()):
        report(f"Rejected {row['kafka_topic']}[{row['kafka_partition']}]@{row['kafka_offset']}: {row['reason']!r}")
    return {name: len(rows) for name, rows in batches.items()}


def subscribe(consumer, topics, timeout):
    from confluent_kafka import OFFSET_INVALID, TopicPartition

    def assigned(client, partitions):
        positions = client.committed(partitions, timeout=timeout)
        for tp in positions:
            if tp.error is not None:
                raise StorageError(f"Kafka committed-offset lookup failed: {tp.error}")
            low, high = client.get_watermark_offsets(TopicPartition(tp.topic, tp.partition), timeout=timeout)
            if tp.offset == OFFSET_INVALID:
                tp.offset = low
            elif not low <= tp.offset <= high:
                raise StorageError(f"Kafka checkpoint {tp.topic}[{tp.partition}]@{tp.offset} is outside {low}..{high}")
        client.assign(positions)

    consumer.subscribe(list(topics), on_assign=assigned)


def consume(sink, topics, args):
    try:
        from confluent_kafka import Consumer, KafkaError, KafkaException, TopicPartition
        from confluent_kafka.admin import AdminClient
        from infrastructure.kafka.admin import KafkaSetupError, wait_for_metadata
    except ImportError as error:
        raise StorageError("Install infrastructure/kafka/requirements.txt") from error
    brokers = bootstrap_servers(args.bootstrap_servers, args.internal)
    options = {"bootstrap.servers": brokers, "socket.timeout.ms": 8000,
               "socket.connection.setup.timeout.ms": 3000, "log_level": 0}
    failures = []

    def broker_error(error):
        if error.code() == KafkaError._ALL_BROKERS_DOWN and not failures:
            failures.append(str(error))

    try:
        wait_for_metadata(AdminClient(options), args.request_timeout, tuple(topics))
        with closing(Consumer({
            **options, "group.id": args.group, "error_cb": broker_error,
            "enable.auto.commit": False, "enable.auto.offset.store": False,
            "allow.auto.create.topics": False, "auto.offset.reset": "error",
            "partition.assignment.strategy": "range",
            "fetch.max.bytes": 8 * 1024 * 1024, "queued.max.messages.kbytes": 8192,
        })) as consumer:
            subscribe(consumer, topics, args.request_timeout)

            def commit(offsets):
                ack = consumer.commit(
                    offsets=[TopicPartition(topic, partition, offset)
                             for (topic, partition), offset in offsets.items()],
                    asynchronous=False,
                )
                confirmed = {(tp.topic, tp.partition): tp.offset for tp in ack if tp.error is None}
                if confirmed != offsets:
                    raise StorageError("Kafka commit was not confirmed for all batch offsets")

            assignment_deadline = monotonic() + max(10, args.request_timeout)
            last_record = None
            completed = 0
            while args.max_batches is None or completed < args.max_batches:
                messages = consumer.consume(args.batch_size, timeout=args.poll_seconds)
                if failures:
                    raise StorageError(f"Kafka brokers unavailable: {failures[0]}")
                if messages:
                    counts = process_batch(messages, topics, sink, commit,
                                           lambda text: print(text, file=sys.stderr, flush=True))
                    print(json.dumps({"batch": completed + 1, "rows": counts}), flush=True)
                    completed += 1
                    last_record = monotonic()
                elif consumer.assignment():
                    now = monotonic()
                    if last_record is None:
                        last_record = now
                    if args.idle_exit_seconds and now - last_record >= args.idle_exit_seconds:
                        break
                elif last_record is None and monotonic() >= assignment_deadline:
                    raise StorageError("Kafka did not assign partitions before the startup deadline")
    except (KafkaException, KafkaSetupError) as error:
        raise StorageError(f"Kafka operation failed: {error}") from error


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--init-only", action="store_true", help="Create the database, tables and views, then exit.")
    parser.add_argument("--bootstrap-servers")
    parser.add_argument("--internal", action="store_true")
    parser.add_argument("--group", default=os.environ.get("CLICKHOUSE_KAFKA_GROUP") or "traffic-clickhouse-wp16-v1")
    parser.add_argument("--batch-size", type=int, default=200)
    parser.add_argument("--poll-seconds", type=float, default=1)
    parser.add_argument("--idle-exit-seconds", type=float, default=0)
    parser.add_argument("--max-batches", type=int)
    parser.add_argument("--request-timeout", type=int, default=8)
    args = parser.parse_args()
    if (not args.group or not 1 <= args.batch_size <= 1000 or not 1 <= args.request_timeout <= 30
            or not 0 < args.poll_seconds <= 5 or not math.isfinite(args.idle_exit_seconds)
            or args.idle_exit_seconds < 0 or (args.max_batches is not None and args.max_batches <= 0)):
        parser.error("invalid group, batch size or timeout limits")

    try:
        sink = ClickHouse(os.environ.get("CLICKHOUSE_URL") or "http://127.0.0.1:8123",
                          os.environ.get("CLICKHOUSE_DATABASE") or "traffic_analytics",
                          os.environ.get("CLICKHOUSE_USER") or "default", os.environ.get("CLICKHOUSE_PASSWORD") or "",
                          args.request_timeout)
        sink.init_schema()
        if not args.init_only:
            config = load_project_settings()["kafka_topics"]
            topics = {config[table]: table for table in (METRICS, EVENTS)}
            topics[config["raw_telemetry"]] = SIGNALS
            if (len(topics) != 3
                    or not all(re.fullmatch(r"[A-Za-z0-9._-]{1,249}", topic) for topic in topics)):
                raise ValueError("analytics requires three distinct valid topics")
            consume(sink, topics, args)
    except KeyboardInterrupt:
        return 130
    except (StorageError, OSError, ValueError, TypeError, KeyError) as error:
        print(f"ClickHouse ingestion failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
