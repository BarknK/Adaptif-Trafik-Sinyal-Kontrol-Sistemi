"""Report WP19 stream rates, continuity and verified application latency as JSON."""

import argparse
import json
from math import isfinite
from pathlib import Path
import sys
from uuid import UUID

from services.streaming.read_telemetry import load_project_settings
from .capture import capture
from .measurement import IDS, measure, utc
from .measurement_audit import measure_window_publication, reconcile_raw


def input_time(value):
    result = utc(value)
    if result is None:
        raise argparse.ArgumentTypeError("expected a UTC ISO 8601 timestamp")
    return result


def read_snapshot(path, limit):
    rows = []
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if not line.strip():
                continue
            row = json.loads(line)
            if not isinstance(row, dict) or row.get("stream") not in IDS or "record" not in row:
                raise ValueError("snapshot rows require stream and record fields")
            rows.append(row)
            if len(rows) > limit:
                raise ValueError(f"snapshot exceeds the {limit} record limit")
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True, type=UUID)
    parser.add_argument("--control-mode", required=True, choices=("adaptive", "fixed_time"))
    parser.add_argument("--from-utc", dest="start", required=True, type=input_time)
    parser.add_argument("--to-utc", dest="end", required=True, type=input_time)
    parser.add_argument("--first-step", required=True, type=int)
    parser.add_argument("--last-step", required=True, type=int)
    parser.add_argument("--sample-every-steps", required=True, type=int)
    parser.add_argument("--include-final-step", action="store_true")
    parser.add_argument("--max-latency-seconds", type=float, default=120)
    parser.add_argument("--expected-raw-jsonl", type=Path,
                        help="Reconcile raw event IDs and payloads against the producer's JSONL in the UTC period.")
    parser.add_argument("--window-publication-latency", action="store_true",
                        help="Measure elapsed wall time from the latest source sample to the metric Kafka timestamp.")
    parser.add_argument("--snapshot", type=Path, help="Recalculate from a saved capture instead of Kafka.")
    parser.add_argument("--save-snapshot", type=Path, help="Save the capture to a new JSONL file.")
    parser.add_argument("--bootstrap-servers")
    parser.add_argument("--internal", action="store_true")
    parser.add_argument("--kafka-timeout", type=float, default=30)
    parser.add_argument("--max-records", type=int, default=50000)
    args = parser.parse_args()
    if args.start >= args.end:
        parser.error("observation bounds must be increasing")
    if (not 1 <= args.first_step <= args.last_step or args.last_step - args.first_step >= 1_000_000
            or args.sample_every_steps < 1 or not 1 <= args.max_records <= 250_000
            or not 0 < args.kafka_timeout <= 120
            or not isfinite(args.max_latency_seconds) or args.max_latency_seconds <= 0):
        parser.error("invalid step range, record limit or timeout")
    if args.snapshot and args.save_snapshot:
        parser.error("--save-snapshot requires a Kafka capture")
    args.run_id = str(args.run_id)
    try:
        intersections = load_project_settings()["simulation"]["intersection_ids"]
        dataset = read_snapshot(args.snapshot, args.max_records) if args.snapshot else capture(args)
        report = measure(dataset, args, intersections)
        if args.expected_raw_jsonl:
            report["raw_reconciliation"] = reconcile_raw(dataset, args, args.expected_raw_jsonl)
        if args.window_publication_latency:
            report["window_publication_latency_s"] = measure_window_publication(dataset, args)
        if args.save_snapshot:
            with args.save_snapshot.open("x", encoding="utf-8") as stream:
                for envelope in dataset:
                    stream.write(json.dumps(envelope, ensure_ascii=True) + "\n")
        print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))
    except (ValueError, RuntimeError, OSError, KeyError, TypeError, ImportError) as error:
        print(f"WP19 measurement failed: {error}", file=sys.stderr)
        return 1
    if args.expected_raw_jsonl and not report["raw_reconciliation"]["matches"]:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
