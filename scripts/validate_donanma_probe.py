"""Repeat the two-vehicle Donanma regression with SUMO's junction checks enabled."""

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from xml.etree import ElementTree as ET

from generate_traffic_demand import ROOT, load_settings, require


SEED = 42
END = 420
ROUTES = {
    "north_straight": ("149630492#9", "579861508#5"),
    "south_left": ("579861508#4", "579827755#11", "579827755#12"),
}
CASES = {
    "probe_north": ("north_straight",),
    "probe_south": ("south_left",),
    "probe_joint": ("south_left", "north_straight"),
}


def write_xml(root, path):
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)


def inspect_vehicle(vehicle_id, trips, trajectories, states, links, tls, program):
    trip = trips[vehicle_id]
    trajectory = trajectories[vehicle_id].find("route")
    edges = trajectory.attrib["edges"].split()
    times = [float(value) for value in trajectory.attrib["exitTimes"].split()]
    expected = ROUTES[vehicle_id]
    require(tuple(edge for edge in edges if not edge.startswith(":")) == expected,
            f"{vehicle_id}: unexpected or incomplete route {edges}")
    require(len(edges) == len(times) and len(edges) > 1, f"{vehicle_id}: incomplete trace")
    index = links[expected[0], expected[1], edges[1]]
    entered = times[0]
    observed = states[tls, entered]
    signal = observed.attrib["state"][index]
    arrival = float(trip.attrib["arrival"])
    require(float(trip.attrib["depart"]) == 0 and entered < times[1] <= arrival <= END,
            f"{vehicle_id}: invalid departure, crossing or arrival time")
    require(observed.attrib["programID"] == program and signal == "G",
            f"{vehicle_id}: link {index} entered under {signal} in {observed.attrib['programID']}")
    return {"id": vehicle_id, "route_edges": expected, "trajectory_edges": edges, "link_index": index,
            "entered_signal_s": entered, "entry_state": signal, "left_first_internal_edge_s": times[1],
            "arrived_s": arrival, "waiting_s": float(trip.attrib["waitingTime"])}


def run_case(sumo, network, add, tls, program, vehicle_type, links, case, vehicle_ids, directory):
    directory.mkdir()
    routes = ET.Element("routes")
    ET.SubElement(routes, "vType", {key: str(value) for key, value in vehicle_type.items()})
    for vehicle_id in vehicle_ids:
        vehicle = ET.SubElement(routes, "vehicle", id=vehicle_id, type=vehicle_type["id"],
                                depart="0", departLane="best")
        ET.SubElement(vehicle, "route", edges=" ".join(ROUTES[vehicle_id]))
    route_file = directory / "probe.rou.xml"
    write_xml(routes, route_file)
    observer = ET.Element("additional")
    ET.SubElement(observer, "timedEvent", type="SaveTLSStates", dest=str(directory / "tls.xml"))
    observer_file = directory / "observe.add.xml"
    write_xml(observer, observer_file)
    features = {"tripinfo-output": "trips.xml", "vehroute-output": "routes.xml", "statistic-output": "stats.xml"}
    command = [sumo, "-n", str(network), "-r", str(route_file), "-a", f"{add},{observer_file}",
               "--seed", str(SEED), "--end", str(END), "--no-step-log", "true",
               "--xml-validation", "local", "--xml-validation.net", "local", "--xml-validation.routes", "local",
               "--collision.check-junctions", "true", "--tripinfo-output.write-unfinished", "true",
               "--vehroute-output.exit-times", "true", "--vehroute-output.internal", "true"]
    for option, filename in features.items():
        command.extend((f"--{option}", str(directory / filename)))
    result = subprocess.run(command, capture_output=True, text=True)
    warnings = [line for line in result.stderr.splitlines() if line.startswith("Warning:")]
    errors = [line for line in result.stderr.splitlines() if line.startswith("Error:")]
    record = {"case": case, "program": program, "planned": len(vehicle_ids), "warnings": warnings, "errors": errors}
    try:
        require(result.returncode == 0, f"SUMO exited with code {result.returncode}")
        statistics = ET.parse(directory / "stats.xml").getroot()
        trips = {row.attrib["id"]: row for row in ET.parse(directory / "trips.xml").getroot()}
        paths = {row.attrib["id"]: row for row in ET.parse(directory / "routes.xml").getroot()}
        states = {(row.attrib["id"], float(row.attrib["time"])): row
                  for row in ET.parse(directory / "tls.xml").getroot().findall("tlsState")}
        record.update(arrived=sum(0 <= float(row.attrib["arrival"]) <= END for row in trips.values()),
                      teleports=int(statistics.find("teleports").attrib["total"]),
                      collisions=int(statistics.find("safety").attrib["collisions"]))
        require(float(statistics.find("performance").attrib["end"]) == END, "Incomplete diagnostic duration")
        require(trips.keys() == paths.keys() == set(vehicle_ids), "Missing or unexpected vehicle")
        record["vehicles"] = [inspect_vehicle(v, trips, paths, states, links, tls, program) for v in vehicle_ids]
        require(record["arrived"] == len(vehicle_ids), "Some vehicles did not arrive")
        require(not (record["teleports"] or record["collisions"]), "Teleport or collision recorded")
    except (KeyError, ValueError, OSError, AttributeError, ET.ParseError) as error:
        errors.append(str(error))
    record["status"] = "failed" if warnings or errors else "passed"
    print(f"{program} {case}: {record['status']} ({record.get('arrived', 0)}/{len(vehicle_ids)} arrived)")
    for line in warnings + errors:
        print(f"  {line}", file=sys.stderr)
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-alternatives", action="store_true", help="Run the joint case once per alternative.")
    parser.add_argument("--output", type=Path, help="Write the compact JSON report.")
    args = parser.parse_args()
    sim, signals, demand = load_settings()
    sumo = shutil.which("sumo")
    require(sumo, "sumo is not on PATH")
    version = subprocess.check_output([sumo, "--version"], text=True).splitlines()[0]
    tls = next(item["sumo_traffic_light_id"] for item in sim["intersection_mapping"]
               if item["osm_node_id"] == 5569156222)
    network = ROOT / sim["network_file"]
    links = {(row.attrib["from"], row.attrib["to"], row.attrib["via"].rsplit("_", 1)[0]):
             int(row.attrib["linkIndex"])
             for row in ET.parse(network).getroot().findall(f"connection[@tl='{tls}']")}
    baseline = signals["baseline_program"]
    with tempfile.TemporaryDirectory(prefix="golcuk-donanma-r1-") as path:
        temp = Path(path)
        results = [run_case(sumo, network, ROOT / sim["baseline_additional_file"], tls, baseline,
                            demand["vehicle_type"], links, case, vehicles, temp / case)
                   for case, vehicles in CASES.items()]
        if args.check_alternatives:
            programs = ET.parse(ROOT / signals["file"]).getroot()
            for program in signals["alternative_programs"]:
                additional = ET.Element("additional")
                additional.extend(plan for plan in programs if plan.get("programID") == program)
                add = temp / f"{program}.add.xml"
                write_xml(additional, add)
                results.append(run_case(sumo, network, add, tls, program, demand["vehicle_type"],
                                        links, "probe_joint", CASES["probe_joint"], temp / program))
    if args.output:
        report = {"purpose": "Donanma two-vehicle regression", "seed": SEED, "duration_s": END,
                  "sumo_version": version, "tls": tls, "junction_collision_check": True, "cases": results}
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return int(any(row["status"] != "passed" for row in results))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (KeyError, ValueError, OSError, ET.ParseError, subprocess.CalledProcessError) as error:
        sys.exit(f"Donanma regression failed: {error}")
