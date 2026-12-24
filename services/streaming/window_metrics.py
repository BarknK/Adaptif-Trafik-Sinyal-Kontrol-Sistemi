"""Publish finalized intersection windows for one WP10 run."""

import argparse
from datetime import datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
import re
from uuid import UUID

from infrastructure.kafka.connection import bootstrap_servers
from .read_telemetry import create_session, decode_message, kafka_source, load_project_settings

VERSION = 1
MAX_SIM_SECONDS = 253402300799
IDENTITY = ("run_id", "scenario_id", "seed", "control_mode", "intersection_id")


def intersection_sample(row, run_id):
    record, _ = decode_message(row)
    if record["run_id"] != run_id or record["event_type"] != "intersection":
        return None
    sim_us = Decimal(str(record["simulation_time_s"])) * 1_000_000
    if sim_us != int(sim_us) or sim_us > MAX_SIM_SECONDS * 1_000_000:
        raise ValueError(f"Unsupported simulation timestamp for event {record['event_id']}")
    source_utc = datetime.fromisoformat(record["produced_at_utc"]).astimezone(timezone.utc)
    return (
        *(record[field] for field in IDENTITY),
        record["event_id"], int(sim_us), source_utc, record["simulation_step"], record["vehicle_count"],
        float(record["queue_length_estimate_m"]), float(record["occupancy_pct"]),
        *(float(record[name]) if record[name] is not None else None
          for name in ("mean_waiting_time_s", "mean_speed_mps")),
    )


def window_records(raw, run_id, window_seconds, lateness_seconds):
    from pyspark.sql import functions as F

    sample_schema = """run_id string, scenario_id string, seed long, control_mode string,
        intersection_id string, event_id string, sim_us long, source_utc timestamp,
        simulation_step long, vehicle_count long, queue_m double, occupancy_pct double,
        wait_s double, speed_mps double"""
    parse = F.udf(lambda row: intersection_sample(row, run_id), sample_schema)
    samples = raw.select(parse(F.struct("topic", "partition", "offset", "key", "value")).alias("sample"))
    samples = samples.where(F.col("sample").isNotNull()).select("sample.*")
    samples = samples.withColumn("sim_clock", F.timestamp_micros("sim_us"))
    if raw.isStreaming:
        samples = samples.withWatermark("sim_clock", f"{lateness_seconds} seconds")
    samples = samples.dropDuplicates(["event_id", "sim_clock"])
    windows = samples.groupBy(*IDENTITY, F.window("sim_clock", f"{window_seconds} seconds")).agg(
        F.count("*").alias("sample_count"),
        F.count("speed_mps").alias("populated_sample_count"),
        F.sum("vehicle_count").alias("vehicle_observation_count"),
        F.min("simulation_step").alias("first_simulation_step"),
        F.max("simulation_step").alias("last_simulation_step"),
        F.min("source_utc").alias("first_produced_at_utc"),
        F.max("source_utc").alias("last_produced_at_utc"),
        F.avg("queue_m").alias("mean_queue_length_m"),
        F.avg("occupancy_pct").alias("mean_occupancy_pct"),
        F.sum(F.col("wait_s") * F.col("vehicle_count")).alias("total_wait"),
        F.sum(F.col("speed_mps") * F.col("vehicle_count")).alias("total_speed"),
    )
    windows = windows.withColumn("window_start_s", F.unix_seconds("window.start"))
    windows = windows.withColumn("window_end_s", F.unix_seconds("window.end"))
    windows = windows.withColumn("schema_version", F.lit(VERSION))
    windows = windows.withColumn(
        "metric_id", F.sha2(F.to_json(F.struct("schema_version", *IDENTITY, "window_start_s", "window_end_s")), 256),
    )
    return (windows.withColumn("mean_waiting_time_s", F.try_divide("total_wait", "vehicle_observation_count"))
            .withColumn("mean_speed_mps", F.try_divide("total_speed", "vehicle_observation_count"))
            .drop("window", "total_wait", "total_speed"))


def bind_checkpoint(path, settings):
    path.mkdir(parents=True, exist_ok=True)
    binding = path / "wp12-query.json"
    if binding.is_file():
        if json.loads(binding.read_text(encoding="utf-8")) != settings:
            raise ValueError("Checkpoint belongs to a different WP12 query")
        return
    if any(path.iterdir()):
        raise ValueError("WP12 requires an empty or previously bound checkpoint directory")
    with binding.open("x", encoding="utf-8") as stream:
        json.dump(settings, stream, ensure_ascii=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True, type=UUID)
    parser.add_argument("--checkpoint", required=True, type=Path)
    parser.add_argument("--bootstrap-servers")
    parser.add_argument("--internal", action="store_true")
    parser.add_argument("--starting-offsets", choices=("earliest", "latest"), default="earliest")
    parser.add_argument("--max-offsets", type=int, default=1000)
    parser.add_argument("--window-seconds", type=int)
    parser.add_argument("--lateness-seconds", type=int)
    parser.add_argument("--available-now", action="store_true")
    parser.add_argument("--ready-file", type=Path, help="Signal when the streaming query has started.")
    args = parser.parse_args()

    settings = load_project_settings()
    topics = settings["kafka_topics"]
    raw, output = topics["raw_telemetry"], topics["intersection_metrics"]
    width = settings["streaming"]["window_seconds"] if args.window_seconds is None else args.window_seconds
    lateness = settings["streaming"]["lateness_seconds"] if args.lateness_seconds is None else args.lateness_seconds
    if any(type(value) is not int or not 1 <= value <= 86400 for value in (width, lateness)):
        parser.error("window and lateness must each be 1..86400 integer seconds")
    if args.max_offsets <= 0:
        parser.error("max-offsets must be positive")
    if raw == output or not all(re.fullmatch(r"[A-Za-z0-9._-]{1,249}", topic) for topic in (raw, output)):
        parser.error("raw and metrics topics must be distinct Kafka topic names")
    brokers = bootstrap_servers(args.bootstrap_servers, args.internal)
    run_id = str(args.run_id)
    bind_checkpoint(args.checkpoint, dict(version=VERSION, run_id=run_id, brokers=brokers, source=raw,
                                          sink=output, window_seconds=width, lateness_seconds=lateness))

    from pyspark.sql import functions as F

    if args.ready_file:
        args.ready_file.unlink(missing_ok=True)
    spark = create_session("WP12 intersection metrics")
    try:
        source = kafka_source(spark, raw, brokers, args.starting_offsets, args.max_offsets)
        records = window_records(source, run_id, width, lateness)
        messages = records.select(
            F.concat_ws(":", "run_id", "intersection_id").alias("key"),
            F.to_json(F.struct("*"), {"ignoreNullFields": "false",
                                     "timestampFormat": "yyyy-MM-dd'T'HH:mm:ss.SSSSSSXXX"}).alias("value"),
        )
        writer = (messages.writeStream.format("kafka").outputMode("append")
                  .option("kafka.bootstrap.servers", brokers).option("topic", output)
                  .option("checkpointLocation", args.checkpoint.resolve().as_uri()))
        if args.available_now:
            writer = writer.trigger(availableNow=True)
        query = writer.start()
        if args.ready_file:
            args.ready_file.touch()
        query.awaitTermination()
    finally:
        if args.ready_file:
            args.ready_file.unlink(missing_ok=True)
        spark.stop()


if __name__ == "__main__":
    main()
