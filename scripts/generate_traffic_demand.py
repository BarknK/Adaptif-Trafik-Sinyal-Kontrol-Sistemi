"""Generate matched SUMO demand datasets for the Gölcük corridor."""

import argparse
from collections import defaultdict
from decimal import Decimal
import json
from math import isfinite
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile
from xml.etree import ElementTree as ET

from validate_sumo_network import ROOT, allows, check_connections, require


SCENARIO_IDS = ("normal", "main_road_surge", "side_road_surge")
TICKS_PER_SECOND = 100


def load_settings():
    project = json.loads((ROOT / "config/project.json").read_text(encoding="utf-8"))
    sim = project["simulation"]
    signals = project["control"]["signal_plans"]
    settings = json.loads((ROOT / sim["scenario_config"]).read_text(encoding="utf-8"))
    for key in ("duration_seconds", "step_seconds", "random_seeds", "route_output_pattern", "sumo_config_pattern"):
        require(sim[key] == settings[key], f"{key} differs between project and scenario settings")
    require(tuple(settings["scenarios"]) == tuple(sim["scenario_ids"]) == SCENARIO_IDS,
            "Expected normal, main_road_surge and side_road_surge")
    seeds = settings["random_seeds"]
    require(all(type(seed) is int and 0 <= seed < 2**31 for seed in seeds)
            and len(seeds) == len(set(seeds)) >= 3, "Expected at least three distinct SUMO integer seeds")

    interval = settings["demand_interval_seconds"]
    end = settings["departure_end_seconds"]
    duration = settings["duration_seconds"]
    step = settings["step_seconds"]
    require(type(interval) is int and interval > 0 and type(end) is int and end % interval == 0
            and type(duration) is int and 0 < end < duration, "Invalid demand or simulation interval")
    require(isfinite(step) and step > 0, "Simulation step must be positive and finite")
    require(settings["vehicle_type"]["vClass"] == "passenger", "Demand must use the passenger vehicle class")
    flows = settings["flows"]
    require(flows and all(isfinite(flow["normal_vehicles_per_hour"]) and flow["normal_vehicles_per_hour"] > 0
                          for flow in flows.values()), "Every OD flow needs a positive finite demand rate")
    require(settings["scenarios"]["normal"]["surge"] is None, "Normal demand must have no surge")
    for name in SCENARIO_IDS[1:]:
        surge = settings["scenarios"][name]["surge"]
        begin, stop = surge["begin_seconds"], surge["end_seconds"]
        require(type(begin) is int and type(stop) is int and 0 < begin < stop < end
                and begin % interval == stop % interval == 0, f"{name}: surge must align with demand intervals")
        flow_ids = surge["flow_ids"]
        require(flow_ids and len(flow_ids) == len(set(flow_ids)) and set(flow_ids) <= flows.keys(),
                f"{name}: invalid surge flow ids")
        require(isfinite(surge["multiplier"]) and surge["multiplier"] > 1, f"{name}: multiplier must exceed one")

    for key, directory in (("route_output_pattern", "routes"), ("sumo_config_pattern", "scenarios")):
        paths = {dataset_path(settings, key, scenario, seed) for scenario in SCENARIO_IDS for seed in seeds}
        require(len(paths) == len(SCENARIO_IDS) * len(seeds)
                and all(path.parent == ROOT / "simulation" / directory for path in paths),
                f"{key}: output paths must be distinct and inside simulation/{directory}")
    return sim, signals, settings


def dataset_path(settings, key, scenario, seed):
    return ROOT / settings[key].format(scenario=scenario, seed=seed)


def passenger_network(path):
    network = ET.parse(path).getroot()
    edges = {edge.attrib["id"]: edge for edge in network.findall("edge")}
    lanes = {(edge_id, lane.attrib["index"]): lane for edge_id, edge in edges.items() for lane in edge.findall("lane")}
    junctions = {junction.attrib["id"]: junction for junction in network.findall("junction")}
    links, signals = check_connections(network, edges, lanes, junctions)
    passenger = defaultdict(set)
    for (edge, index), lane in lanes.items():
        if not edges[edge].get("function") and allows(lane, "passenger"):
            passenger[edge].add(index)
    tls_moves = {(link.attrib["from"], link.attrib["to"]): tls for tls, connections in signals.items()
                 for link in connections}
    return dict(passenger), links, tls_moves


def validate_route(name, flow, path, network):
    passenger, links, tls_moves = network
    require(len(path) >= 2 and path[0] == flow["from_edge"] and path[-1] == flow["to_edge"],
            f"{name}: invalid route endpoints")
    unknown = set(path) - passenger.keys()
    require(not unknown, f"{name}: non-passenger or unknown edges: {sorted(unknown)}")
    middle = iter(path[1:-1])
    require(all(any(edge == via for edge in middle) for via in flow["via_edges"]),
            f"{name}: route did not pass the required edges in order")

    reachable = passenger[path[0]].copy()
    visited_tls = []
    for origin, destination in zip(path, path[1:]):
        reachable = {end for begin, end in links.get((origin, destination), ())
                     if begin in reachable and end in passenger[destination]}
        require(reachable, f"{name}: no continuous passenger lane on {origin} -> {destination}")
        tls = tls_moves.get((origin, destination))
        if tls:
            visited_tls.append(tls)
    require(visited_tls == flow["required_tls"], f"{name}: expected TLS {flow['required_tls']}, got {visited_tls}")
    return set(visited_tls)


def vehicle_attributes(settings):
    return {key: str(value) for key, value in settings["vehicle_type"].items()}


def find_routes(network_path, settings, network):
    router = shutil.which("duarouter")
    require(router is not None, "duarouter was not found on PATH")
    passenger, _, _ = network
    trips = ET.Element("routes")
    ET.SubElement(trips, "vType", vehicle_attributes(settings))
    for name, flow in settings["flows"].items():
        edges = {flow["from_edge"], flow["to_edge"], *flow["via_edges"]}
        require(edges <= passenger.keys(), f"{name}: non-passenger or unknown OD edges: {sorted(edges - passenger.keys())}")
        ET.SubElement(trips, "trip", id=name, type=settings["vehicle_type"]["id"], depart="0",
                      **{"from": flow["from_edge"], "to": flow["to_edge"], "via": " ".join(flow["via_edges"])})

    with tempfile.TemporaryDirectory(prefix="golcuk-od-") as directory:
        source = Path(directory) / "od.trips.xml"
        output = Path(directory) / "od.rou.xml"
        ET.ElementTree(trips).write(source, encoding="utf-8", xml_declaration=True)
        result = subprocess.run(
            [router, "--net-file", str(network_path), "--route-files", str(source), "--output-file", str(output),
             "--routing-algorithm", "dijkstra", "--routing-threads", "1", "--ignore-errors", "false",
             "--xml-validation.routes", "local", "--xml-validation.net", "local", "--no-step-log", "true"],
            capture_output=True, text=True,
        )
        require(result.returncode == 0, f"duarouter failed:\n{result.stdout}{result.stderr}")
        if result.stderr:
            print(result.stderr.rstrip(), file=sys.stderr)
        vehicles = ET.parse(output).getroot().findall("vehicle")
        routes = {vehicle.attrib["id"]: vehicle.find("route").attrib["edges"].split() for vehicle in vehicles}
        require(routes.keys() == settings["flows"].keys() and len(vehicles) == len(routes),
                "duarouter returned missing, extra or duplicate OD routes")

    for name, route in routes.items():
        validate_route(name, settings["flows"][name], route, network)
    return routes


def departure_batch(seed, flow_id, layer, rate, start, stop, interval):
    """Draw a reproducible departure schedule in centiseconds for one OD flow."""
    rng = random.Random(f"{seed}:{flow_id}:{layer}")
    expected = rate * interval / 3600
    whole = int(expected)
    for begin in range(start, stop, interval):
        count = whole + (rng.random() < expected - whole)
        first, last = begin * TICKS_PER_SECOND, (begin + interval) * TICKS_PER_SECOND
        for index in range(count):
            yield rng.randrange(first, last), f"{flow_id}.{layer}.{begin:04d}.{index:03d}", flow_id


def route_document(settings, routes, scenario, seed):
    root = ET.Element("routes")
    ET.SubElement(root, "vType", vehicle_attributes(settings))
    departures = []
    surge = settings["scenarios"][scenario]["surge"]
    interval = settings["demand_interval_seconds"]
    for flow, path in routes.items():
        ET.SubElement(root, "route", id=flow, edges=" ".join(path))
        rate = Decimal(str(settings["flows"][flow]["normal_vehicles_per_hour"]))
        departures.extend(departure_batch(seed, flow, "base", rate, 0, settings["departure_end_seconds"], interval))
        if surge and flow in surge["flow_ids"]:
            extra = rate * (Decimal(str(surge["multiplier"])) - 1)
            departures.extend(departure_batch(
                seed, flow, "surge", extra, surge["begin_seconds"], surge["end_seconds"], interval
            ))
    for departure, vehicle_id, flow in sorted(departures):
        seconds, fraction = divmod(departure, TICKS_PER_SECOND)
        ET.SubElement(root, "vehicle", id=vehicle_id, type=settings["vehicle_type"]["id"], route=flow,
                      depart=f"{seconds}.{fraction:02d}", departLane="best")
    return root, len(departures)


def baseline_programs(sim, signals):
    source = ET.parse(ROOT / signals["file"]).getroot()
    baseline = [plan for plan in source.findall("tlLogic") if plan.get("programID") == signals["baseline_program"]]
    require(len(baseline) == len(sim["intersection_ids"])
            and {plan.get("id") for plan in baseline} == set(sim["intersection_ids"])
            and all(plan.get("type") == "static" for plan in baseline),
            "Exactly one approved fixed-time program is required per target TLS")
    root = ET.Element("additional")
    root.extend(baseline)
    return root


def configuration_document(sim, route_file, config_file, seed):
    root = ET.Element("configuration")
    inputs = ET.SubElement(root, "input")
    for option, path in (("net-file", ROOT / sim["network_file"]), ("route-files", route_file),
                         ("additional-files", ROOT / sim["baseline_additional_file"])):
        relative = Path(os.path.relpath(path, config_file.parent)).as_posix()
        ET.SubElement(inputs, option, value=relative)
    time = ET.SubElement(root, "time")
    ET.SubElement(time, "begin", value="0")
    ET.SubElement(time, "end", value=str(sim["duration_seconds"]))
    ET.SubElement(time, "step-length", value=str(sim["step_seconds"]))
    ET.SubElement(ET.SubElement(root, "random_number"), "seed", value=str(seed))
    return root


def xml_bytes(document):
    ET.indent(document, space="    ")
    return ET.tostring(document, encoding="utf-8", xml_declaration=True) + b"\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", choices=SCENARIO_IDS, help="Generate only this scenario.")
    parser.add_argument("--seed", type=int, help="Generate only this configured seed.")
    parser.add_argument("--check", action="store_true", help="Check byte-identical regeneration without writing.")
    args = parser.parse_args()
    sim, signals, settings = load_settings()
    require(args.seed is None or args.seed in settings["random_seeds"], f"Seed {args.seed} is not configured")
    seeds = settings["random_seeds"] if args.seed is None else [args.seed]
    scenarios = SCENARIO_IDS if args.scenario is None else [args.scenario]
    network_path = ROOT / sim["network_file"]
    routes = find_routes(network_path, settings, passenger_network(network_path))

    outputs = {ROOT / sim["baseline_additional_file"]: xml_bytes(baseline_programs(sim, signals))}
    for scenario in scenarios:
        for seed in seeds:
            route = dataset_path(settings, "route_output_pattern", scenario, seed)
            config = dataset_path(settings, "sumo_config_pattern", scenario, seed)
            document, count = route_document(settings, routes, scenario, seed)
            outputs[route] = xml_bytes(document)
            outputs[config] = xml_bytes(configuration_document(sim, route, config, seed))
            print(f"{scenario}, seed {seed}: {count} scheduled vehicles")
    for path, contents in outputs.items():
        if args.check:
            require(path.is_file() and path.read_bytes() == contents, f"Regeneration mismatch: {path.relative_to(ROOT)}")
        else:
            with tempfile.TemporaryDirectory(prefix=".wp05-", dir=path.parent) as directory:
                pending = Path(directory) / path.name
                pending.write_bytes(contents)
                pending.replace(path)
    print(f"{len(outputs)} XML files {'verified byte-for-byte' if args.check else 'generated'}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, AttributeError, ET.ParseError) as error:
        sys.exit(f"Traffic demand generation failed: {error}")
