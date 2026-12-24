"""Own a SUMO process and expose read-only observations through TraCI."""

from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, distribution
import json
import logging
import os
from pathlib import Path
import shutil
import subprocess
import time

from sumolib.miscutils import getFreeSocketPort
from traci.exceptions import FatalTraCIError, TraCIException
from traci.main import connect

PROJECT_ROOT = Path(__file__).resolve().parents[2]
LOGGER = logging.getLogger(__name__)
TRACI_ERRORS = (FatalTraCIError, TraCIException)
STARTUP_TIMEOUT = 10
SHUTDOWN_TIMEOUT = 3


class SumoError(RuntimeError):
    """A SUMO launch, TraCI session, or baseline verification failed."""


@dataclass(frozen=True)
class ProjectConfig:
    root: Path
    scenario_ids: tuple[str, ...]
    seeds: tuple[int, ...]
    config_pattern: str
    target_traffic_lights: tuple[str, ...]
    baseline_program: str
    default_gui: bool
    sumo_executable: str | None
    sumo_gui_executable: str | None
    log_level: str
    network_file: Path
    step_seconds: float

    def scenario_file(self, scenario: str, seed: int) -> Path:
        if scenario not in self.scenario_ids:
            raise ValueError(f"Unknown scenario {scenario!r}. Choose from {', '.join(self.scenario_ids)}.")
        if type(seed) is not int or seed not in self.seeds:
            raise ValueError(f"Seed {seed!r} is not configured. Choose from {self.seeds}.")
        path = self.root / self.config_pattern.format(scenario=scenario, seed=seed)
        if not path.is_file():
            raise FileNotFoundError(f"SUMO scenario file not found: {path}")
        return path.resolve()


def load_project_config(path: Path = PROJECT_ROOT / "config/project.json") -> ProjectConfig:
    path = path.resolve()
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
        simulation = config["simulation"]
        runner = simulation.get("traci_runner", {})
        return ProjectConfig(
            root=path.parent.parent,
            scenario_ids=tuple(simulation["scenario_ids"]),
            seeds=tuple(simulation["random_seeds"]),
            config_pattern=simulation["sumo_config_pattern"],
            target_traffic_lights=tuple(simulation["intersection_ids"]),
            baseline_program=config["control"]["signal_plans"]["baseline_program"],
            default_gui=runner.get("default_gui", False),
            sumo_executable=runner.get("sumo_executable"),
            sumo_gui_executable=runner.get("sumo_gui_executable"),
            log_level=runner.get("log_level", "WARNING"),
            network_file=path.parent.parent / simulation["network_file"],
            step_seconds=simulation["step_seconds"],
        )
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise SumoError(f"Cannot load project configuration {path}: {error}") from error


def find_sumo_executable(
    config: ProjectConfig, gui: bool
) -> tuple[str, dict[str, str]]:
    """Resolve the executable and the environment used to launch it."""
    binary = "sumo-gui" if gui else "sumo"
    configured = config.sumo_gui_executable if gui else config.sumo_executable
    environment = os.environ.copy()
    if configured:
        executable = shutil.which(str(config.root / configured)) or shutil.which(configured)
        if executable:
            return executable, environment
        raise FileNotFoundError(f"Configured {binary} executable was not found: {configured}")

    if environment.get("SUMO_HOME"):
        executable = shutil.which(str(Path(environment["SUMO_HOME"]) / "bin" / binary))
        if executable:
            return executable, environment

    # Launch the wheel's real executable so cleanup owns SUMO itself.
    try:
        wheel_home = Path(distribution("eclipse-sumo").locate_file("sumo"))
    except PackageNotFoundError:
        pass
    else:
        executable = shutil.which(str(wheel_home / "bin" / binary))
        if executable:
            environment["SUMO_HOME"] = str(wheel_home)
            return executable, environment

    executable = shutil.which(binary)
    if executable:
        return executable, environment
    raise FileNotFoundError(
        f"SUMO executable {binary!r} was not found. Install Eclipse SUMO 1.26.0 "
        "and set SUMO_HOME, add its bin directory to PATH, or set the executable in config/project.json."
    )


@dataclass(frozen=True)
class SimulationInfo:
    time: float
    step_duration: float
    active_vehicle_count: int
    departed_count: int
    arrived_count: int


@dataclass(frozen=True)
class VehicleInfo:
    speed: float
    edge_id: str
    lane_id: str
    waiting_time: float


@dataclass(frozen=True)
class TrafficLightInfo:
    program_id: str
    phase_index: int
    state: str
    controlled_lanes: tuple[str, ...]
    # Indexed by signal, each with (incoming, outgoing, via) lanes per link.
    controlled_links: tuple[tuple[tuple[str, str, str], ...], ...]


@dataclass(frozen=True)
class VehicleTelemetryInfo(VehicleInfo):
    type_id: str
    lane_position: float
    acceleration: float
    accumulated_waiting_time: float
    distance: float
    position: tuple[float, float]
    length: float


@dataclass(frozen=True)
class SignalStatus:
    program_id: str
    phase_index: int
    state: str
    next_switch: float


@dataclass(frozen=True)
class StepEvents:
    teleport_starts: int
    teleport_ends: int
    collisions: int


class SumoClient:
    """Use as a context manager, or pair start() with close() in a finally block."""

    def __init__(self, config: ProjectConfig, scenario: str, seed: int, *, gui: bool | None = None,
                 additional_files: tuple[Path, ...] = (), tripinfo: Path | None = None,
                 summary: Path | None = None, until_end: bool = False):
        self._additional_files = additional_files
        self._tripinfo = tripinfo
        self._summary = summary
        self._until_end = until_end
        self.config_file = config.scenario_file(scenario, seed)
        self.target_traffic_lights = config.target_traffic_lights
        self.baseline_program = config.baseline_program
        self.gui = config.default_gui if gui is None else gui
        self._config = config
        self._process = None
        self._connection = None
        self._end_time = None

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        if exc_type is None:
            self.close()
        else:
            self._close_after_error()

    @property
    def _session(self):
        if self._connection is None:
            raise SumoError("SUMO is not connected. Start the client before using TraCI.")
        return self._connection

    def start(self) -> None:
        if self._process is not None:
            raise SumoError("This SUMO client is already running.")
        executable, environment = find_sumo_executable(self._config, self.gui)
        port = getFreeSocketPort()
        if port is None:
            raise SumoError("Could not allocate a port for TraCI.")
        command = [
            executable, "-c", str(self.config_file), "--remote-port", str(port),
            "--no-step-log", "true", "--duration-log.disable", "true",
        ]
        if self._additional_files:
            command.extend(("--additional-files", ",".join(str(path) for path in self._additional_files)))
        for option, output in (("--tripinfo-output", self._tripinfo), ("--summary-output", self._summary)):
            if output is not None:
                if output.exists():
                    raise FileExistsError(output)
                command.extend((option, str(output.resolve())))
        if self._tripinfo is not None:
            command.extend(("--tripinfo-output.write-unfinished", "true",
                            "--tripinfo-output.write-undeparted", "true"))
        if self.gui:
            command.append("--start")

        LOGGER.debug("Starting %s with %s on port %s", executable, self.config_file, port)
        try:
            self._process = subprocess.Popen(command, env=environment, stdout=subprocess.DEVNULL)
            deadline = time.monotonic() + STARTUP_TIMEOUT
            while True:
                try:
                    self._connection = connect(port=port, host="127.0.0.1", numRetries=0, proc=self._process)
                    break
                except FatalTraCIError:
                    if time.monotonic() >= deadline:
                        raise
                    time.sleep(0.05)

            # SUMO loads the WP05 baseline through the scenario .sumocfg.
            programs = self.target_programs()
            if any(program != self.baseline_program for program in programs.values()):
                raise SumoError(f"Expected {self.baseline_program!r} before the first step, got {programs}.")
            end_time = self._session.simulation.getEndTime()
            self._end_time = end_time if end_time >= 0 else None
            if self._until_end and self._end_time is None:
                raise SumoError("A configured end time is required for --until-end.")
        except (OSError, *TRACI_ERRORS) as error:
            self._close_after_error()
            raise SumoError(f"Could not start SUMO with {self.config_file.name}: {error}") from error
        except BaseException:
            self._close_after_error()
            raise

    def close(self) -> None:
        connection, self._connection = self._connection, None
        process, self._process = self._process, None
        try:
            if connection is not None:
                connection.close(wait=False)
        except (*TRACI_ERRORS, OSError) as error:
            raise SumoError(f"Could not close the TraCI connection cleanly: {error}") from error
        finally:
            if process is not None:
                try:
                    process.wait(timeout=SHUTDOWN_TIMEOUT)
                except subprocess.TimeoutExpired:
                    process.terminate()
                    try:
                        process.wait(timeout=SHUTDOWN_TIMEOUT)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()
        if connection is not None and process is not None and process.returncode != 0:
            raise SumoError(f"SUMO exited with status {process.returncode}.")

    def _close_after_error(self) -> None:
        try:
            self.close()
        except (SumoError, OSError) as error:
            LOGGER.debug("SUMO cleanup after an error: %s", error)

    def step(self) -> None:
        self._session.simulationStep()

    def version(self) -> str:
        return self._session.getVersion()[1]

    def simulation_time(self) -> float:
        return self._session.simulation.getTime()

    def is_complete(self) -> bool:
        """Stop at the configured end time or when all demand has cleared."""
        simulation = self._session.simulation
        return (
            self._end_time is not None and simulation.getTime() >= self._end_time
            or (not self._until_end and simulation.getMinExpectedNumber() == 0)
        )

    def simulation_info(self) -> SimulationInfo:
        simulation = self._session.simulation
        return SimulationInfo(
            time=simulation.getTime(),
            step_duration=simulation.getDeltaT(),
            active_vehicle_count=self._session.vehicle.getIDCount(),
            departed_count=simulation.getDepartedNumber(),
            arrived_count=simulation.getArrivedNumber(),
        )

    def vehicle_ids(self) -> tuple[str, ...]:
        return self._session.vehicle.getIDList()

    def vehicle_info(self, vehicle_id: str) -> VehicleInfo:
        vehicle = self._session.vehicle
        return VehicleInfo(
            speed=vehicle.getSpeed(vehicle_id),
            edge_id=vehicle.getRoadID(vehicle_id),
            lane_id=vehicle.getLaneID(vehicle_id),
            waiting_time=vehicle.getWaitingTime(vehicle_id),
        )

    def traffic_light_ids(self) -> tuple[str, ...]:
        return self._session.trafficlight.getIDList()

    def target_programs(self) -> dict[str, str]:
        missing = set(self.target_traffic_lights).difference(self.traffic_light_ids())
        if missing:
            raise SumoError(f"Target traffic lights missing from SUMO: {', '.join(sorted(missing))}")
        return {
            tls_id: self._session.trafficlight.getProgram(tls_id)
            for tls_id in self.target_traffic_lights
        }

    def traffic_light_info(self, tls_id: str) -> TrafficLightInfo:
        traffic_light = self._session.trafficlight
        return TrafficLightInfo(
            program_id=traffic_light.getProgram(tls_id),
            phase_index=traffic_light.getPhase(tls_id),
            state=traffic_light.getRedYellowGreenState(tls_id),
            controlled_lanes=traffic_light.getControlledLanes(tls_id),
            controlled_links=tuple(tuple(group) for group in traffic_light.getControlledLinks(tls_id)),
        )

    def vehicle_telemetry_info(self, vehicle_id: str) -> VehicleTelemetryInfo:
        vehicle = self._session.vehicle
        basic = self.vehicle_info(vehicle_id)
        return VehicleTelemetryInfo(
            speed=basic.speed,
            edge_id=basic.edge_id,
            lane_id=basic.lane_id,
            waiting_time=basic.waiting_time,
            type_id=vehicle.getTypeID(vehicle_id),
            lane_position=vehicle.getLanePosition(vehicle_id),
            acceleration=vehicle.getAcceleration(vehicle_id),
            accumulated_waiting_time=vehicle.getAccumulatedWaitingTime(vehicle_id),
            distance=vehicle.getDistance(vehicle_id),
            position=vehicle.getPosition(vehicle_id),
            length=vehicle.getLength(vehicle_id),
        )

    def lane_geometry(self, lane_id: str) -> tuple[str, float]:
        lane = self._session.lane
        return lane.getEdgeID(lane_id), lane.getLength(lane_id)

    def lane_vehicle_ids(self, lane_id: str) -> tuple[str, ...]:
        return self._session.lane.getLastStepVehicleIDs(lane_id)

    def lane_occupancy_ratio(self, lane_id: str) -> float:
        return self._session.lane.getLastStepOccupancy(lane_id)

    def signal_status(self, tls_id: str) -> SignalStatus:
        signal = self._session.trafficlight
        return SignalStatus(
            program_id=signal.getProgram(tls_id),
            phase_index=signal.getPhase(tls_id),
            state=signal.getRedYellowGreenState(tls_id),
            next_switch=signal.getNextSwitch(tls_id),
        )

    def signal_program_logics(self, tls_id: str):
        return self._session.trafficlight.getAllProgramLogics(tls_id)

    def set_signal_program(self, tls_id: str, program_id: str) -> None:
        self._session.trafficlight.setProgram(tls_id, program_id)

    def step_events(self) -> StepEvents:
        simulation = self._session.simulation
        return StepEvents(
            teleport_starts=simulation.getStartingTeleportNumber(),
            teleport_ends=simulation.getEndingTeleportNumber(),
            collisions=len(simulation.getCollisions()),
        )
