"""Check protected fixed-time signal plans against the generated SUMO network."""

import argparse
from bisect import bisect_right
from collections import defaultdict
from itertools import accumulate, combinations
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from xml.etree import ElementTree as ET

from validate_sumo_network import ROOT, allows, movement_key, osm_tags, osm_way_id, require


MIN_GREEN_SECONDS = 10
MIN_YELLOW_SECONDS = 4
MIN_ALL_RED_SECONDS = 3


def check_speed_assumptions(network, simulation):
    osm = ET.parse(ROOT / simulation["study_area"]["raw_osm_file"]).getroot()
    tagged = {int(way.attrib["id"]): osm_tags(way) for way in osm.findall("way")}
    speed_types = ET.parse(ROOT / simulation["osm_speed_type_file"]).getroot()
    defaults = {entry.attrib["id"]: float(entry.attrib["speed"]) for entry in speed_types.findall("type")}

    explicit_ways = set()
    assumed_edges = 0
    for edge in network.findall("edge"):
        if edge.get("function"):
            continue
        way_id = osm_way_id(edge.attrib["id"])
        speed_tag = tagged[way_id].get("maxspeed")
        if speed_tag is not None:
            expected = float(speed_tag) / 3.6
            explicit_ways.add(way_id)
        elif edge.get("type") in defaults:
            expected = defaults[edge.attrib["type"]]
            assumed_edges += 1
        else:
            continue
        require(all(abs(float(lane.attrib["speed"]) - expected) < 0.02 for lane in edge.findall("lane")),
                f"Incorrect explicit or assumed speed on {edge.attrib['id']}")
    expected_ways = {way_id for way_id, tags in tagged.items() if "highway" in tags and "maxspeed" in tags}
    require(explicit_ways == expected_ways and assumed_edges, "Missing a tagged speed or the urban defaults")
    print(f"Speed checks: {len(explicit_ways)} tagged OSM ways preserved, {assumed_edges} edges use urban defaults")


def controlled_conflicts(network, junction_id, tls_id, allowed_uncontrolled):
    junction = network.find(f"junction[@id='{junction_id}']")
    require(junction is not None and junction.get("type", "").startswith("traffic_light"),
            f"Missing signalized junction {junction_id}")
    edges = {edge.attrib["id"]: edge for edge in network.findall("edge")}
    lanes = {lane.attrib["id"]: lane for edge in edges.values() for lane in edge.findall("lane")}
    by_incoming = defaultdict(list)
    for link in network.findall("connection"):
        by_incoming[f"{link.attrib['from']}_{link.attrib['fromLane']}"].append(link)

    # The junction request matrix follows incoming-lane order, then connection order.
    # Its indices are distinct from TLS phase-string indices in the general case.
    ordered = [link for lane in junction.attrib["incLanes"].split() for link in by_incoming[lane]]
    requests = {int(request.attrib["index"]): request for request in junction.findall("request")}
    require(ordered and set(requests) == set(range(len(ordered))), f"Incomplete request matrix at {tls_id}")
    matrices = [{i: entry.attrib[key][::-1] for i, entry in requests.items()} for key in ("foes", "response")]
    foes, responses = matrices
    require(all(len(bits) == len(ordered) and set(bits) <= {"0", "1"}
                for matrix in matrices for bits in matrix.values()), f"Invalid conflict bits at {tls_id}")

    indices = {i: int(link.attrib["linkIndex"]) for i, link in enumerate(ordered) if link.get("tl") == tls_id}
    tls_links = {link for link in network.findall("connection") if link.get("tl") == tls_id}
    require(tls_links == {ordered[i] for i in indices}, f"Externally controlled movement at {tls_id}")
    require(set(indices.values()) == set(range(len(indices))), f"Duplicate or missing controlled index at {tls_id}")
    for i, link in enumerate(ordered):
        if i not in indices:
            require(not link.get("tl") and movement_key(link) in allowed_uncontrolled,
                    f"Unexpected uncontrolled movement at {tls_id}")
            require(all(responses[i][j] == "1" for j in indices if foes[i][j] == "1"),
                    f"Uncontrolled flow lacks a yield rule at {tls_id}")

    for link in ordered:
        origin = f"{link.attrib['from']}_{link.attrib['fromLane']}"
        destination = f"{link.attrib['to']}_{link.attrib['toLane']}"
        require(edges[link.attrib["from"]].get("to") == junction_id
                and edges[link.attrib["to"]].get("from") == junction_id,
                f"Invalid edge mapping for {tls_id} link {link.get('linkIndex')}")
        require(all(lane in lanes and allows(lanes[lane], "passenger")
                    for lane in (origin, destination, link.get("via"))),
                f"Invalid passenger lanes for {tls_id} link {link.get('linkIndex')}")

    conflicts = {tuple(sorted((indices[i], indices[j])))
                 for i, j in combinations(indices, 2)
                 if foes[i][j] == "1" or foes[j][i] == "1"}
    return len(indices), conflicts


def check_program(program, link_count, conflicts):
    label = f"{program.get('id')}/{program.get('programID')}"
    require(program.get("type") == "static" and float(program.attrib["offset"]) == 0,
            f"{label}: expected a static, zero-offset program")
    phases = program.findall("phase")
    require(len(phases) >= 6 and len(phases) % 3 == 0 and len(program) == len(phases),
            f"{label}: expected green/yellow/all-red groups only")
    states = [phase.attrib["state"] for phase in phases]
    seconds = [int(phase.attrib["duration"]) for phase in phases]
    require(all(set(phase.attrib) <= {"state", "duration", "name"} for phase in phases),
            f"{label}: unsupported phase override")
    require(all(len(state) == link_count and set(state) <= {"G", "y", "r"} for state in states),
            f"{label}: invalid state length or character for a protected-only plan")
    served = set()
    for index in range(0, len(states), 3):
        green, yellow, clearance = states[index:index + 3]
        active = {i for i, state in enumerate(green) if state == "G"}
        require(active and set(green) <= {"G", "r"}, f"{label}: invalid green phase {index}")
        require(all(tuple(pair) not in conflicts for pair in combinations(sorted(active), 2)),
                f"{label}: conflicting protected greens in phase {index}")
        require(yellow == green.replace("G", "y") and clearance == "r" * link_count,
                f"{label}: invalid yellow/all-red clearance after phase {index}")
        require(all(duration >= minimum for duration, minimum in zip(
            seconds[index:index + 3], (MIN_GREEN_SECONDS, MIN_YELLOW_SECONDS, MIN_ALL_RED_SECONDS)
        )), f"{label}: green or clearance interval is too short")
        served.update(active)
    require(served == set(range(link_count)), f"{label}: some vehicle movements are never served")
    print(f"{label}: {link_count} served links, cycle {sum(seconds)} s")
    return states, seconds


def observe_in_sumo(network_path, plans_path, programs, program_ids):
    sumo = shutil.which("sumo")
    require(sumo is not None, "SUMO was not found on PATH")
    with tempfile.TemporaryDirectory(prefix="golcuk-tls-") as directory:
        temp = Path(directory)
        trace = temp / "tls-states.xml"
        observer = ET.Element("additional")
        ET.SubElement(observer, "timedEvent", type="SaveTLSStates", dest=str(trace))
        observer_file = temp / "observe.add.xml"
        ET.ElementTree(observer).write(observer_file, encoding="utf-8", xml_declaration=True)

        for program_id in program_ids:
            active_file = plans_path
            if program_id != program_ids[0]:
                # Select the program at load time. Each program runs in a separate simulation.
                ordered = ET.Element("additional")
                all_programs = ET.parse(plans_path).getroot().findall("tlLogic")
                ordered.extend(sorted(all_programs, key=lambda plan: plan.attrib["programID"] == program_id))
                active_file = temp / "alternative.add.xml"
                ET.ElementTree(ordered).write(active_file, encoding="utf-8", xml_declaration=True)

            active = {tls: (states, list(accumulate(seconds))) for (tls, pid), (states, seconds)
                      in programs.items() if pid == program_id}
            end = max(ends[-1] for _, ends in active.values()) + 1
            result = subprocess.run(
                [sumo, "--net-file", str(network_path), "--additional-files", f"{active_file},{observer_file}",
                 "--xml-validation", "local", "--xml-validation.net", "local", "--begin", "0",
                 "--end", str(end), "--no-step-log", "true"],
                capture_output=True, text=True,
            )
            require(result.returncode == 0, f"SUMO load failed for {program_id}: {result.stderr}")
            if result.stderr:
                print(result.stderr.rstrip(), file=sys.stderr)
            rows = ET.parse(trace).getroot().findall("tlsState")
            seen = set()
            for row in rows:
                tls, timestamp = row.attrib["id"], float(row.attrib["time"])
                states, ends = active[tls]
                expected = bisect_right(ends, timestamp % ends[-1])
                require(row.attrib["programID"] == program_id and int(row.attrib["phase"]) == expected
                        and row.attrib["state"] == states[expected],
                        f"Unexpected SUMO state at {tls}, {timestamp:g} s for {program_id}")
                seen.add((tls, timestamp))
            require(len(rows) == len(seen) and seen == {(tls, t) for tls in active for t in range(end)},
                    f"Incomplete SUMO state trace for {program_id}")
            print(f"SUMO: {program_id} loaded at time zero; phase states and durations verified through {end - 1} s")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-sumo", action="store_true", help="Also observe one vehicle-free cycle per program.")
    args = parser.parse_args()
    config = json.loads((ROOT / "config/project.json").read_text(encoding="utf-8"))
    sim, settings = config["simulation"], config["control"]["signal_plans"]
    network_path, plans_path = ROOT / sim["network_file"], ROOT / settings["file"]
    network = ET.parse(network_path).getroot()
    plans = ET.parse(plans_path).getroot()
    require(network.tag == "net" and plans.tag == "additional", "Unexpected XML root")
    require(all(child.tag == "tlLogic" for child in plans), "Only predefined traffic light programs are expected")

    program_ids = [settings["baseline_program"], *settings["alternative_programs"]]
    require(len(set(program_ids)) == len(program_ids) == 4, "Expected four distinct program names")
    mappings = {entry["sumo_traffic_light_id"]: entry["sumo_junction_id"] for entry in sim["intersection_mapping"]}
    require(set(mappings) == set(sim["intersection_ids"]) and len(mappings) == 3, "Expected three mapped controllers")
    expected = {(tls, pid) for tls in mappings for pid in program_ids}
    programs = {(plan.attrib["id"], plan.attrib["programID"]): plan for plan in plans}
    require(set(programs) == expected and len(plans) == len(expected), "Missing, duplicate or unexpected programs")
    for tls in mappings:
        loaded = [plan.attrib["programID"] for plan in plans if plan.attrib["id"] == tls]
        require(loaded[-1] == program_ids[0], f"{tls}: baseline must be the last loaded program")

    check_speed_assumptions(network, sim)
    allowed_uncontrolled = set()
    if sim.get("network_patches"):
        connections = ET.parse(ROOT / sim["network_patches"]["connections"]).getroot().findall("connection")
        allowed_uncontrolled = {movement_key(link) for link in connections if link.get("uncontrolled") == "true"}
    results = {}
    for tls, junction in mappings.items():
        link_count, conflicts = controlled_conflicts(network, junction, tls, allowed_uncontrolled)
        for program_id in program_ids:
            results[tls, program_id] = check_program(programs[tls, program_id], link_count, conflicts)
        baseline = results[tls, program_ids[0]][0]
        require(all(results[tls, pid][0] == baseline for pid in program_ids),
                f"{tls}: all alternatives must keep the same movement and clearance sequence")
        require(len({tuple(results[tls, pid][1]) for pid in program_ids}) == len(program_ids),
                f"{tls}: alternative timings must be distinct")
    print(f"Validated {len(results)} programs across {len(mappings)} intersections")
    if args.check_sumo:
        observe_in_sumo(network_path, plans_path, results, program_ids)


if __name__ == "__main__":
    try:
        main()
    except (KeyError, ValueError, OSError, ET.ParseError) as error:
        sys.exit(f"Signal validation failed: {error}")
