"""Auditable elapsed-time, record-rate and continuity measurements for one run."""

from collections import Counter, defaultdict
from datetime import datetime, timedelta
import json
from math import ceil

from infrastructure.clickhouse.records import normalize_event, normalize_metric
from services.controller.congestion import number
from services.producer.telemetry_schema import validate_record

IDS = {"raw": "event_id", "metrics": "metric_id", "control": "event_id"}
CHECK = {"raw": validate_record, "metrics": normalize_metric, "control": normalize_event}
SOURCE_FIELDS = ("first_produced_at_utc", "last_produced_at_utc")


def utc(value):
    try:
        date = datetime.fromisoformat(value)
        if "T" in value and date.utcoffset() == timedelta(0):
            return date
    except (TypeError, ValueError, OverflowError):
        pass
    return None


def distinct(entries, run_id, mode):
    buckets = {stream: {} for stream in IDS}
    diagnostics = {stream: Counter() for stream in IDS}
    conflicts = set()
    context = set()
    for envelope in entries:
        stream = envelope["stream"]
        row = envelope["record"]
        if not isinstance(row, dict):
            diagnostics[stream]["unattributed"] += 1
            continue
        if row.get("run_id") != run_id:
            continue
        if row.get("control_mode") != mode:
            diagnostics[stream]["mode_mismatch"] += 1
            continue
        scenario, seed = row.get("scenario_id"), row.get("seed")
        if type(scenario) is str and type(seed) is int:
            context.add((scenario, seed))
        record_id = row.get(IDS[stream])
        if not isinstance(record_id, str) or not record_id:
            diagnostics[stream]["missing_id"] += 1
            continue
        stamp = utc(envelope.get("kafka_timestamp_utc"))
        previous = buckets[stream].get(record_id)
        if previous is None:
            buckets[stream][record_id] = row, stamp
        elif json.dumps(previous[0], sort_keys=True) == json.dumps(row, sort_keys=True):
            diagnostics[stream]["identical_redeliveries"] += 1
            if stamp is not None and (previous[1] is None or stamp < previous[1]):
                buckets[stream][record_id] = row, stamp
        else:
            conflicts.add((stream, record_id))

    if len(context) > 1:
        raise ValueError("selected run and mode contain conflicting scenario/seed identities")
    for stream, record_id in conflicts:
        buckets[stream].pop(record_id)
        diagnostics[stream]["conflicting_ids"] += 1
    context = next(iter(context), (None, None))
    return buckets, diagnostics, sorted(conflicts), context


def latency_sample(event, metrics, intersections, max_latency_s):
    event_id = event["event_id"]
    metric_id = event.get("source_metric_id")
    tls = event.get("intersection_id")
    result = {"event_id": event_id, "metric_id": metric_id if isinstance(metric_id, str) else None,
              "intersection_id": tls if isinstance(tls, str) else None}

    applied = utc(event.get("recorded_at_utc"))
    if applied is None:
        return dict(result, disposition="missing_or_invalid_applied_utc")
    result["verified_applied_at_utc"] = applied.isoformat()
    if not isinstance(metric_id, str) or metric_id not in metrics:
        return dict(result, disposition="unmatched_metric")
    if tls not in intersections:
        return dict(result, disposition="unknown_intersection")
    metric = metrics[metric_id][0]
    identity = ("run_id", "intersection_id", "scenario_id", "seed", "control_mode", "window_start_s", "window_end_s")
    if any(event.get(field) != metric.get(field) for field in identity):
        return dict(result, disposition="inconsistent_identity")
    first, last = (utc(metric.get(field)) for field in SOURCE_FIELDS)
    if first is None or last is None:
        return dict(result, disposition="missing_or_invalid_source_utc")
    if any(utc(event.get(field)) != utc(metric.get(field)) for field in SOURCE_FIELDS):
        return dict(result, disposition="inconsistent_source_utc")
    result.update(earliest_sample_utc=first.isoformat(), newest_sample_utc=last.isoformat())
    if first > last or last > applied:
        return dict(result, disposition="negative_or_reversed_clock")
    simulation_time = event.get("simulation_time_s")
    if (not number(simulation_time)
            or type(metric.get("window_end_s")) is not int or simulation_time < metric["window_end_s"]):
        return dict(result, disposition="invalid_simulation_time")
    if (event.get("reason") != "program_phase_and_clock_verified" or event.get("phase_index") != 0
            or event.get("old_program") == event.get("new_program")):
        return dict(result, disposition="unverified_application")
    try:
        normalize_metric(metric)
        normalize_event(event)
    except (ValueError, TypeError, KeyError, OverflowError):
        return dict(result, disposition="invalid_source_or_event_schema")
    earliest = (applied - first).total_seconds()
    newest = (applied - last).total_seconds()
    result.update(window_end_s=metric["window_end_s"], applied_simulation_time_s=simulation_time,
                  earliest_elapsed_s=earliest, newest_elapsed_s=newest)
    return dict(result, disposition="suspect_elapsed" if earliest > max_latency_s else "measured")


def summary(values):
    values = sorted(values)
    if not values:
        return {"n": 0, **dict.fromkeys(("min", "mean", "p50", "p95", "max"))}

    def quantile(percent):
        return values[ceil(len(values) * percent / 100) - 1]

    return {"n": len(values), "min": values[0], "mean": sum(values) / len(values),
            "p50": quantile(50), "p95": quantile(95), "max": values[-1]}


def coverage(expected, observed):
    missing = []
    longest = streak = 0
    for step in expected:
        if step in observed:
            streak = 0
        else:
            streak += 1
            longest = max(longest, streak)
            missing.append(step)
    return {"expected_samples": len(expected), "observed_samples": len(expected) - len(missing),
            "missing_samples": len(missing), "coverage_fraction": (1 - len(missing) / len(expected)) if expected else None,
            "missing_steps_first_50": missing[:50], "longest_missing_streak": longest,
            "off_schedule_samples": len(observed.difference(expected))}


def measure(entries, args, intersections):
    data, diagnostics, conflicts, (scenario, seed) = distinct(entries, args.run_id, args.control_mode)
    elapsed = (args.end - args.start).total_seconds()

    def in_period(stamp):
        return stamp is not None and args.start <= stamp < args.end

    rates = {}
    observed = defaultdict(set)
    raw_types, statuses = Counter(), Counter()
    metric_ids = set()
    metrics_by_tls = Counter()
    for stream, records in data.items():
        processed = 0
        for record_id, (row, kafka_time) in records.items():
            try:
                CHECK[stream](row)
            except (ValueError, TypeError, KeyError, OverflowError):
                diagnostics[stream]["invalid_schema"] += 1
                continue
            stamp = utc(row.get("produced_at_utc")) if stream == "raw" else kafka_time
            if stamp is None:
                diagnostics[stream]["missing_rate_clock"] += 1
            if not in_period(stamp):
                continue
            processed += 1
            if stream == "raw":
                raw_types[row["event_type"]] += 1
                if row["event_type"] == "intersection" and args.first_step <= row["simulation_step"] <= args.last_step:
                    observed[row["intersection_id"]].add(row["simulation_step"])
            elif stream == "metrics":
                metric_ids.add(record_id)
                metrics_by_tls[row["intersection_id"]] += 1
            else:
                statuses[row["status"]] += 1
        rates[stream] = {"records": processed, "records_per_wall_second": processed / elapsed}

    applied = []
    for row, _ in data["control"].values():
        if row.get("status") == "applied":
            at = utc(row.get("recorded_at_utc"))
            if at is None or in_period(at):
                applied.append(latency_sample(row, data["metrics"], intersections, args.max_latency_seconds))
    applied.sort(key=lambda entry: (entry.get("verified_applied_at_utc", ""), entry["event_id"]))
    measured = [event for event in applied if event["disposition"] == "measured"]
    confirmed = {event["metric_id"] for event in applied if event["disposition"] in ("measured", "suspect_elapsed")}
    expected = set(range(
        -(-args.first_step // args.sample_every_steps) * args.sample_every_steps,
        args.last_step + 1, args.sample_every_steps,
    ))
    if args.include_final_step:
        expected.add(args.last_step)
    ordered = sorted(expected)
    return {
        "schema_version": 1, "run_id": args.run_id, "control_mode": args.control_mode,
        "scenario_id": scenario, "seed": seed,
        "observation": {"from_utc": args.start.isoformat(), "to_utc": args.end.isoformat(), "wall_seconds": elapsed,
                        "first_step": args.first_step, "last_step": args.last_step,
                        "sample_every_steps": args.sample_every_steps, "include_final_step": args.include_final_step},
        "rates": rates, "raw_by_type": dict(raw_types), "control_by_status": dict(statuses),
        "non_applied_control_records": rates["control"]["records"] - statuses["applied"],
        "published_metric_ids_without_matched_verified_application": len(metric_ids - confirmed),
        "continuity": {tls: {**coverage(ordered, observed[tls]), "finalized_metric_records": metrics_by_tls[tls]}
                       for tls in intersections},
        "latency_s": {"max_accepted_earliest_elapsed_s": args.max_latency_seconds,
                      "from_earliest": summary([e["earliest_elapsed_s"] for e in measured]),
                      "from_newest": summary([e["newest_elapsed_s"] for e in measured]),
                      "by_disposition": dict(Counter(e["disposition"] for e in applied)), "events": applied},
        "diagnostics": {stream: dict(counts) for stream, counts in diagnostics.items()},
        "conflicting_record_ids": [{"stream": stream, "id": record_id} for stream, record_id in conflicts],
    }
