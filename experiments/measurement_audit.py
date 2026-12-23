"""Optional audit views for WP19, leaving the original report schema intact."""

from collections import Counter
import json

from .measurement import CHECK, distinct, summary, utc


def raw_in_period(row, args):
    stamp = utc(row["produced_at_utc"])
    return args.start <= stamp < args.end


def reference_records(path, args):
    expected = {}
    with path.open(encoding="utf-8") as stream:
        for index, line in enumerate(stream, start=1):
            if index > args.max_records:
                raise ValueError("source JSONL exceeds the record limit")
            try:
                row = json.loads(line)
                CHECK["raw"](row)
                if (row["run_id"], row["control_mode"]) != (args.run_id, args.control_mode):
                    raise ValueError("source JSONL must belong to the selected run and mode")
                if raw_in_period(row, args):
                    record_id = row["event_id"]
                    if record_id in expected:
                        raise ValueError("duplicate producer event ID")
                    expected[record_id] = row
            except (ValueError, KeyError, TypeError, OverflowError, RecursionError) as error:
                raise ValueError(f"invalid source JSONL at line {index}: {error}") from error
    if not expected:
        raise ValueError("producer JSONL has no selected records in the UTC period")
    return expected


def reconcile_raw(entries, args, source):
    expected = reference_records(source, args)
    data, _, conflicts, _ = distinct(entries, args.run_id, args.control_mode)
    observed = {}
    invalid = set()
    for record_id, (row, _) in data["raw"].items():
        try:
            CHECK["raw"](row)
        except (ValueError, KeyError, TypeError, OverflowError):
            if record_id in expected:
                invalid.add(record_id)
            continue
        if raw_in_period(row, args):
            observed[record_id] = row

    common = expected.keys() & observed.keys()
    changed = {record_id for record_id in common if expected[record_id] != observed[record_id]}
    conflicting = {record_id for stream, record_id in conflicts if stream == "raw"}
    missing = expected.keys() - observed.keys()
    unexpected = observed.keys() - expected.keys()
    return {
        "matches": not (missing or unexpected or changed or conflicting),
        "source_records": len(expected),
        "valid_kafka_records": len(observed),
        "matched": len(common) - len(changed),
        "missing": len(missing),
        "unexpected": len(unexpected),
        "different_payload": len(changed),
        "invalid_expected": len(invalid),
        "conflicting_ids_in_capture": len(conflicting),
        "first_ids": {reason: sorted(ids)[:20] for reason, ids in (
            ("missing", missing), ("unexpected", unexpected), ("different_payload", changed),
            ("invalid_expected", invalid), ("conflicting", conflicting),
        )},
    }


def measure_window_publication(entries, args):
    data, _, _, _ = distinct(entries, args.run_id, args.control_mode)
    elapsed = []
    excluded = Counter()
    for row, stamp in data["metrics"].values():
        if stamp is None:
            excluded["missing_kafka_timestamp"] += 1
            continue
        if not args.start <= stamp < args.end:
            continue
        try:
            CHECK["metrics"](row)
        except (ValueError, KeyError, TypeError, OverflowError):
            excluded["invalid_schema"] += 1
            continue
        latest = utc(row["last_produced_at_utc"])
        first = utc(row["first_produced_at_utc"])
        if latest is None or first is None or first > latest or latest > stamp:
            excluded["invalid_or_reversed_clocks"] += 1
            continue
        elapsed.append((stamp - latest).total_seconds())
    return {"latest_sample_to_metric_kafka_timestamp": summary(elapsed), "excluded": dict(excluded)}
