"""Validate and summarize a single WP22 case from native SUMO and Kafka evidence."""

from collections import Counter, defaultdict
from math import isfinite
from pathlib import Path
from scripts.wp21_trace_audit import audit_phases
from services.streaming.read_telemetry import load_project_settings
from statistics import mean
from types import SimpleNamespace
from xml.etree import ElementTree as ET

from experiments.measurement import CHECK, IDS, measure
from scripts.wp21_checks import TLS, check, check_windows, jsonl

SAMPLE = 5
WINDOW = 10
LATENESS = 5


def expected_window_ends(steps):
    return set(range(WINDOW, steps - LATENESS + 1, WINDOW))


def summarize_trips(directory, steps):
    summary = ET.parse(directory / "summary.xml").getroot().findall("step")
    check(len(summary) == steps and all(float(row.get("time")) == index for index, row in enumerate(summary)),
          "SUMO summary does not cover every requested step")
    last = summary[-1]
    rows = ET.parse(directory / "trips.xml").getroot().findall("tripinfo")
    check(len({row.get("id") for row in rows}) == len(rows), "tripinfo has duplicate vehicles")
    arrived, running, undeparted, removed = [], [], [], []
    for row in rows:
        if float(row.get("depart")) < 0:
            undeparted.append(row)
        elif row.get("vaporized") in ("", "end") and float(row.get("arrival")) < 0:
            running.append(row)
        elif row.get("vaporized") or float(row.get("arrival")) < 0:
            removed.append(row)
        else:
            arrived.append(row)
    # SUMO 1.26 summary counts removed vehicles in ended minus discarded.
    check(len(arrived) + len(removed) == int(last.get("arrived")),
          "tripinfo and SUMO summary disagree on exits after departure")
    check(len(running) == int(last.get("running")), "tripinfo and SUMO summary disagree on running vehicles")
    check(len(arrived) + len(running) + len(removed) == int(last.get("inserted")),
          "tripinfo and SUMO summary disagree on departures")

    def observed(row, key):
        value = float(row.get(key))
        check(isfinite(value) and value >= 0, f"invalid tripinfo value: {key}")
        return value

    def average(key):
        return mean(observed(row, key) for row in arrived) if arrived else None

    observed_speeds = [observed(row, "routeLength") / observed(row, "duration") for row in arrived
                       if observed(row, "duration") > 0]
    return {
        "arrived": len(arrived), "running_at_end": len(running), "undeparted_in_tripinfo": len(undeparted),
        "pending_insertion_at_end": int(last.get("waiting")), "removed_after_departure": len(removed),
        "discarded_at_end": int(last.get("discarded")), "departed": int(last.get("inserted")),
        "network_arrivals_per_sim_hour": len(arrived) * 3600 / steps,
        "mean_arrived_trip_time_s": average("duration"), "mean_arrived_waiting_time_s": average("waitingTime"),
        "mean_arrived_stops": average("waitingCount"),
        "mean_arrived_trip_speed_mps": mean(observed_speeds) if observed_speeds else None,
        "arrived_trips_with_speed": len(observed_speeds), "teleports": int(last.get("teleports")),
        "collisions": int(last.get("collisions")),
    }


def unique_capture(snapshot, case):
    values = {stream: {} for stream in IDS}
    for envelope in snapshot:
        stream = envelope["stream"]
        row = envelope["record"]
        check(isinstance(row, dict), "unparseable Kafka record")
        context = tuple(row.get(key) for key in ("run_id", "scenario_id", "seed", "control_mode"))
        check(context == (case["run_id"], case["scenario"], case["seed"], case["mode"]), "foreign Kafka data")
        CHECK[stream](row)
        record_id = row[IDS[stream]]
        check(values[stream].get(record_id, row) == row, f"conflicting {stream} ID")
        values[stream][record_id] = row
    return values


def verify_application_phases(events, directory):
    traces = defaultdict(list)
    rows = jsonl(directory / "phases.jsonl")
    audit_phases(rows, Path(load_project_settings()["control"]["signal_plans"]["file"]))
    check(sum(r["kind"] == "applied" for r in rows) == sum(e["status"] == "applied" for e in events),
          "phase trace and applied count differ")
    for row in rows:
        traces[row["intersection_id"]].append(row)
    for tls in TLS:
        initial = traces[tls][0]
        check(initial["kind"] == "initial" and initial["phase_index"] == 0 and initial["program_id"] == "fixed_normal",
              f"unexpected initial phase at {tls}")
    for event in events:
        if event["status"] != "applied":
            continue
        samples = traces[event["intersection_id"]]
        matches = [i for i, row in enumerate(samples) if row["kind"] == "applied"
                   and row["simulation_time_s"] == event["simulation_time_s"]]
        check(len(matches) == 1 and matches[0] >= 3, "applied event lacks matching phase trace")
        i = matches[0]
        yellow, red, green, after = samples[i - 3:i + 1]
        check("y" in yellow["state"] and set(red["state"]) == {"r"}
              and red["simulation_time_s"] - yellow["simulation_time_s"] == 4
              and green["simulation_time_s"] - red["simulation_time_s"] == 3
              and green["phase_index"] == after["phase_index"] == 0
              and after["state"] == green["state"] == event["signal_state"]
              and after["next_switch_s"] == event["next_switch_s"] and after["program_id"] == event["new_program"],
              "changed program did not preserve four seconds yellow and three seconds all-red")


def validate_case(snapshot, case, directory, start, end, steps):
    data = unique_capture(snapshot, case)
    raw, windows, control = data["raw"].values(), data["metrics"].values(), data["control"].values()
    intersections = defaultdict(list)
    for row in raw:
        if row["event_type"] == "intersection":
            intersections[row["intersection_id"]].append(row)
    check(set(intersections) == set(TLS), "intersection telemetry set differs")
    for tls, samples in intersections.items():
        check(sorted(row["simulation_step"] for row in samples) == list(range(SAMPLE, steps + 1, SAMPLE)),
              f"missing or extra raw samples for {tls}")
    expected = {(tls, end) for tls in TLS for end in expected_window_ends(steps)}
    check(len(windows) == len(expected) and {(r["intersection_id"], r["window_end_s"]) for r in windows} == expected,
          "finalized window coverage differs from the expected watermark")
    check_windows(raw, windows)

    if case["mode"] == "fixed_time":
        check(not control and all(r["program_id"] == "fixed_normal" for rows in intersections.values() for r in rows),
              "fixed run had control events or changed program")
        local = jsonl(directory / "raw-local.jsonl")
        check(len(local) == len(data["raw"]) and {r["event_id"]: r for r in local} == data["raw"],
              "baseline local/Kafka observations differ")
        eligible = None
    else:
        local = jsonl(directory / "control.jsonl")
        check(len(local) == len(data["control"]) and {r["event_id"]: r for r in local} == data["control"],
              "adaptive audit differs from Kafka")
        final = [r for r in control if r["status"] == "finished"]
        check(len(final) == 1 and final[0]["simulation_time_s"] == steps, "adaptive run lacks full finish audit")
        eligible = final[0]["eligible_metric_count"]
        check(eligible > 0 and not any(r["status"] == "failed" for r in control), "adaptive controller failed or had no live input")
        verify_application_phases(control, directory)

    arguments = SimpleNamespace(run_id=case["run_id"], control_mode=case["mode"], start=start, end=end,
                                first_step=1, last_step=steps, sample_every_steps=SAMPLE, include_final_step=False,
                                max_latency_seconds=120)
    pipeline = measure(snapshot, arguments, TLS)
    check(all(pipeline["rates"][kind]["records"] == len(records) for kind, records in data.items()),
          "WP19 timing interval does not cover all unique records")
    check(all(row["coverage_fraction"] == 1 for row in pipeline["continuity"].values()), "WP19 continuity incomplete")
    check(all(row["disposition"] in ("measured", "suspect_elapsed") for row in pipeline["latency_s"]["events"]),
          "applied control event has invalid timing provenance")

    def intersection_measurements(rows):
        count = sum(r["vehicle_count"] for r in rows)

        def weighted(field):
            return sum(r[field] * r["vehicle_count"] for r in rows if r["vehicle_count"]) / count if count else None

        return {"samples": len(rows), "mean_queue_m": mean(r["queue_length_estimate_m"] for r in rows),
                "peak_queue_m": max(r["queue_length_estimate_m"] for r in rows),
                "vehicle_observations": count, "mean_waiting_s": weighted("mean_waiting_time_s"),
                "mean_speed_mps": weighted("mean_speed_mps")}

    return {
        "traffic": summarize_trips(directory, steps),
        "intersections": {tls: intersection_measurements(rows) for tls, rows in intersections.items()},
        "pipeline": pipeline, "eligible_live_metrics": eligible,
        "controller_reasons": dict(Counter(r["reason"] for r in control)),
    }
