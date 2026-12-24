"""Inspect WP10 Kafka telemetry in checkpointed Spark micro-batches."""

import argparse
from collections import Counter
import json
import os
from pathlib import Path

from services.producer.telemetry_schema import validate_record

ROOT = Path(__file__).resolve().parents[2]
CONNECTOR = "org.apache.spark:spark-sql-kafka-0-10_2.13:4.0.1"


def load_project_settings():
    config = ROOT / Path(os.environ.get("TRAFFIC_CONFIG_PATH") or "config/project.json")
    return json.loads(config.read_text(encoding="utf-8"))


def create_session(name):
    from pyspark.sql import SparkSession

    builder = SparkSession.builder.appName(name).config("spark.sql.session.timeZone", "UTC")
    jar_dir = os.environ.get("TRAFFIC_SPARK_KAFKA_JAR_DIR")
    if jar_dir:
        files = sorted(Path(jar_dir).resolve().glob("*.jar"))
        if len(files) != 4:
            raise ValueError("expected the four preinstalled Spark Kafka JARs")
        builder.config("spark.jars", ",".join(str(path) for path in files))
    else:
        builder.config("spark.jars.packages", CONNECTOR)
        builder.config("spark.jars.repositories", "https://repo.maven.apache.org/maven2")
    return builder.getOrCreate()


def kafka_source(spark, topic, brokers, starting_offsets, max_offsets):
    return (spark.readStream.format("kafka")
            .option("subscribe", topic)
            .option("kafka.bootstrap.servers", brokers)
            .option("startingOffsets", starting_offsets)
            .option("maxOffsetsPerTrigger", max_offsets)
            .option("failOnDataLoss", "true")
            .load())


def decode_message(row):
    location = f"{row.topic}[{row.partition}]@{row.offset}"
    try:
        record = json.loads(bytes(row.value).decode("utf-8"))
        if not isinstance(record, dict):
            raise ValueError("expected a JSON object")
        validate_record(record)
        return record, bytes(row.key).decode("utf-8")
    except (ValueError, TypeError, OverflowError, RecursionError) as error:
        raise ValueError(f"Invalid telemetry at {location}: {str(error)[:200]}") from error


def inspect_batch(batch, batch_id, sample_limit):
    counts = Counter()
    for index, row in enumerate(batch.toLocalIterator()):
        record, key = decode_message(row)
        counts[record["event_type"]] += 1
        if index < sample_limit:
            print(json.dumps(dict(batch=batch_id, topic=row.topic, partition=row.partition,
                                  offset=row.offset, key=key, kafka_timestamp_utc=row.kafka_utc,
                                  record=record), ensure_ascii=False), flush=True)
    print(json.dumps(dict(batch=batch_id, counts=counts)), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", required=True)
    parser.add_argument("--bootstrap-servers")
    parser.add_argument("--internal", action="store_true")
    parser.add_argument("--starting-offsets", choices=("earliest", "latest"), default="earliest")
    parser.add_argument("--max-offsets", type=int, default=1000)
    parser.add_argument("--samples", type=int, default=0)
    parser.add_argument("--available-now", action="store_true")
    args = parser.parse_args()
    if not 0 <= args.samples <= 100 or args.max_offsets <= 0:
        parser.error("require 0..100 samples and a positive offset limit")

    from infrastructure.kafka.connection import bootstrap_servers

    topics = load_project_settings()["kafka_topics"]
    spark = create_session("WP11 Kafka telemetry")
    try:
        stream = kafka_source(spark, topics["raw_telemetry"], bootstrap_servers(args.bootstrap_servers, args.internal),
                              args.starting_offsets, args.max_offsets)
        stream = stream.selectExpr("topic", "partition", "offset", "key", "value",
                                   "date_format(timestamp, 'yyyy-MM-dd HH:mm:ss.SSS') as kafka_utc")
        writer = (stream.writeStream.option("checkpointLocation", args.checkpoint)
                  .foreachBatch(lambda batch, index: inspect_batch(batch, index, args.samples)))
        if args.available_now:
            writer = writer.trigger(availableNow=True)
        writer.start().awaitTermination()
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
