"""Validate and normalize WP12 and WP15 records for ClickHouse JSONEachRow."""

from datetime import datetime, timedelta, timezone
import hashlib
import json
import re
from uuid import UUID, uuid5

from services.controller.congestion import COUNTS, INDICATORS, identity_error, metadata_error, number

SIGNALS = "signal_observations"
METRICS = "intersection_metrics"
EVENTS = "control_events"
REJECTIONS = "ingestion_rejections"
MAX_PAYLOAD_BYTES = 256 * 1024
WINDOW = ("window_start_s", "window_end_s")
SOURCE_TIMES = ("first_produced_at_utc", "last_produced_at_utc")
STEPS = ("first_simulation_step", "last_simulation_step")
EVENT_STATUSES = {"proposed", "refreshed", "deferred", "declined", "expired", "applying", "applied", "failed", "finished"}


def utc(value):
    if type(value) is not str or "T" not in value:
        raise ValueError("expected an ISO 8601 UTC timestamp")
    result = datetime.fromisoformat(value)
    if result.utcoffset() != timedelta(0) or not 1900 <= result.year <= 2299:
        raise ValueError("timestamp outside UTC DateTime64 bounds")
    return result.strftime("%Y-%m-%d %H:%M:%S.%f")


def canonical_uuid(value):
    if type(value) is not str or str(UUID(value)) != value:
        raise ValueError("expected a canonical UUID")
    return value


def uint(value, width=64):
    if type(value) is not int or not 0 <= value < 2 ** width:
        raise ValueError(f"expected UInt{width}")
    return value


def nonnegative(value):
    if not number(value):
        raise ValueError("expected a finite nonnegative number")
    return value


def string(value):
    if type(value) is not str:
        raise ValueError("expected a string")
    value.encode("utf-8")
    return value


def optional(row, name, validate):
    value = row.get(name)
    if value is None:
        return None
    try:
        return validate(value)
    except ValueError as error:
        raise ValueError(f"{name}: {error}") from error


def common(row):
    if type(row.get("schema_version")) is not int or row["schema_version"] != 1:
        raise ValueError("unsupported schema_version")
    if type(row.get("seed")) is not int or not -(2 ** 63) <= row["seed"] < 2 ** 63:
        raise ValueError("seed must fit Int64")
    ids = {name: string(row[name]) for name in ("scenario_id", "control_mode")}
    if any(not v or any(c.isspace() for c in v) for v in ids.values()):
        raise ValueError("invalid scenario_id or control_mode")
    return dict(schema_version=1, run_id=canonical_uuid(row["run_id"]), seed=row["seed"], **ids)


def normalize_metric(row):
    if issue := identity_error(row) or metadata_error(row):
        raise ValueError(issue)
    metrics = {}
    for name in INDICATORS:
        value = row[name]
        nullable = name in ("mean_waiting_time_s", "mean_speed_mps")
        if nullable and row["vehicle_observation_count"] == 0:
            if value is not None:
                raise ValueError(f"{name}: empty samples require null")
        else:
            nonnegative(value)
        metrics[name] = value
    if metrics["mean_occupancy_pct"] > 100:
        raise ValueError("mean_occupancy_pct exceeds 100")
    return {**common(row), "metric_id": row["metric_id"], "intersection_id": row["intersection_id"],
            **{name: uint(row[name]) for name in (*WINDOW, *STEPS, *COUNTS)},
            **{name: utc(row[name]) for name in SOURCE_TIMES}, **metrics}


def normalize_event(row):
    result = common(row)
    sequence = uint(row["sequence"])
    event_id = canonical_uuid(row["event_id"])
    if not sequence or event_id != str(uuid5(UUID(result["run_id"]), f"control:{sequence}")):
        raise ValueError("event_id does not match run and sequence")
    status = string(row["status"])
    if status not in EVENT_STATUSES:
        raise ValueError("unknown control event status")
    result.update(event_id=event_id, sequence=sequence, status=status, reason=string(row["reason"]),
                  recorded_at_utc=utc(row["recorded_at_utc"]), simulation_time_s=nonnegative(row["simulation_time_s"]))
    fields = {
        string: ("intersection_id", "decision_id", "source_metric_id", "old_program", "new_program",
                 "signal_state", "detail"),
        uint: (*WINDOW, "eligible_metric_count"),
        utc: SOURCE_TIMES,
        canonical_uuid: ("proposal_id",),
        nonnegative: ("expires_at_simulation_s", "next_switch_s"),
    }
    for validate, names in fields.items():
        for name in names:
            result[name] = optional(row, name, validate)
    result["phase_index"] = optional(row, "phase_index", lambda value: uint(value, 32))
    if status == "applied":
        required = (*WINDOW, *SOURCE_TIMES, "decision_id", "source_metric_id", "proposal_id", "intersection_id",
                    "old_program", "new_program", "phase_index", "signal_state", "next_switch_s")
        if any(result[name] is None for name in required):
            raise ValueError("applied event is missing verified change fields")
        if not all(re.fullmatch(r"[0-9a-f]{64}", result[name]) for name in ("decision_id", "source_metric_id")):
            raise ValueError("applied event has invalid metric or decision ID")
        if not result["window_start_s"] < result["window_end_s"] <= result["simulation_time_s"]:
            raise ValueError("applied event has inconsistent simulation times")
    return result


def kafka_metadata(message):
    _, millis = message.timestamp()
    timestamp = None
    if millis is not None and millis >= 0:
        try:
            timestamp = datetime.fromtimestamp(millis / 1000, timezone.utc).isoformat(timespec="milliseconds")
            timestamp = utc(timestamp)
        except (OSError, OverflowError, ValueError):
            pass
    return dict(kafka_topic=message.topic(), kafka_partition=message.partition(), kafka_offset=message.offset(),
                kafka_timestamp_utc=timestamp)


def route_record(message, table):
    metadata = kafka_metadata(message)
    payload = message.value()
    try:
        if payload is None or len(payload) > MAX_PAYLOAD_BYTES:
            raise ValueError("null or oversized message value")
        row = json.loads(payload.decode("utf-8"))
        if not isinstance(row, dict):
            raise ValueError("expected a JSON object")
        if table == SIGNALS:
            # Only intersection snapshots carry a measured active program.
            if row.get("event_type") in ("vehicle", "lane", "simulation"):
                return None, None
            from services.producer.telemetry_schema import validate_record
            validate_record(row)
            return SIGNALS, dict(metadata, run_id=canonical_uuid(row["run_id"]),
                                 event_id=canonical_uuid(row["event_id"]), intersection_id=row["intersection_id"],
                                 program_id=row["program_id"], observed_at_utc=utc(row["produced_at_utc"]),
                                 simulation_step=uint(row["simulation_step"]))
        validated = {METRICS: normalize_metric, EVENTS: normalize_event}[table](row)
    except (ValueError, KeyError, TypeError, OverflowError, RecursionError) as error:
        # Error messages from field values may contain escaped control characters.
        reason = str(error).encode("utf-8", errors="backslashreplace").decode("utf-8")[:240]
        return REJECTIONS, {**metadata, "reason": reason,
                            "payload_bytes": len(payload) if payload is not None else 0,
                            "payload_sha256": hashlib.sha256(payload).hexdigest() if payload is not None else None}
    return table, {**metadata, **validated}
