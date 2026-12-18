"""Validate the Gölcük network and its correspondence to the OSM extract."""

from collections import defaultdict
import json
from pathlib import Path
import sys
from xml.etree import ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]
EAST_WAY_IDS = [579861508, 114345535, 1348687014, 1348687015]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def osm_tags(element):
    return {tag.attrib["k"]: tag.attrib["v"] for tag in element.findall("tag")}


def osm_way_id(edge_id):
    return int(edge_id.lstrip("-").split("#", 1)[0])


def allows(lane, vehicle_class):
    allowed = lane.get("allow", "all").split()
    blocked = lane.get("disallow", "").split()
    return ("all" in allowed or vehicle_class in allowed) and not (
        "all" in blocked or vehicle_class in blocked
    )


def movement_key(connection):
    return tuple(connection.attrib[key] for key in ("from", "to", "fromLane", "toLane"))


def check_local_patches(simulation, network, junctions):
    patches = simulation.get("network_patches")
    if not patches:
        return {}
    joins = ET.parse(ROOT / patches["nodes"]).getroot().findall("join")
    joined_ids = {join.attrib["id"] for join in joins}
    aliases = {source: join.attrib["id"] for join in joins for source in join.attrib["nodes"].split()}
    require(joined_ids <= junctions.keys() and not aliases.keys() & junctions.keys(),
            "Missing join or surviving source junction after merge")
    edges = {edge.attrib["id"]: edge for edge in network.findall("edge")}
    lanes = {lane.attrib["id"]: lane for edge in edges.values() for lane in edge.findall("lane")}
    observed = {movement_key(link): link for link in network.findall("connection")
                if edges[link.attrib["from"]].get("to") in joined_ids}
    expected = ET.parse(ROOT / patches["connections"]).getroot().findall("connection")
    require(observed.keys() == {movement_key(link) for link in expected},
            "Missing or added movement at the joined junction")
    for link in expected:
        actual = observed[movement_key(link)]
        require(bool(actual.get("tl")) == (link.get("uncontrolled") != "true"),
                f"Changed signal coverage on {movement_key(link)}")
        require(float(lanes[actual.attrib["via"]].attrib["length"]) >= 1,
                f"Truncated internal lane on {movement_key(link)}")
    indexed = ET.parse(ROOT / patches["traffic_light_links"]).getroot().findall("connection")
    for link in indexed:
        actual = observed[movement_key(link)]
        require(all(actual.get(key) == link.attrib[key] for key in ("tl", "linkIndex")),
                f"Wrong signal mapping on {movement_key(link)}")
    print(f"Local join: {len(observed)} preserved lane movements, {len(indexed)} indexed signals")
    return aliases


def check_connections(network, edges, lanes, junctions):
    by_id = {lane.attrib["id"]: lane for lane in lanes.values()}
    require(len(by_id) == len(lanes), "Duplicate SUMO lane ID")
    for junction in junctions.values():
        for attr in ("incLanes", "intLanes"):
            require(set(junction.get(attr, "").split()) <= by_id.keys(), f"Unknown {attr} at {junction.get('id')}")

    links = defaultdict(set)
    traffic_lights = defaultdict(list)
    for connection in network.findall("connection"):
        source, target = connection.attrib["from"], connection.attrib["to"]
        indices = (connection.attrib["fromLane"], connection.attrib["toLane"])
        incoming = lanes.get((source, indices[0]))
        outgoing = lanes.get((target, indices[1]))
        require(incoming is not None and outgoing is not None, f"Missing lane for {source} -> {target}")
        via = connection.get("via")
        require(via is None or via in by_id, f"Missing via lane for {source} -> {target}")
        if edges[source].get("function") or edges[target].get("function"):
            continue
        at = edges[source].get("to")
        require(at is not None and at == edges[target].get("from"), f"Disconnected edges {source} -> {target}")
        vehicle_lanes = (incoming, outgoing, by_id[via]) if via else (incoming, outgoing)
        if all(allows(lane, "passenger") for lane in vehicle_lanes):
            links[source, target].add(indices)
        if connection.get("tl"):
            traffic_lights[connection.attrib["tl"]].append(connection)
    return links, traffic_lights


def corridor(way_ids, osm_ways, road_edges, lanes, links, aliases):
    route = []
    for way_id in way_ids:
        osm_way = osm_ways[int(way_id)]
        tags = osm_tags(osm_way)
        osm_order = {aliases.get(node.attrib["ref"], node.attrib["ref"]): i
                     for i, node in enumerate(osm_way.findall("nd"))}
        sections = [edge for edge in road_edges if osm_way_id(edge.attrib["id"]) == int(way_id)]
        require(sections, f"Missing corridor OSM way {way_id}")
        for edge in sections:
            source, target = edge.attrib["from"], edge.attrib["to"]
            require(osm_order[source] < osm_order[target], f"Wrong direction on {edge.get('id')}")
            for lane in edge.findall("lane"):
                require(allows(lane, "passenger"), f"Passenger access missing on {lane.get('id')}")
                if "maxspeed" in tags:
                    require(abs(float(lane.attrib["speed"]) - int(tags["maxspeed"]) / 3.6) < 0.02,
                            f"OSM speed changed on {lane.get('id')}")
            require(len(edge.findall("lane")) == int(tags["lanes"]), f"OSM lane count changed on {edge.get('id')}")
        route.extend(sorted(sections, key=lambda edge: osm_order[edge.attrib["from"]]))

    edge_ids = [edge.attrib["id"] for edge in route]
    reachable = {index for edge, index in lanes if edge == edge_ids[0]}
    for source, target in zip(edge_ids, edge_ids[1:]):
        reachable = {outgoing for incoming, outgoing in links.get((source, target), ()) if incoming in reachable}
        require(reachable, f"No continuous passenger lane on {source} -> {target}")
    return route


def check_traffic_lights(simulation, west, programs, signals, junctions, lanes):
    mappings = simulation["intersection_mapping"]
    study = simulation["study_area"]["intersections"]
    require(len(mappings) == len(study) == 3, "Expected three physical intersections")
    controller_ids = [mapping["sumo_traffic_light_id"] for mapping in mappings]
    require(controller_ids == simulation["intersection_ids"], "Controller list and mapping differ")
    require(len(set(controller_ids)) == 3 and set(signals) <= programs.keys(), "Missing or shared controller")
    require(len({m["sumo_junction_id"] for m in mappings}) == 3, "Repeated SUMO junction")

    adjacent = {left.attrib["to"]: (left.attrib["id"], right.attrib["id"])
                for left, right in zip(west, west[1:])}
    order = [edge.attrib["to"] for edge in west]
    positions = []
    for mapping, location in zip(mappings, study):
        require(all(mapping[key] == location[key] for key in ("name", "osm_node_id")), "OSM mapping mismatch")
        junction_id = mapping["sumo_junction_id"]
        controller = mapping["sumo_traffic_light_id"]
        require(junctions[junction_id].get("type", "").startswith("traffic_light"),
                f"Junction {junction_id} is not signalized")
        incoming, outgoing = adjacent[junction_id]
        positions.append(order.index(junction_id))
        movements = signals[controller]
        indices = {int(link.attrib["linkIndex"]) for link in movements}
        require(indices and min(indices) >= 0, f"Invalid link indices at {controller}")
        for program in programs[controller]:
            states = [phase.attrib["state"] for phase in program.findall("phase")]
            require(states and all(len(state) == max(indices) + 1 for state in states),
                    f"Invalid signal states at {controller}")
            require(all(any(state[i] in "Gg" for state in states) for i in indices), f"Missing green at {controller}")
        passenger_movements = {
            (link.attrib["from"], link.attrib["to"]) for link in movements
            if allows(lanes[link.attrib["from"], link.attrib["fromLane"]], "passenger")
            and allows(lanes[link.attrib["to"], link.attrib["toLane"]], "passenger")
        }
        require((incoming, outgoing) in passenger_movements, f"Missing controlled D-130 through movement at {controller}")
        require(len({a for a, _ in passenger_movements}) > 1 and len({b for _, b in passenger_movements}) > 1,
                f"Missing local approach or departure at {controller}")
        print(f"{mapping['name']}: OSM {mapping['osm_node_id']} -> SUMO junction {junction_id}, "
              f"TLS {controller}, {len(movements)} controlled links")
    require(positions == sorted(positions), "Selected junctions are out of order on D-130")


def check_turn_restrictions(osm, road_edges, connections):
    relations = [relation for relation in osm.findall("relation") if osm_tags(relation).get("type") == "restriction"]
    require(relations, "Expected OSM turn restriction was not found")
    connections_by_source = defaultdict(set)
    for connection in connections:
        connections_by_source[connection.attrib["from"]].add(connection.attrib["to"])
    for relation in relations:
        rule = osm_tags(relation)["restriction"]
        members = {m.attrib["role"]: m for m in relation.findall("member")}
        via = members["via"].attrib["ref"]
        require(members["via"].get("type") == "node", f"Unsupported restriction via way: {relation.get('id')}")
        approach = {e.attrib["id"] for e in road_edges
                    if e.get("to") == via and osm_way_id(e.attrib["id"]) == int(members["from"].attrib["ref"])}
        destination = {e.attrib["id"] for e in road_edges
                       if e.get("from") == via and osm_way_id(e.attrib["id"]) == int(members["to"].attrib["ref"])}
        require(approach and destination, f"Restriction {relation.get('id')} did not match SUMO edges")
        for incoming in approach:
            observed = connections_by_source[incoming]
            require(observed, f"No movement at restricted approach {incoming}")
            if rule.startswith("no_"):
                require(observed.isdisjoint(destination), f"Prohibited turn remains: {relation.get('id')}")
            elif rule.startswith("only_"):
                require(observed <= destination, f"Unexpected turn remains: {relation.get('id')}")
            else:
                raise ValueError(f"Unsupported restriction: {rule}")
            print(f"OSM restriction {relation.get('id')} ({rule}) at {via}: "
                  f"{incoming} -> {', '.join(sorted(destination))}; connections present: {', '.join(sorted(observed))}")


def main():
    simulation = json.loads((ROOT / "config/project.json").read_text(encoding="utf-8"))["simulation"]
    area = simulation["study_area"]
    osm = ET.parse(ROOT / area["raw_osm_file"]).getroot()
    net = ET.parse(ROOT / simulation["network_file"]).getroot()
    require(net.tag == "net" and osm.tag == "osm", "Invalid SUMO or OSM XML root")

    edges = {edge.attrib["id"]: edge for edge in net.findall("edge")}
    junctions = {node.attrib["id"]: node for node in net.findall("junction")}
    lanes = {(eid, lane.attrib["index"]): lane for eid, edge in edges.items() for lane in edge.findall("lane")}
    road_edges = [edge for edge in edges.values() if not edge.get("function")]
    require(all(edge.get(end) in junctions for edge in road_edges for end in ("from", "to")),
            "Regular edge references a missing junction")
    programs = defaultdict(list)
    for program in net.findall("tlLogic"):
        programs[program.attrib["id"]].append(program)

    osm_ways = {int(way.attrib["id"]): way for way in osm.findall("way")}
    osm_nodes = {int(node.attrib["id"]): node for node in osm.findall("node")}
    for location in area["intersections"]:
        require(osm_tags(osm_nodes[location["osm_node_id"]]).get("highway") == "traffic_signals",
                f"Missing source OSM signal at {location['name']}")

    links, signals = check_connections(net, edges, lanes, junctions)
    aliases = check_local_patches(simulation, net, junctions)
    west = corridor(area["osm_corridor_way_ids"], osm_ways, road_edges, lanes, links, aliases)
    east = corridor(EAST_WAY_IDS, osm_ways, road_edges, lanes, links, aliases)
    check_traffic_lights(simulation, west, programs, signals, junctions, lanes)
    check_turn_restrictions(osm, road_edges, net.findall("connection"))

    cycle_restricted = [edge for edge in road_edges
                        if osm_tags(osm_ways[osm_way_id(edge.attrib["id"])]).get("bicycle") == "no"]
    require(cycle_restricted, "No mapped edge for bicycle=no")
    for edge in cycle_restricted:
        require(all(not allows(lane, "bicycle") and not allows(lane, "passenger") for lane in edge.findall("lane")),
                f"Invalid access on {edge.get('id')}")
    print(f"D-130 passenger connectivity: {len(west)} westbound edges, {len(east)} eastbound edges")
    print(f"Junctions: {len(junctions)} total / {sum(j.get('type') != 'internal' for j in junctions.values())} non-internal")
    print(f"Edges: {len(edges)} total / {len(road_edges)} non-internal")
    print(f"Lanes: {len(lanes)} total / {sum(len(e.findall('lane')) for e in road_edges)} non-internal")
    print(f"Traffic light controllers: {len(programs)}")


if __name__ == "__main__":
    try:
        main()
    except (KeyError, ValueError, OSError, ET.ParseError) as error:
        sys.exit(f"Network validation failed: {error}")
