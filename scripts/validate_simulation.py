"""Run preliminary fixed-time SUMO validation and summarize native outputs."""

import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
from itertools import accumulate
import json
from pathlib import Path
import re
import shutil
from statistics import mean
import subprocess
import sys
import tempfile
from xml.etree import ElementTree as ET

from generate_traffic_demand import ROOT, SCENARIO_IDS, dataset_path, load_settings, passenger_network, require
from validate_traffic_scenarios import read_dataset, validate_baseline, validate_configuration


QUEUE_PERIOD_SECONDS = 10


def xml_rows(path, tag):
    events = ET.iterparse(path, events=("start", "end"))
    _, root = next(events)
    for event, row in events:
        if event == "end" and row.tag == tag:
            yield row
            root.remove(row)


def run_sumo(sumo, config, directory):
    names = {
        "summary-output": "summary.xml", "statistic-output": "statistics.xml",
        "tripinfo-output": "tripinfo.xml", "vehroute-output": "routes.xml",
        "queue-output": "queue.xml", "fcd-output": "fcd.xml", "collision-output": "collisions.xml",
    }
    additional = ET.Element("additional")
    ET.SubElement(additional, "timedEvent", type="SaveTLSStates", dest=str(directory / "tls.xml"))
    observer = directory / "observe.add.xml"
    ET.ElementTree(additional).write(observer, encoding="utf-8", xml_declaration=True)
    command = [sumo, "-c", str(config), "+a", str(observer), "--route-steps", "0",
               "--xml-validation", "local", "--xml-validation.net", "local", "--xml-validation.routes", "local",
               "--collision.check-junctions", "true", "--no-step-log", "true", "--verbose", "true",
               "--tripinfo-output.write-unfinished", "true", "--vehroute-output.write-unfinished", "true",
               "--vehroute-output.exit-times", "true", "--vehroute-output.internal", "true",
               "--queue-output.period", str(QUEUE_PERIOD_SECONDS), "--fcd-output.attributes", "id,lane,speed,pos"]
    for option, filename in names.items():
        command.extend((f"--{option}", str(directory / filename)))
    result = subprocess.run(command, capture_output=True, text=True)
    log = result.stdout + result.stderr
    (directory / "sumo.log").write_text(log, encoding="utf-8")
    warnings = [line for line in log.splitlines() if line.lstrip().startswith("Warning:")]
    errors = [line for line in log.splitlines() if line.lstrip().startswith("Error:")]
    if result.returncode:
        errors.append(f"SUMO exited with code {result.returncode}")
    match = re.search(r"Simulation ended at time: (\d+(?:\.\d+)?)", log)
    return float(match[1]) if match else None, warnings, errors


def signal_trace(path, sim, signals):
    baseline = ET.parse(ROOT / sim["baseline_additional_file"]).getroot()
    cycles = {}
    for program in baseline.findall("tlLogic"):
        phases = list(program.findall("phase"))
        cycles[program.attrib["id"]] = (list(accumulate(float(p.attrib["duration"]) for p in phases)), phases)
    trace = {}
    mismatches = 0
    programs = set()
    for row in ET.parse(path).getroot().findall("tlsState"):
        tls, time = row.attrib["id"], float(row.attrib["time"])
        ends, phases = cycles[tls]
        index = bisect_right(ends, time % ends[-1])
        program = row.attrib["programID"]
        programs.add(program)
        if (program != signals["baseline_program"] or row.attrib["state"] != phases[index].attrib["state"]
                or int(row.attrib["phase"]) != index or (tls, time) in trace):
            mismatches += 1
        trace[tls, time] = row.attrib["state"]
    expected = {(tls, round(i * sim["step_seconds"], 6)) for tls in sim["intersection_ids"]
                for i in range(round(sim["duration_seconds"] / sim["step_seconds"]))}
    first = {tls: trace.get((tls, 0)) for tls in sim["intersection_ids"]}
    return trace, {"initial_states": first, "programs_observed": sorted(programs), "samples": len(trace),
                   "phase_or_program_mismatches": mismatches, "complete_coverage": trace.keys() == expected}


def network_details(network_path):
    net = ET.parse(network_path).getroot()
    lane_edges = {l.attrib["id"]: e.attrib["id"] for e in net.findall("edge") for l in e.findall("lane")}
    short_edges = {e.attrib["id"]: min(lengths) for e in net.findall("edge")
                   if (lengths := [float(l.attrib["length"]) for l in e.findall("lane")]) and min(lengths) <= 0.5}
    via_links, lane_movements = defaultdict(list), defaultdict(list)
    for link in net.findall("connection"):
        if "tl" not in link.attrib:
            continue
        tls, index = link.attrib["tl"], int(link.attrib["linkIndex"])
        movement = (link.attrib["from"], link.attrib["to"])
        via_links[lane_edges[link.attrib["via"]]].append((*movement, tls, index))
        lane_movements[f"{movement[0]}_{link.attrib['fromLane']}"].append((movement[1], tls, index))
    return lane_edges, short_edges, via_links, lane_movements


def measure_routes(path, scheduled, routes, via_links, short_edges, trace):
    observed = set()
    passages = defaultdict(dict)
    phase_counts = defaultdict(Counter)
    flow_passages = defaultdict(Counter)
    movements = defaultdict(Counter)
    shorts = Counter()
    disagreements = 0
    for vehicle in ET.parse(path).getroot().findall("vehicle"):
        vehicle_id = vehicle.attrib["id"]
        flow = scheduled[vehicle_id][0]
        trajectory = vehicle.find("route")
        edges = trajectory.attrib["edges"].split()
        times = [float(t) for t in trajectory.attrib["exitTimes"].split()]
        if (len(edges) != len(times) or [edge for edge in edges if not edge.startswith(":")] != routes[flow]
                or vehicle_id in observed):
            disagreements += 1
            continue
        observed.add(vehicle_id)
        for i, edge in enumerate(edges):
            if times[i] < 0:
                break
            if edge in short_edges:
                shorts[edge] += 1
            if edge not in via_links:
                continue
            next_road = next((part for part in edges[i + 1:] if not part.startswith(":")), None)
            for origin, destination, tls, index in via_links[edge]:
                if i == 0 or origin != edges[i - 1] or destination != next_road:
                    continue
                crossing = times[i - 1]
                state = trace.get((tls, crossing), "?" * (index + 1))[index]
                passages[vehicle_id][tls] = (crossing, destination)
                flow_passages[tls][flow] += 1
                phase_counts[tls][state] += 1
                # An internal edge can represent two parallel lanes with the same state.
                movements[tls][f"{origin} -> {destination}"] += 1
                break
            else:
                disagreements += 1
    summary = {
        "recorded_vehicles": len(observed), "route_disagreements": disagreements,
        "passages_by_tls_and_state": phase_counts, "passages_by_tls_and_flow": flow_passages,
        "movement_passages": movements,
        "short_edges_traversed": {edge: {"min_lane_length_m": short_edges[edge], "exits": count}
                                  for edge, count in sorted(shorts.items())},
    }
    return passages, summary


def observe_stops(path, passages, lane_movements, trace):
    observed = defaultdict(set)
    previous = {}
    longest = {"samples": 0}
    for row in xml_rows(path, "timestep"):
        time = float(row.attrib["time"])
        stopped = {}
        for vehicle in row:
            if float(vehicle.attrib["speed"]) > 0.1:
                continue
            vehicle_id = vehicle.attrib["id"]
            lane = vehicle.attrib["lane"]
            count = previous.get(vehicle_id, 0) + 1
            stopped[vehicle_id] = count
            if count > longest["samples"]:
                longest = {"samples": count, "vehicle_id": vehicle_id, "lane": lane, "last_sample_s": time}
            for destination, tls, index in lane_movements.get(lane, ()):
                passage = passages.get(vehicle_id, {}).get(tls)
                if passage and passage[1] == destination and time < passage[0] and trace[tls, time][index] == "r":
                    observed[tls].add(vehicle_id)
        previous = stopped
    return {tls: len(ids) for tls, ids in observed.items()}, longest


def trip_metrics(trips):
    return {
        "arrived_trips": len(trips),
        "mean_waiting_s": round(mean(float(t.attrib["waitingTime"]) for t in trips), 2) if trips else None,
        "mean_travel_s": round(mean(float(t.attrib["duration"]) for t in trips), 2) if trips else None,
        "mean_trip_speed_kmh": round(mean(float(t.attrib["routeLength"]) / float(t.attrib["duration"]) * 3.6
                                         for t in trips), 2) if trips else None,
        "stop_episodes": sum(int(t.attrib["waitingCount"]) for t in trips),
    }


def approach_edge_groups(routes, settings, via_links):
    first_movements = {(origin, destination) for links in via_links.values() for origin, destination, _, _ in links}
    main = {a for a, b in zip(routes["main_west"], routes["main_west"][1:]) if (a, b) in first_movements}
    side = set()
    for flow in settings["scenarios"]["side_road_surge"]["surge"]["flow_ids"]:
        path = routes[flow]
        stop = next(i for i, pair in enumerate(zip(path, path[1:])) if pair in first_movements)
        side.update(path[:stop + 1])
    return {"west_corridor": main, "target_side_roads": side}


def window_metrics(directory, scenario, settings, lane_edges, groups, arrived):
    event = settings["scenarios"][scenario]["surge"] or settings["scenarios"]["main_road_surge"]["surge"]
    boundaries = (0, event["begin_seconds"], event["end_seconds"], settings["duration_seconds"])
    queues = ET.parse(directory / "queue.xml").getroot().findall("data")
    result = {}
    for name, (begin, end) in zip(("before", "during", "after"), zip(boundaries, boundaries[1:])):
        samples = [q for q in queues if begin <= float(q.attrib["timestep"]) < end]
        cohorts = [trip for trip in arrived if begin <= float(trip.attrib["depart"]) < end]
        served = sum(begin <= float(trip.attrib["arrival"]) < end for trip in arrived)
        record = {"begin_s": begin, "end_s": end, "arrivals": served,
                  "arrivals_per_hour": round(served * 3600 / (end - begin), 2),
                  "completed_departure_cohort": trip_metrics(cohorts), "queue_samples": len(samples)}
        for group, monitored in groups.items():
            lengths = [sum(float(lane.attrib["queueing_length"]) for lane in sample.findall("lanes/lane")
                           if lane_edges[lane.attrib["id"]] in monitored) for sample in samples]
            record[f"{group}_queue_m"] = {
                "mean": round(mean(lengths), 2) if lengths else None, "peak": round(max(lengths), 2) if lengths else None,
            }
        result[name] = record
    return result


def analyze(directory, record, sim, signals, settings, scheduled, routes, network):
    steps = ET.parse(directory / "summary.xml").getroot().findall("step")
    final = steps[-1]
    statistics = ET.parse(directory / "statistics.xml").getroot()
    teleports = int(statistics.find("teleports").attrib["total"])
    collision_count = int(statistics.find("safety").attrib["collisions"])
    events = ET.parse(directory / "collisions.xml").getroot().findall("collision")
    trip_records = ET.parse(directory / "tripinfo.xml").getroot().findall("tripinfo")
    departed = [row for row in trip_records if float(row.attrib["depart"]) >= 0]
    arrived = [row for row in departed if float(row.attrib["arrival"]) >= 0 and not row.get("vaporized")]
    remain = [row for row in departed if float(row.attrib["arrival"]) < 0 and row.get("vaporized") in (None, "", "end")]
    record["vehicles"] = {
        "planned": len(scheduled), "departed": len(departed), "arrived": len(arrived),
        "remaining": int(final.attrib["running"]), "could_not_depart": len(scheduled) - len(departed),
        "teleports": teleports, "collision_events": len(events), "reported_collisions": collision_count,
        "completion_percent": round(100 * len(arrived) / len(scheduled), 2),
        "arrived_by_flow": dict(sorted(Counter(scheduled[t.attrib["id"]][0] for t in arrived).items())),
        "remaining_depart_range_s": [min(float(t.attrib["depart"]) for t in remain),
                                     max(float(t.attrib["depart"]) for t in remain)] if remain else [],
    }
    record["completed_trip_metrics"] = trip_metrics(arrived)
    lane_edges, short_edges, via_links, lane_movements = network
    trace, signal_metrics = signal_trace(directory / "tls.xml", sim, signals)
    signal_metrics["vehicles_inserted_at_zero"] = int(steps[0].attrib["inserted"])
    passages, movement_metrics = measure_routes(directory / "routes.xml", scheduled, routes, via_links, short_edges, trace)
    stops, longest = observe_stops(directory / "fcd.xml", passages, lane_movements, trace)
    movement_metrics["vehicles_seen_stopped_on_red_then_crossing"] = stops
    movement_metrics["longest_continuous_stop"] = longest
    record["signals"], record["movement"] = signal_metrics, movement_metrics
    groups = approach_edge_groups(routes, settings, via_links)
    record["queue_edges"] = {name: sorted(set(edges)) for name, edges in groups.items()}
    record["windows"] = window_metrics(directory, record["scenario"], settings, lane_edges, groups, arrived)

    counts_ok = (int(final.attrib["loaded"]) == len(scheduled) == len(departed) and int(final.attrib["inserted"]) == len(departed)
                 and int(final.attrib["arrived"]) == len(arrived) and len(arrived) + len(remain) == len(departed)
                 and int(final.attrib["running"]) == len(remain) and not int(final.attrib["discarded"]))
    tls_ok = (signal_metrics["complete_coverage"] and not signal_metrics["phase_or_program_mismatches"]
              and signal_metrics["programs_observed"] == [signals["baseline_program"]])
    coverage = set(movement_metrics["passages_by_tls_and_state"]) == set(sim["intersection_ids"])
    movements_ok = (coverage and set(stops) == set(sim["intersection_ids"])
                    and len(departed) == movement_metrics["recorded_vehicles"] and not movement_metrics["route_disagreements"]
                    and all(set(counts) <= {"G", "g", "y", "Y"}
                            for counts in movement_metrics["passages_by_tls_and_state"].values()))
    checks = {"full_duration": record["end_time_s"] == sim["duration_seconds"], "vehicle_accounting": counts_ok,
              "fixed_time_before_departure": tls_ok, "valid_routes_and_signal_response": movements_ok,
              "collision_and_teleport_free": not (teleports or collision_count or events)}
    record["checks"] = checks
    record["errors"].extend(f"Failed check: {name}" for name, passed in checks.items() if not passed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", choices=SCENARIO_IDS, help="Check this scenario only.")
    parser.add_argument("--seed", type=int, help="Use this configured seed (default: first seed).")
    parser.add_argument("--output", type=Path, help="Write the compact JSON summary to this file.")
    args = parser.parse_args()
    sim, signals, settings = load_settings()
    validate_baseline(sim, signals)
    seed = settings["random_seeds"][0] if args.seed is None else args.seed
    require(seed in settings["random_seeds"], f"Seed {seed} is not configured")
    sumo = shutil.which("sumo")
    require(sumo, "sumo is not on PATH")
    version = subprocess.check_output([sumo, "--version"], text=True).splitlines()[0]
    network_path = ROOT / sim["network_file"]
    lanes = passenger_network(network_path)
    network = network_details(network_path)
    results = []
    for scenario in (args.scenario,) if args.scenario else SCENARIO_IDS:
        cfg = dataset_path(settings, "sumo_config_pattern", scenario, seed)
        route = dataset_path(settings, "route_output_pattern", scenario, seed)
        record = {"scenario": scenario, "seed": seed, "sumo_version": version,
                  "duration_s": sim["duration_seconds"], "step_s": sim["step_seconds"], "control": signals["baseline_program"],
                  "warnings": [], "errors": []}
        try:
            validate_configuration(cfg, route, sim, seed)
            routes, scheduled = read_dataset(route, settings, lanes, sim["intersection_ids"])
            with tempfile.TemporaryDirectory(prefix="golcuk-wp06-") as folder:
                directory = Path(folder)
                record["end_time_s"], record["warnings"], record["errors"] = run_sumo(sumo, cfg, directory)
                if not record["errors"]:
                    analyze(directory, record, sim, signals, settings, scheduled, routes, network)
        except (KeyError, ValueError, OSError, ET.ParseError, IndexError) as error:
            record["errors"].append(str(error))
        record["status"] = "passed" if not record["errors"] else "failed"
        results.append(record)
        print(f"{scenario} seed {seed}: {record['status']} {record.get('vehicles', {})}")
        for message in record["warnings"] + record["errors"]:
            print(f"  {message}", file=sys.stderr)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps({"purpose": "preliminary_fixed_time_validation", "runs": results},
                                          ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return int(any(run["errors"] for run in results))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (KeyError, ValueError, OSError, ET.ParseError, subprocess.CalledProcessError) as error:
        sys.exit(f"Simulation validation failed: {error}")
