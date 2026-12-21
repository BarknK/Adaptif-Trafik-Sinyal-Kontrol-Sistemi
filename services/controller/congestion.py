"""Pure WP13 classification for finalized WP12 metrics."""

from copy import deepcopy
from datetime import datetime, timedelta
import hashlib
import json
import math
from uuid import UUID

INDICATORS = ("mean_queue_length_m", "mean_waiting_time_s", "mean_speed_mps", "mean_occupancy_pct")
IDENTITY = ("run_id", "scenario_id", "seed", "control_mode", "intersection_id", "window_start_s", "window_end_s")
COUNTS = ("sample_count", "populated_sample_count", "vehicle_observation_count")
SOURCE_TIMES = ("first_produced_at_utc", "last_produced_at_utc")
LEVELS = ("low", "medium", "high")
SPEED = "mean_speed_mps"
WAIT = "mean_waiting_time_s"
QUEUE = "mean_queue_length_m"


def number(value):
    try:
        return type(value) in (int, float) and value >= 0 and math.isfinite(value)
    except OverflowError:
        return False


def load_policy(config):
    """Return a validated copy of the policy in the project configuration."""
    control = config["control"]
    if control["congestion_levels"] != list(LEVELS):
        raise ValueError("congestion_levels must be low, medium, high in order")
    policy = control["thresholds"]
    if not isinstance(policy, dict) or policy.keys() != {"min_samples", *INDICATORS}:
        raise ValueError("thresholds requires min_samples and all four indicator names")
    minimum = policy["min_samples"]
    if type(minimum) is not int or minimum < 1:
        raise ValueError("min_samples must be a positive integer")
    result = {"min_samples": minimum}
    for name in INDICATORS:
        limits = policy[name]
        if not isinstance(limits, dict) or limits.keys() != {"medium", "high"}:
            raise ValueError(f"{name} thresholds require medium and high")
        medium, high = limits["medium"], limits["high"]
        if not number(medium) or not number(high):
            raise ValueError(f"{name} thresholds must be finite nonnegative numbers")
        if not (high < medium if name == SPEED else medium < high):
            raise ValueError(f"{name} thresholds are out of order")
        if name == "mean_occupancy_pct" and high > 100:
            raise ValueError("occupancy thresholds must be in 0..100 percent")
        result[name] = {"medium": medium, "high": high}
    return result


def severity(name, value, limits):
    for level in ("high", "medium"):
        if name == SPEED:
            if value <= limits[level]:
                return level
        elif value >= limits[level]:
            return level
    return "low"


def identity_error(row):
    if type(row.get("schema_version")) is not int or row["schema_version"] != 1:
        return "unsupported_metric_schema"
    run_id = row.get("run_id")
    try:
        if str(UUID(run_id)) != run_id:
            return "invalid_run_id"
    except (ValueError, TypeError, AttributeError):
        return "invalid_run_id"
    for field in ("scenario_id", "control_mode", "intersection_id"):
        value = row.get(field)
        if not isinstance(value, str) or not value or any(c.isspace() for c in value):
            return f"invalid_{field}"
    if any(type(row.get(name)) is not int for name in ("seed", "window_start_s", "window_end_s")):
        return "invalid_seed_or_window_bounds"
    start, end = row["window_start_s"], row["window_end_s"]
    if not 0 <= start < end or start % (end - start):
        return "invalid_window_bounds"
    identity = {"schema_version": 1, **{field: row[field] for field in IDENTITY}}
    try:
        data = json.dumps(identity, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    except UnicodeError:
        return "invalid_metric_identity_encoding"
    if row.get("metric_id") != hashlib.sha256(data).hexdigest():
        return "invalid_metric_id"
    return None


def summary_error(row):
    if any(type(row.get(field)) is not int or row[field] < 0 for field in COUNTS):
        return "invalid_sample_metadata"
    if not (0 <= row["populated_sample_count"] <= row["sample_count"]
            and row["populated_sample_count"] <= row["vehicle_observation_count"]
            and bool(row["populated_sample_count"]) == bool(row["vehicle_observation_count"])):
        return "inconsistent_sample_counts"
    try:
        first, last = (datetime.fromisoformat(row.get(name)) for name in SOURCE_TIMES)
    except (ValueError, TypeError):
        return "invalid_source_times"
    if first.utcoffset() != timedelta(0) or last.utcoffset() != timedelta(0) or first > last:
        return "invalid_source_times"
    return None


def metadata_error(row):
    issue = summary_error(row)
    if issue:
        return issue
    steps = ("first_simulation_step", "last_simulation_step")
    if any(type(row.get(field)) is not int or row[field] < 0 for field in steps):
        return "invalid_sample_metadata"
    step_span = row["last_simulation_step"] - row["first_simulation_step"] + 1
    if not 1 <= row["sample_count"] <= step_span:
        return "invalid_sample_extent"
    return None


def classify_window(record, policy):
    """Classify one metric using a policy returned by load_policy()."""
    row = record if isinstance(record, dict) else {}
    output = {"schema_version": 1, "source_metric_id": safe_scalar(row.get("metric_id")),
              **{name: safe_scalar(row.get(name)) for name in (*IDENTITY, *COUNTS, *SOURCE_TIMES)},
              "indicators": observed_indicators(row), "congestion_level": None, "disposition": "invalid",
              "reason": {}, "policy": deepcopy(policy)}
    issue = (identity_error(row) or metadata_error(row)) if isinstance(record, dict) else "invalid_metric_object"
    if issue:
        output["reason"] = {"code": issue}
        return output

    output.update(evaluate_indicators(row, policy))
    return output


def observed_indicators(row):
    return {name: row.get(name) if number(row.get(name)) else None for name in INDICATORS}


def evaluate_indicators(row, policy):
    """Evaluate indicator evidence after validating the window summary."""
    indicators = observed_indicators(row)
    output = {"congestion_level": None, "disposition": "invalid"}
    empty = row["vehicle_observation_count"] == 0
    missing = []
    invalid = []
    for name, observed in indicators.items():
        if empty and name in (SPEED, WAIT):
            if name not in row:
                missing.append(name)
            elif row[name] is not None:
                invalid.append(name)
        elif row.get(name) is None:
            missing.append(name)
        elif observed is None or (name == "mean_occupancy_pct" and observed > 100):
            invalid.append(name)
        elif empty and name == QUEUE and observed != 0:
            invalid.append(name)
    if invalid:
        output["reason"] = {"code": "invalid_indicators", "fields": invalid}
    elif missing:
        output.update(disposition="insufficient_data", reason={"code": "missing_indicators", "fields": missing})
    elif row["sample_count"] < policy["min_samples"]:
        output.update(disposition="insufficient_data", reason={"code": "too_few_samples"})
    else:
        levels = {name: severity(name, value, policy[name])
                  for name, value in indicators.items() if value is not None}
        high_count = list(levels.values()).count("high")
        level = "high" if high_count >= 2 else ("medium" if any(v != "low" for v in levels.values()) else "low")
        output.update(disposition="classified", congestion_level=level,
                      reason={"code": "threshold_vote", "empty_window": empty, "indicator_levels": levels})
    return output


def safe_scalar(value):
    """Retain scalar diagnostic metadata from invalid records without emitting invalid JSON."""
    return value if type(value) in (str, int) else None
