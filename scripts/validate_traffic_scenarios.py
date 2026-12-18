"""Validate committed WP05 demand datasets and optionally smoke-test them in SUMO."""

import argparse
from collections import Counter
from decimal import Decimal
from math import ceil, floor
from pathlib import Path, PureWindowsPath
import shutil
import subprocess
import sys
import tempfile
from xml.etree import ElementTree as ET

from generate_traffic_demand import (
    ROOT, SCENARIO_IDS, baseline_programs, dataset_path, load_settings, passenger_network,
    require, validate_route, vehicle_attributes,
)


def validate_baseline(sim, signals):
    path = ROOT / sim["baseline_additional_file"]
    actual = ET.parse(path).getroot()
    expected = baseline_programs(sim, signals)
    require(ET.canonicalize(ET.tostring(actual), strip_text=True)
            == ET.canonicalize(ET.tostring(expected), strip_text=True),
            "Baseline file must contain exactly the approved fixed_normal programs")
    return {plan.attrib["id"]: plan.find("phase").attrib["state"] for plan in actual}


def validate_configuration(path, route, sim, seed):
    root = ET.parse(path).getroot()
    expected = {
        "input": {"net-file": ROOT / sim["network_file"], "route-files": route,
                  "additional-files": ROOT / sim["baseline_additional_file"]},
        "time": {"begin": "0", "end": str(sim["duration_seconds"]), "step-length": str(sim["step_seconds"])},
        "random_number": {"seed": str(seed)},
    }
    require(root.tag == "configuration" and len(root) == len(expected)
            and {section.tag for section in root} == expected.keys(), f"{path.name}: unexpected SUMO sections")
    for section in root:
        entries = expected[section.tag]
        require(len(section) == len(entries) and {option.tag for option in section} == entries.keys(),
                f"{path.name}: incorrect {section.tag} options")
        for option in section:
            value = option.attrib["value"]
            wanted = entries[option.tag]
            if isinstance(wanted, Path):
                require(not Path(value).is_absolute() and not PureWindowsPath(value).drive
                        and wanted.is_file() and (path.parent / value).resolve() == wanted.resolve(),
                        f"{path.name}: invalid or nonportable {option.tag}")
            else:
                require(value == wanted, f"{path.name}: incorrect {option.tag} value")


def read_dataset(path, settings, network, tls_ids):
    root = ET.parse(path).getroot()
    require(root.tag == "routes" and all(item.tag in {"vType", "route", "vehicle"} for item in root),
            f"{path.name}: invalid route document")
    types = root.findall("vType")
    require(len(types) == 1 and types[0].attrib == vehicle_attributes(settings),
            f"{path.name}: incorrect passenger vehicle type")

    definitions = root.findall("route")
    routes = {route.attrib["id"]: route.attrib["edges"].split() for route in definitions}
    require(len(definitions) == len(routes) and routes.keys() == settings["flows"].keys(),
            f"{path.name}: missing or repeated routes")
    route_tls = {name: validate_route(f"{path.name}/{name}", settings["flows"][name], edges, network)
                 for name, edges in routes.items()}
    seen = {}
    last = Decimal("-1")
    active_flows = set()
    for vehicle in root.findall("vehicle"):
        vehicle_id, flow = vehicle.attrib["id"], vehicle.attrib["route"]
        departure = Decimal(vehicle.attrib["depart"])
        require(vehicle_id not in seen, f"{path.name}: duplicate vehicle id {vehicle_id}")
        require(departure.is_finite() and 0 <= departure < settings["departure_end_seconds"] and departure >= last,
                f"{path.name}: unordered or out-of-range departure for {vehicle_id}")
        require(vehicle.attrib["type"] == settings["vehicle_type"]["id"] and flow in routes
                and vehicle.get("departLane") == "best"
                and set(vehicle.attrib) == {"id", "type", "route", "depart", "departLane"},
                f"{path.name}: unexpected vehicle settings for {vehicle_id}")
        seen[vehicle_id] = (flow, departure)
        active_flows.add(flow)
        last = departure

    require(active_flows == routes.keys() and set().union(*(route_tls[flow] for flow in active_flows)) == set(tls_ids),
            f"{path.name}: demand does not cover every flow and target TLS")
    return routes, seen


def validate_counts(settings, reference, scenario, vehicles):
    # A surge may add departures to a seed's normal dataset, never remove or modify them.
    require(all(vehicles.get(key) == value for key, value in reference.items()), f"{scenario}: base departures changed")
    extra = [vehicles[key] for key in vehicles.keys() - reference.keys()]
    surge = settings["scenarios"][scenario]["surge"]
    if surge:
        start, stop = surge["begin_seconds"], surge["end_seconds"]
        require(all(flow in surge["flow_ids"] and start <= time < stop for flow, time in extra),
                f"{scenario}: surge is outside an intended flow or interval")
        require(set(flow for flow, _ in extra) == set(surge["flow_ids"]),
                f"{scenario}: at least one intended flow did not increase")
    else:
        require(not extra, "Normal scenario has unexpected additional departures")

    interval = settings["demand_interval_seconds"]
    base_counts = Counter((flow, int(time // interval) * interval) for flow, time in reference.values())
    extra_counts = Counter((flow, int(time // interval) * interval) for flow, time in extra)
    for flow, definition in settings["flows"].items():
        expected = Decimal(str(definition["normal_vehicles_per_hour"])) * interval / 3600
        for begin in range(0, settings["departure_end_seconds"], interval):
            count = base_counts[flow, begin]
            require(floor(expected) <= count <= ceil(expected), f"Incorrect normal rate in {flow} at {begin} s")
        if surge and flow in surge["flow_ids"]:
            expected_extra = expected * (Decimal(str(surge["multiplier"])) - 1)
            for begin in range(start, stop, interval):
                count = extra_counts[flow, begin]
                require(floor(expected_extra) <= count <= ceil(expected_extra),
                        f"{scenario}: incorrect surge rate in {flow} at {begin} s")


def smoke_test(sumocfg, tls_states, baseline_id, expected_count):
    sumo = shutil.which("sumo")
    require(sumo is not None, "sumo was not found on PATH")
    with tempfile.TemporaryDirectory(prefix="golcuk-demand-smoke-") as directory:
        temp = Path(directory)
        trace, summary = temp / "signals.xml", temp / "summary.xml"
        observer = ET.Element("additional")
        ET.SubElement(observer, "timedEvent", type="SaveTLSStates", dest=str(trace))
        observation = temp / "observe.add.xml"
        ET.ElementTree(observer).write(observation, encoding="utf-8", xml_declaration=True)
        result = subprocess.run(
            [sumo, "--configuration-file", str(sumocfg), "+a", str(observation),
             "--end", "30", "--route-steps", "0", "--xml-validation", "local",
             "--xml-validation.net", "local", "--xml-validation.routes", "local",
             "--summary-output", str(summary), "--no-step-log", "true"],
            capture_output=True, text=True,
        )
        require(result.returncode == 0, f"{sumocfg.name}: SUMO smoke test failed:\n{result.stdout}{result.stderr}")
        if result.stderr:
            print(result.stderr.rstrip(), file=sys.stderr)
        steps = ET.parse(summary).getroot().findall("step")
        require(steps and int(steps[-1].attrib["loaded"]) == expected_count
                and int(steps[-1].attrib["inserted"]) > 0 and all(step.get("discarded") == "0" for step in steps),
                f"{sumocfg.name}: demand was not loaded or smoke-test vehicles did not depart")
        trace_rows = ET.parse(trace).getroot().findall("tlsState")
        initial = {row.attrib["id"]: row.attrib["state"] for row in trace_rows
                   if Decimal(row.attrib["time"]) == 0 and row.get("phase") == "0"}
        require(initial == tls_states and all(row.attrib["programID"] == baseline_id for row in trace_rows),
                f"{sumocfg.name}: {baseline_id} did not begin and remain active at all target TLS")
    print(f"{sumocfg.name}: SUMO 0–30 s, loaded={expected_count}, inserted={steps[-1].attrib['inserted']}, "
          f"{baseline_id}={len(initial)}/{len(tls_states)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke", action="store_true", help="Load all vehicles and run only the first 30 s of each config.")
    args = parser.parse_args()
    sim, signals, settings = load_settings()
    network = passenger_network(ROOT / sim["network_file"])
    tls_states = validate_baseline(sim, signals)
    datasets = 0
    schedules = set()
    for seed in settings["random_seeds"]:
        for scenario in SCENARIO_IDS:
            route = dataset_path(settings, "route_output_pattern", scenario, seed)
            cfg = dataset_path(settings, "sumo_config_pattern", scenario, seed)
            routes, vehicles = read_dataset(route, settings, network, sim["intersection_ids"])
            validate_configuration(cfg, route, sim, seed)
            if scenario == "normal":
                reference_routes, reference = routes, vehicles
                schedules.add(tuple(sorted(reference.items())))
            require(routes == reference_routes, f"{route.name}: route shapes differ for the same seed")
            validate_counts(settings, reference, scenario, vehicles)
            if args.smoke:
                smoke_test(cfg, tls_states, signals["baseline_program"], len(vehicles))
            else:
                print(f"{route.name}: {len(vehicles)} scheduled vehicles")
            datasets += 1
    require(len(schedules) == len(settings["random_seeds"]), "Configured seeds produced identical normal schedules")
    print(f"Validated {datasets} scenario/seed datasets")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, ArithmeticError, ET.ParseError) as error:
        sys.exit(f"Traffic scenario validation failed: {error}")
