"""Recheck the WP21 match and the observed SUMO phase clock from saved evidence."""

import argparse
from collections import defaultdict
import json
from pathlib import Path
from xml.etree import ElementTree as ET

from scripts.wp21_checks import MODES, TLS, check, jsonl, pair


def audit_phases(traces, catalog_file, tls_ids=TLS, baseline="fixed_normal"):
    catalog = {
        (logic.get("id"), logic.get("programID")): [
            (phase.get("state"), float(phase.get("duration"))) for phase in logic.findall("phase")
        ]
        for logic in ET.parse(catalog_file).findall("tlLogic")
        if logic.get("id") in tls_ids
    }
    by_tls = defaultdict(list)
    for trace in traces:
        by_tls[trace["intersection_id"]].append(trace)
    check(set(by_tls) == set(tls_ids), "unexpected phase trace intersections")
    results = {}
    for tls in tls_ids:
        previous = None
        greens = []
        phases = set()
        for row in by_tls[tls]:
            stage = row["kind"]
            moment = row["simulation_time_s"]
            program = row["program_id"]
            index = row["phase_index"]
            schedule = catalog[tls, program]
            check(0 <= index < len(schedule), f"{tls}: invalid phase index")
            state, duration = schedule[index]
            check(row["state"] == state, f"{tls}: state differs from the verified plan")
            # Under SUMO 1.26/one-second TraCI steps the natural switch is read one step after its boundary.
            boundary = moment if stage == "initial" else moment - 1
            check(row["next_switch_s"] - boundary == duration, f"{tls}: incorrect scheduled phase duration")
            if previous is None:
                check((stage, moment, program, index) == ("initial", 0, baseline, 0),
                      f"{tls}: unexpected initial phase")
            elif stage == "applied":
                check(previous["kind"] == "phase" and moment == previous["simulation_time_s"]
                      and index == previous["phase_index"] == 0 and state == previous["state"]
                      and program != previous["program_id"], f"{tls}: application outside the safe boundary")
            else:
                check(stage == "phase" and moment == previous["next_switch_s"] + 1
                      and index == (previous["phase_index"] + 1) % len(schedule)
                      and program == previous["program_id"], f"{tls}: skipped phase or phase clock mismatch")

            if "G" in state:
                check(duration >= 10, f"{tls}: scheduled green shorter than ten seconds")
                greens.append(duration)
                phases.add(index)
            previous = row
        required = {i for i, (state, _) in enumerate(catalog[tls, baseline]) if "G" in state}
        check(phases == required, f"{tls}: a configured green phase was not observed")
        results[tls] = dict(observed_green_phases=sorted(phases), scheduled_green_min_s=min(greens),
                            scheduled_green_max_s=max(greens), trace_rows=len(by_tls[tls]))
    return results


def approach_waiting(snapshot):
    """Summarize observed nonempty approach snapshots without inferring vehicle trip waiting."""
    groups = defaultdict(list)
    for envelope in snapshot:
        row = envelope["record"]
        if envelope["stream"] != "raw" or row["event_type"] != "intersection":
            continue
        for approach in row["approaches"]:
            value = approach["mean_waiting_time_s"]
            if value is not None:
                key = (row["control_mode"], row["intersection_id"], approach["approach_group"])
                groups[key].append(value)
    return [
        dict(mode=mode, intersection_id=tls, approach_group=group, samples=len(values),
             mean_of_snapshot_means_s=sum(values) / len(values), max_snapshot_mean_s=max(values))
        for (mode, tls, group), values in sorted(groups.items())
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    matrix = json.loads((args.directory / "matrix.json").read_text(encoding="utf-8"))
    recorded = next(row["evidence"] for row in matrix if row["test"] == "matched_pair" and row["status"] == "PASS")
    snapshot = jsonl(args.directory / "source.jsonl")
    actual = pair(snapshot, recorded["run_ids"], args.directory)
    for field in ("raw_counts", "metric_counts", "control_by_status"):
        check(actual[field] == recorded[field], f"matrix does not match {field}")
    def ids(items):
        return {item["event_id"]: item for item in items}
    check(ids(actual["applied"]) == ids(recorded["applied"]), "matrix applications differ from evidence")
    check(set(recorded["run_ids"]) == set(MODES), "incorrect modes in the matrix")
    result = dict(phase_timing=audit_phases(jsonl(args.directory / "phases.jsonl"),
                                          Path("simulation/network/traffic-lights.add.xml")),
                  waiting=approach_waiting(snapshot))
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
