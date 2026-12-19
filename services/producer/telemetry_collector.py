"""Collect read-only telemetry after each step of the existing SUMO runner."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
import json
import math
from xml.etree import ElementTree as ET

from traci.constants import INVALID_DOUBLE_VALUE
from traci.exceptions import TraCIException

from .sumo_client import ProjectConfig, SimulationInfo, SumoClient, VehicleTelemetryInfo
from .telemetry_schema import EVENT_TYPES, EXECUTION_STATUSES, GROUP_DIRECTIONS, RunIdentity, make_record

HALTING_SPEED_MPS = 0.1
VEHICLE_SCOPES = ("controlled_lanes", "network")


@dataclass(frozen=True)
class TelemetrySettings:
    enabled: bool
    interval_steps: int
    event_types: frozenset[str]
    vehicle_scope: str
    approaches: dict[str, tuple[str, str]]


def load_telemetry_settings(
    project: ProjectConfig, *, interval_s: float | None = None,
    event_types: list[str] | None = None, enabled: bool | None = None,
) -> TelemetrySettings:
    path = project.root / "config/telemetry.json"
    try:
        settings = json.loads(path.read_text(encoding="utf-8"))
        flags = settings["event_types"]
        if flags.keys() != set(EVENT_TYPES) or any(type(value) is not bool for value in flags.values()):
            raise ValueError("event_types must contain one Boolean per supported telemetry type")
        selected = frozenset(event_types if event_types is not None else (key for key in flags if flags[key]))
        if not selected.issubset(EVENT_TYPES):
            raise ValueError("Unknown telemetry type")
        if type(settings["enabled"]) is not bool or (enabled is not None and type(enabled) is not bool):
            raise ValueError("enabled must be Boolean")
        interval = settings["sample_interval_s"] if interval_s is None else interval_s
        if any(type(value) not in (float, int) or not math.isfinite(value) or value <= 0
               for value in (interval, project.step_seconds)):
            raise ValueError("Sampling interval and simulation step must be positive finite numbers")
        sample_time, step_time = Decimal(str(interval)), Decimal(str(project.step_seconds))
        if sample_time % step_time:
            raise ValueError("Sampling interval must be a whole multiple of the simulation step")
        vehicle_scope = settings["vehicle_scope"]
        if vehicle_scope not in VEHICLE_SCOPES:
            raise ValueError(f"vehicle_scope must be one of {VEHICLE_SCOPES}")

        approaches = {}
        for edge, classification in settings["approaches"].items():
            group, direction = classification["group"], classification["direction"]
            if direction not in GROUP_DIRECTIONS.get(group, ()):
                raise ValueError(f"Invalid approach group or direction for {edge!r}")
            approaches[edge] = (group, direction)
        return TelemetrySettings(
            enabled=settings["enabled"] if enabled is None else enabled,
            interval_steps=int(sample_time // step_time),
            event_types=selected,
            vehicle_scope=vehicle_scope,
            approaches=approaches,
        )
    except (OSError, ValueError, KeyError, TypeError, AttributeError, ArithmeticError) as error:
        raise ValueError(f"Invalid telemetry settings in {path}: {error}") from error


@dataclass(frozen=True)
class IncomingLane:
    intersection_id: str
    lane_id: str
    edge_id: str
    length_m: float
    approach: tuple[str, str]


def verified_incoming_lanes(
    simulation: SumoClient, project: ProjectConfig, settings: TelemetrySettings
) -> tuple[IncomingLane, ...]:
    net = ET.parse(project.network_file).getroot()
    lane_by_edge_index = {}
    edge_by_lane = {}
    for edge in net.findall("edge"):
        for lane in edge.findall("lane"):
            edge_id, lane_id = edge.attrib["id"], lane.attrib["id"]
            lane_by_edge_index[edge_id, lane.attrib["index"]] = lane_id
            edge_by_lane[lane_id] = edge_id

    expected = defaultdict(set)
    for link in net.findall("connection[@tl]"):
        entry = link.attrib
        if entry["tl"] in project.target_traffic_lights:
            source = lane_by_edge_index[entry["from"], entry["fromLane"]]
            target = lane_by_edge_index[entry["to"], entry["toLane"]]
            expected[entry["tl"]].add((int(entry["linkIndex"]), source, target, entry.get("via", "")))

    lanes = []
    for tls_id in project.target_traffic_lights:
        light = simulation.traffic_light_info(tls_id)
        actual = {(index, *link) for index, group in enumerate(light.controlled_links) for link in group}
        incoming = {source for _, source, _, _ in actual}
        if not actual or actual != expected[tls_id] or incoming != set(light.controlled_lanes):
            raise ValueError(f"TraCI controlled links/lanes do not match the verified network for {tls_id}")
        for lane_id in sorted(incoming):
            edge_id, length = simulation.lane_geometry(lane_id)
            if edge_id != edge_by_lane[lane_id] or edge_id not in settings.approaches:
                raise ValueError(f"Missing or invalid telemetry approach for lane {lane_id}")
            lanes.append(IncomingLane(tls_id, lane_id, edge_id, length, settings.approaches[edge_id]))
    unused = settings.approaches.keys() - {lane.edge_id for lane in lanes}
    if unused:
        raise ValueError(f"Telemetry approaches have no controlled incoming lane: {', '.join(sorted(unused))}")
    return tuple(lanes)


@dataclass(frozen=True)
class LaneSample:
    lane: IncomingLane
    vehicles: dict[str, VehicleTelemetryInfo]
    occupancy_pct: float

    def queue_length_estimate(self) -> float:
        length = self.lane.length_m
        back_positions = (
            vehicle.lane_position - vehicle.length for vehicle in self.vehicles.values()
            if vehicle.speed < HALTING_SPEED_MPS
        )
        farthest_back = min(back_positions, default=length)
        return max(0.0, length - max(0.0, farthest_back))


def traffic_metrics(lanes: list[LaneSample]) -> dict:
    vehicles = {key: value for lane in lanes for key, value in lane.vehicles.items()}.values()
    count = len(vehicles)
    total_length = sum(lane.lane.length_m for lane in lanes)
    weighted_occupancy = sum(lane.lane.length_m * lane.occupancy_pct for lane in lanes) / total_length
    return {
        "vehicle_count": count,
        "halting_vehicle_count": sum(vehicle.speed < HALTING_SPEED_MPS for vehicle in vehicles),
        "mean_speed_mps": sum(vehicle.speed for vehicle in vehicles) / count if count else None,
        "mean_waiting_time_s": sum(vehicle.waiting_time for vehicle in vehicles) / count if count else None,
        "occupancy_pct": min(100.0, weighted_occupancy),
        "queue_length_estimate_m": sum(lane.queue_length_estimate() for lane in lanes),
    }


def available_measurement(value: float) -> float | None:
    return value if math.isfinite(value) and value != INVALID_DOUBLE_VALUE else None


def vehicle_payload(vehicle_id: str, vehicle: VehicleTelemetryInfo) -> dict:
    x, y = vehicle.position
    return {
        "vehicle_id": vehicle_id,
        "vehicle_type_id": vehicle.type_id,
        "edge_id": vehicle.edge_id,
        "lane_id": vehicle.lane_id,
        "lane_position_m": vehicle.lane_position,
        "speed_mps": vehicle.speed,
        "acceleration_mps2": available_measurement(vehicle.acceleration),
        "waiting_time_s": vehicle.waiting_time,
        "accumulated_waiting_time_s": available_measurement(vehicle.accumulated_waiting_time),
        "distance_traveled_m": vehicle.distance,
        "position_x_m": available_measurement(x),
        "position_y_m": available_measurement(y),
    }


class TelemetryCollector:
    """Observe a contiguous run without advancing the clock or changing SUMO state."""

    def __init__(
        self, simulation: SumoClient, project: ProjectConfig, settings: TelemetrySettings, run: RunIdentity
    ):
        self.simulation = simulation
        self.settings = settings
        self.run = run
        self._step_duration = simulation.simulation_info().step_duration
        if not math.isclose(self._step_duration, project.step_seconds, rel_tol=0, abs_tol=1e-9):
            raise ValueError("Configured simulation step does not match TraCI")
        self._last_time = simulation.simulation_time()
        self._last_step = 0
        self._period = Counter()
        self._departed = 0
        self._arrived = 0
        self.sample_count = 0
        self.observed_intersections = set()
        lanes_needed = bool(settings.event_types & {"lane", "intersection"}) or (
            "vehicle" in settings.event_types and settings.vehicle_scope == "controlled_lanes"
        )
        self._lanes_by_intersection = defaultdict(list)
        if settings.enabled and lanes_needed:
            for lane in verified_incoming_lanes(simulation, project, settings):
                self._lanes_by_intersection[lane.intersection_id].append(lane)

    def _vehicle_observations(self, vehicle_ids: set[str]) -> dict[str, VehicleTelemetryInfo]:
        observed = {}
        for vehicle_id in sorted(vehicle_ids):
            try:
                vehicle = self.simulation.vehicle_telemetry_info(vehicle_id)
            except TraCIException:
                # A vanished vehicle can be omitted; unexpected TraCI errors remain visible.
                if vehicle_id in self.simulation.vehicle_ids():
                    raise
                continue
            if vehicle.lane_id and vehicle.edge_id:
                observed[vehicle_id] = vehicle
        return observed

    def _intersection_payload(self, tls_id: str, lanes: list[LaneSample], time_s: float) -> dict:
        signal = self.simulation.signal_status(tls_id)
        next_switch = available_measurement(signal.next_switch)
        groups = defaultdict(list)
        for sample in lanes:
            groups[sample.lane.approach].append(sample)
        return {
            "intersection_id": tls_id,
            "traffic_light_id": tls_id,
            "program_id": signal.program_id,
            "phase_index": signal.phase_index,
            "signal_state": signal.state,
            "remaining_phase_duration_s": None if next_switch is None or next_switch < 0 else max(0.0, next_switch - time_s),
            "lane_count": len(lanes),
            **traffic_metrics(lanes),
            "approaches": [
                {"approach_group": group, "approach_direction": direction,
                 "lane_count": len(rows), **traffic_metrics(rows)}
                for (group, direction), rows in sorted(groups.items())
            ],
        }

    def _traffic_payloads(self, time_s: float):
        types = self.settings.event_types
        if not types & {"vehicle", "lane", "intersection"}:
            return
        lane_ids = {lane.lane_id for lanes in self._lanes_by_intersection.values() for lane in lanes}
        ids_by_lane = {lane_id: set(self.simulation.lane_vehicle_ids(lane_id)) for lane_id in sorted(lane_ids)}
        ids = set().union(*ids_by_lane.values())
        if "vehicle" in types and self.settings.vehicle_scope == "network":
            ids.update(self.simulation.vehicle_ids())
        vehicles = self._vehicle_observations(ids)
        if "vehicle" in types:
            for vehicle_id, observation in vehicles.items():
                if self.settings.vehicle_scope == "network" or observation.lane_id in lane_ids:
                    yield "vehicle", vehicle_payload(vehicle_id, observation)

        if types & {"lane", "intersection"}:
            samples_by_lane = {}
            for tls_id, lanes in self._lanes_by_intersection.items():
                samples = []
                for lane in lanes:
                    if lane.lane_id not in samples_by_lane:
                        occupants = {
                            key: vehicles[key] for key in sorted(ids_by_lane[lane.lane_id])
                            if key in vehicles and vehicles[key].lane_id == lane.lane_id
                        }
                        ratio = self.simulation.lane_occupancy_ratio(lane.lane_id)
                        if not math.isfinite(ratio) or ratio < 0:
                            raise ValueError(f"Invalid SUMO lane occupancy for {lane.lane_id}: {ratio}")
                        # TraCI 1.26.0 returns a ratio, which can exceed one on short connectors.
                        samples_by_lane[lane.lane_id] = (occupants, min(100.0, ratio * 100))
                    occupants, occupancy = samples_by_lane[lane.lane_id]
                    sample = LaneSample(lane, occupants, occupancy)
                    samples.append(sample)
                    if "lane" in types:
                        group, direction = lane.approach
                        yield "lane", {
                            "lane_id": lane.lane_id, "intersection_id": tls_id,
                            "edge_id": lane.edge_id, "lane_length_m": lane.length_m,
                            "approach_group": group, "approach_direction": direction,
                            **traffic_metrics([sample]),
                        }
                if "intersection" in types:
                    yield "intersection", self._intersection_payload(tls_id, samples, time_s)

    def observe(self, step: int, info: SimulationInfo, status: str) -> list[dict]:
        if not self.settings.enabled or not self.settings.event_types:
            return []
        if status not in EXECUTION_STATUSES:
            raise ValueError("Unknown simulation execution status")
        if step != self._last_step + 1 or info.time <= self._last_time or not math.isclose(
            info.time, self._last_time + self._step_duration, rel_tol=0, abs_tol=1e-8
        ):
            raise ValueError("Telemetry requires consecutive steps and increasing simulation time")

        period = self._period.copy()
        departed, arrived = self._departed, self._arrived
        if "simulation" in self.settings.event_types:
            events = self.simulation.step_events()
            period.update({
                "departed_since_sample": info.departed_count, "arrived_since_sample": info.arrived_count,
                "teleport_starts_since_sample": events.teleport_starts,
                "teleport_ends_since_sample": events.teleport_ends, "collisions_since_sample": events.collisions,
            })
            departed += info.departed_count
            arrived += info.arrived_count

        records = []
        if step % self.settings.interval_steps == 0 or status != "running":
            timestamp = datetime.now(timezone.utc).isoformat(timespec="microseconds")
            payloads = list(self._traffic_payloads(info.time))
            if "simulation" in self.settings.event_types:
                payloads.append(("simulation", {
                    **period, "active_vehicle_count": info.active_vehicle_count,
                    "cumulative_departed": departed, "cumulative_arrived": arrived, "execution_status": status,
                }))
            records = [make_record(self.run, kind, step, info.time, timestamp, row) for kind, row in payloads]
            self.sample_count += 1
            self.observed_intersections.update(self._lanes_by_intersection)
            period.clear()
        self._period = period
        self._departed, self._arrived = departed, arrived
        self._last_step, self._last_time = step, info.time
        return records
