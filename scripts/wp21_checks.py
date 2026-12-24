"""Independent assertions for the standalone WP21 pair."""

from collections import Counter, defaultdict
from datetime import datetime
import json
from math import isclose

from infrastructure.clickhouse.records import normalize_event, normalize_metric
from services.producer.telemetry_schema import validate_record

TLS = ("1625834504", "5553356464", "donanma_joined")
MODES = ("fixed_time", "adaptive")
WINDOW_ENDS = range(10, 141, 10)


def check(condition, description):
    if not condition:
        raise ValueError(description)


def jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]



def check_windows(records, windows):
    observations = defaultdict(list)
    for row in records:
        if row["event_type"] == "intersection":
            observations[row["intersection_id"]].append(row)
    for window in windows:
        rows = [row for row in observations[window["intersection_id"]]
                if window["window_start_s"] <= row["simulation_time_s"] < window["window_end_s"]]
        check(bool(rows) and len(rows) == window["sample_count"], "unexpected missing window samples")
        timestamps = [datetime.fromisoformat(row["produced_at_utc"]) for row in rows]
        check(datetime.fromisoformat(window["first_produced_at_utc"]) == min(timestamps)
              and datetime.fromisoformat(window["last_produced_at_utc"]) == max(timestamps),
              "window timestamps differ from raw samples")
        size = sum(row["vehicle_count"] for row in rows)
        check(size == window["vehicle_observation_count"], "window observation count differs")
        for field, source in (("mean_queue_length_m", "queue_length_estimate_m"),
                              ("mean_occupancy_pct", "occupancy_pct")):
            check(isclose(window[field], sum(row[source] for row in rows) / len(rows), abs_tol=1e-9),
                  f"{field} differs from raw observations")
        for field in ("mean_waiting_time_s", "mean_speed_mps"):
            available = [row for row in rows if row["vehicle_count"]]
            if size:
                expected = sum(row[field] * row["vehicle_count"] for row in available) / size
                check(isclose(window[field], expected, abs_tol=1e-9), f"{field} weighted mean differs")
            else:
                check(window[field] is None, f"{field} should be null")

def pair(snapshot, run_ids, directory):
    raw = defaultdict(dict)
    metrics = defaultdict(dict)
    control = {}
    for envelope in snapshot:
        row = envelope["record"]
        check(isinstance(row, dict) and row.get("run_id") in run_ids.values(), "unexpected run in isolated Kafka")
        mode = row["control_mode"]
        check(mode in MODES and row["run_id"] == run_ids[mode], "mode/UUID isolation failed")
        check((row["scenario_id"], row["seed"]) == ("normal", 42), "scenario/seed drift")
        stream = envelope["stream"]
        if stream == "raw":
            validate_record(row)
            check(raw[mode].get(row["event_id"], row) == row, "conflicting raw ID in original run")
            raw[mode][row["event_id"]] = row
        elif stream == "metrics":
            normalize_metric(row)
            check(metrics[mode].get(row["metric_id"], row) == row, "conflicting metric ID in original run")
            metrics[mode][row["metric_id"]] = row
        elif stream == "control":
            normalize_event(row)
            check(mode == "adaptive" and control.get(row["event_id"], row) == row, "unexpected or conflicting control event")
            control[row["event_id"]] = row
    for mode in MODES:
        expected_windows = {(tls, end - 10, end) for tls in TLS for end in WINDOW_ENDS}
        actual_windows = {(row["intersection_id"], row["window_start_s"], row["window_end_s"])
                          for row in metrics[mode].values()}
        check(len(metrics[mode]) == len(expected_windows) and actual_windows == expected_windows,
              f"missing or unexpected Spark windows in {mode}")
        check_windows(raw[mode].values(), metrics[mode].values())
        for tls in TLS:
            steps = {row["simulation_step"] for row in raw[mode].values()
                     if row["event_type"] == "intersection" and row["intersection_id"] == tls}
            check(steps == set(range(5, 146, 5)), f"intersection sample gaps in {mode}/{tls}")
    baseline = list(raw["fixed_time"].values())
    check({row["program_id"] for row in baseline if row["event_type"] == "intersection"} == {"fixed_normal"},
          "baseline program changed")
    check(baseline and {x["event_id"]: x for x in jsonl(directory / "baseline.jsonl")} == raw["fixed_time"],
          "fixed Kafka stream differs from JSONL")
    check({x["event_id"]: x for x in jsonl(directory / "control.jsonl")} == control, "control Kafka/local mismatch")
    applied = [row for row in control.values() if row["status"] == "applied"]
    check(bool(applied), "no real adaptive program was applied")
    traces = defaultdict(list)
    for trace in jsonl(directory / "phases.jsonl"):
        traces[trace["intersection_id"]].append(trace)
    for event in applied:
        tls = event["intersection_id"]
        metric = metrics["adaptive"].get(event["source_metric_id"])
        fields = ("run_id", "intersection_id", "window_start_s", "window_end_s",
                  "first_produced_at_utc", "last_produced_at_utc")
        check(metric is not None and all(metric[x] == event[x] for x in fields), "unmatched applied provenance")
        check(event["simulation_time_s"] >= metric["window_end_s"], "application before window end")
        check(datetime.fromisoformat(event["recorded_at_utc"]) >=
              datetime.fromisoformat(metric["last_produced_at_utc"]), "applied wall clock precedes source")
        samples = traces[tls]
        index = next(i for i, row in enumerate(samples) if row["kind"] == "applied"
                     and row["simulation_time_s"] == event["simulation_time_s"])
        check(index >= 3, "missing clearance trace")
        yellow, red, green, after = samples[index - 3:index + 1]
        check("y" in yellow["state"] and set(red["state"]) == {"r"} and green["phase_index"] == after["phase_index"] == 0,
              "clearance rows are not yellow, all-red, and green phase zero")
        check(red["simulation_time_s"] - yellow["simulation_time_s"] == 4
              and green["simulation_time_s"] - red["simulation_time_s"] == 3,
              "shortened mandatory clearance")
        check(after["state"] == green["state"] == event["signal_state"]
              and after["program_id"] == event["new_program"]
              and after["next_switch_s"] == event["next_switch_s"], "effective program readback mismatch")
    return {"raw_counts": {m: len(raw[m]) for m in MODES},
            "metric_counts": {m: len(metrics[m]) for m in MODES},
            "control_by_status": dict(Counter(x["status"] for x in control.values())),
            "applied": [{"event_id": e["event_id"], "metric_id": e["source_metric_id"], "tls": e["intersection_id"],
                         "time_s": e["simulation_time_s"], "program": e["new_program"]} for e in applied]}
