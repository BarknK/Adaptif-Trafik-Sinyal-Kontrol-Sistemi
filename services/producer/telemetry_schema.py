"""Version 1 of the local telemetry record contract."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
import json
import math
from uuid import UUID, uuid4, uuid5

SCHEMA_VERSION = 1
EXECUTION_STATUSES = ("running", "completed", "step_limit_reached")
GROUP_DIRECTIONS = {
    "d130": ("toward_yalova", "toward_izmit"),
    "side_road": ("from_north", "from_south"),
}

COMMON = {
    "schema_version": "count", "event_id": "uuid", "event_type": "id",
    "run_id": "uuid", "scenario_id": "id", "seed": "int", "control_mode": "id",
    "simulation_time_s": "nonnegative", "simulation_step": "count", "produced_at_utc": "utc",
}
TRAFFIC_METRICS = {
    "vehicle_count": "count", "halting_vehicle_count": "count",
    "mean_speed_mps": "nonnegative?", "mean_waiting_time_s": "nonnegative?",
    "occupancy_pct": "percent", "queue_length_estimate_m": "nonnegative",
}
APPROACH = {"approach_group": "id", "approach_direction": "id", "lane_count": "count", **TRAFFIC_METRICS}

PAYLOADS = {
    "vehicle": {
        "vehicle_id": "id", "vehicle_type_id": "id", "edge_id": "id", "lane_id": "id",
        "lane_position_m": "nonnegative", "speed_mps": "nonnegative", "acceleration_mps2": "number?",
        "waiting_time_s": "nonnegative", "accumulated_waiting_time_s": "nonnegative?",
        "distance_traveled_m": "nonnegative", "position_x_m": "number?", "position_y_m": "number?",
    },
    "lane": {
        "lane_id": "id", "intersection_id": "id", "edge_id": "id",
        "approach_group": "id", "approach_direction": "id", "lane_length_m": "positive",
        **TRAFFIC_METRICS,
    },
    "intersection": {
        "intersection_id": "id", "traffic_light_id": "id", "program_id": "id",
        "phase_index": "count", "signal_state": "id", "remaining_phase_duration_s": "nonnegative?",
        "lane_count": "count", **TRAFFIC_METRICS, "approaches": "approaches",
    },
    "simulation": {
        "active_vehicle_count": "count", "departed_since_sample": "count",
        "arrived_since_sample": "count", "cumulative_departed": "count",
        "cumulative_arrived": "count", "teleport_starts_since_sample": "count",
        "teleport_ends_since_sample": "count", "collisions_since_sample": "count",
        "execution_status": "id",
    },
}
EVENT_TYPES = tuple(PAYLOADS)


@dataclass(frozen=True)
class RunIdentity:
    scenario_id: str
    seed: int
    control_mode: str = "fixed_time"
    run_id: UUID = field(default_factory=uuid4)


def event_uuid(run_id: UUID, step: int, kind: str, payload: dict) -> UUID:
    if kind == "vehicle":
        entity = (payload["vehicle_id"],)
    elif kind == "lane":
        entity = (payload["intersection_id"], payload["lane_id"])
    elif kind == "intersection":
        entity = (payload["intersection_id"],)
    else:
        entity = ()
    key = json.dumps([step, kind, *entity], ensure_ascii=False, separators=(",", ":"))
    return uuid5(run_id, key)


def make_record(
    run: RunIdentity, kind: str, step: int, time_s: float, produced_at_utc: str, payload: dict
) -> dict:
    record = {
        "schema_version": SCHEMA_VERSION,
        "event_id": str(event_uuid(run.run_id, step, kind, payload)),
        "event_type": kind,
        "run_id": str(run.run_id),
        "scenario_id": run.scenario_id,
        "seed": run.seed,
        "control_mode": run.control_mode,
        "simulation_time_s": time_s,
        "simulation_step": step,
        "produced_at_utc": produced_at_utc,
        **payload,
    }
    validate_record(record)
    return record


def _valid_uuid(value: str) -> bool:
    try:
        return str(UUID(value)) == value
    except (ValueError, AttributeError, TypeError):
        return False


def _valid_utc(value: str) -> bool:
    if type(value) is not str or "T" not in value:
        return False
    try:
        return datetime.fromisoformat(value).utcoffset() == timedelta(0)
    except ValueError:
        return False


def _validate_fields(record: dict, contract: dict) -> None:
    missing = contract.keys() - record.keys()
    if missing:
        raise ValueError(f"Missing telemetry fields: {', '.join(sorted(missing))}")
    for name, rule in contract.items():
        value = record[name]
        if rule.endswith("?"):
            if value is None:
                continue
            rule = rule[:-1]
        if rule == "id":
            valid = type(value) is str and bool(value) and not any(c.isspace() for c in value)
        elif rule == "uuid":
            valid = _valid_uuid(value)
        elif rule == "utc":
            valid = _valid_utc(value)
        elif rule in ("int", "count"):
            valid = type(value) is int and (rule == "int" or value >= 0)
        elif rule == "approaches":
            valid = type(value) is list and all(type(row) is dict for row in value)
        else:
            valid = type(value) in (int, float) and math.isfinite(value)
            if valid and rule != "number":
                valid = (value > 0 if rule == "positive" else value >= 0)
                if rule == "percent":
                    valid = valid and value <= 100
        if not valid:
            raise ValueError(f"Invalid telemetry field {name}: {value!r}")


def _validate_traffic_metrics(row: dict) -> None:
    vehicles = row["vehicle_count"]
    if row["halting_vehicle_count"] > vehicles:
        raise ValueError("Halting vehicle count exceeds vehicle count")
    for name in ("mean_speed_mps", "mean_waiting_time_s"):
        if (row[name] is None) != (vehicles == 0):
            raise ValueError(f"{name} must be null exactly when the vehicle count is zero")
    if row["halting_vehicle_count"] == 0 and row["queue_length_estimate_m"] != 0:
        raise ValueError("Queue estimate must be zero without halting vehicles")


def _validate_approach(row: dict) -> None:
    directions = GROUP_DIRECTIONS.get(row["approach_group"], ())
    if row["approach_direction"] not in directions:
        raise ValueError("Invalid telemetry approach group or direction")


def validate_record(record: dict) -> None:
    _validate_fields(record, COMMON)
    kind = record["event_type"]
    if kind not in PAYLOADS or record["schema_version"] != SCHEMA_VERSION:
        raise ValueError("Unknown telemetry event type or schema version")
    _validate_fields(record, PAYLOADS[kind])
    if record.keys() != COMMON.keys() | PAYLOADS[kind].keys():
        raise ValueError("Unexpected telemetry fields")
    expected_id = event_uuid(UUID(record["run_id"]), record["simulation_step"], kind, record)
    if record["event_id"] != str(expected_id):
        raise ValueError("Event ID does not match its logical record")
    if kind in ("lane", "intersection"):
        _validate_traffic_metrics(record)
    if kind == "lane":
        _validate_approach(record)
    elif kind == "intersection":
        approaches = record["approaches"]
        for approach in approaches:
            _validate_fields(approach, APPROACH)
            if approach.keys() != APPROACH.keys():
                raise ValueError("Unexpected approach fields")
            _validate_approach(approach)
            _validate_traffic_metrics(approach)
        identities = {(row["approach_group"], row["approach_direction"]) for row in approaches}
        if len(identities) != len(approaches):
            raise ValueError("Duplicate approach in intersection record")
        for name in ("lane_count", "vehicle_count", "halting_vehicle_count"):
            if sum(row[name] for row in approaches) != record[name]:
                raise ValueError(f"Intersection and approach {name} values disagree")
    elif kind == "simulation":
        if record["execution_status"] not in EXECUTION_STATUSES:
            raise ValueError("Unknown simulation execution status")
        for counter in ("departed", "arrived"):
            if record[f"{counter}_since_sample"] > record[f"cumulative_{counter}"]:
                raise ValueError(f"Sample {counter} count exceeds cumulative count")
