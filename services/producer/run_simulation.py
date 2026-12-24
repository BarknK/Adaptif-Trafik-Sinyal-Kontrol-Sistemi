"""Run one existing fixed-time SUMO scenario using TraCI."""

import argparse
from collections.abc import Callable
from dataclasses import dataclass
import logging
import math
from pathlib import Path
import sys
from time import sleep

from .sumo_client import SimulationInfo, SumoClient, SumoError, TRACI_ERRORS, load_project_config

LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")


def positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("expected a positive integer") from error
    if number < 1:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return number


def step_delay_seconds(value):
    try:
        delay = float(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("expected seconds between 0 and 2") from error
    if not math.isfinite(delay) or not 0 <= delay <= 2:
        raise argparse.ArgumentTypeError("expected seconds between 0 and 2")
    return delay


def add_run_output_arguments(parser):
    parser.add_argument("--tripinfo", type=Path, help="Write SUMO tripinfo to a new XML file, including unfinished demand.")
    parser.add_argument("--summary", type=Path, help="Write SUMO per-step summary to a new XML file.")
    parser.add_argument("--until-end", action="store_true", help="Continue to the configured SUMO end even if demand clears.")


@dataclass(frozen=True)
class RunResult:
    start: float
    end: float
    steps: int
    departed: int
    arrived: int
    status: str


def run_steps(
    simulation: SumoClient,
    max_steps: int | None,
    observe: Callable[[int, SimulationInfo, str], None] | None = None,
    *, step_delay: float = 0,
) -> RunResult:
    start = end = simulation.simulation_time()
    steps = departed = arrived = 0
    status = "completed" if simulation.is_complete() else "running"
    while status == "running":
        simulation.step()
        info = simulation.simulation_info()
        steps += 1
        end = info.time
        departed += info.departed_count
        arrived += info.arrived_count
        if simulation.is_complete():
            status = "completed"
        elif max_steps is not None and steps >= max_steps:
            status = "step_limit_reached"
        if observe is not None:
            observe(steps, info, status)
        if step_delay and status == "running":
            sleep(step_delay)
    return RunResult(start, end, steps, departed, arrived, status)


def main(argv: list[str] | None = None) -> int:
    try:
        config = load_project_config()
    except SumoError as error:
        print(f"Status: failed ({error})", file=sys.stderr)
        return 1

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", choices=config.scenario_ids, default=config.scenario_ids[0])
    parser.add_argument("--seed", type=int, choices=config.seeds, default=config.seeds[0])
    parser.add_argument("--gui", action=argparse.BooleanOptionalAction, default=config.default_gui)
    parser.add_argument("--max-steps", type=positive_int, help="Stop successfully after this many steps.")
    parser.add_argument("--log-level", type=str.upper, choices=LOG_LEVELS, default=config.log_level)
    args = parser.parse_args(argv)
    logging.basicConfig(level=args.log_level, format="%(levelname)s: %(message)s")

    try:
        with SumoClient(config, args.scenario, args.seed, gui=args.gui) as simulation:
            version = simulation.version()
            result = run_steps(simulation, args.max_steps)
            programs = simulation.target_programs()
    except KeyboardInterrupt:
        print(f"Status: interrupted ({args.scenario}, seed {args.seed})", file=sys.stderr)
        return 130
    except (SumoError, OSError, ValueError, *TRACI_ERRORS) as error:
        print(f"Status: failed ({args.scenario}, seed {args.seed}): {error}", file=sys.stderr)
        return 1

    print(f"Scenario: {args.scenario} (seed {args.seed})")
    print(f"SUMO: {version}")
    print(f"Simulation time: {result.start:g} -> {result.end:g} s ({result.steps} steps)")
    print(f"Vehicles: {result.departed} departed, {result.arrived} arrived")
    print("Target traffic lights: " + ", ".join(f"{tls_id}={program}" for tls_id, program in programs.items()))
    print("Status: " + result.status.replace("_", " "))
    return 0


if __name__ == "__main__":
    sys.exit(main())
