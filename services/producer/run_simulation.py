"""Run one existing fixed-time SUMO scenario using TraCI."""

import argparse
import logging
import sys

from .sumo_client import SumoClient, SumoError, TRACI_ERRORS, load_project_config

LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")


def positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("expected a positive integer") from error
    if number < 1:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return number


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

    steps = departed = arrived = 0
    try:
        with SumoClient(config, args.scenario, args.seed, gui=args.gui) as simulation:
            version = simulation.version()
            start = simulation.simulation_time()
            while not simulation.is_complete():
                if args.max_steps is not None and steps >= args.max_steps:
                    break
                simulation.step()
                info = simulation.simulation_info()
                steps += 1
                departed += info.departed_count
                arrived += info.arrived_count
            end = simulation.simulation_time()
            status = "completed" if simulation.is_complete() else "step limit reached"
            programs = simulation.target_programs()
    except KeyboardInterrupt:
        print(f"Status: interrupted ({args.scenario}, seed {args.seed})", file=sys.stderr)
        return 130
    except (SumoError, OSError, ValueError, *TRACI_ERRORS) as error:
        print(f"Status: failed ({args.scenario}, seed {args.seed}): {error}", file=sys.stderr)
        return 1

    print(f"Scenario: {args.scenario} (seed {args.seed})")
    print(f"SUMO: {version}")
    print(f"Simulation time: {start:g} -> {end:g} s ({steps} steps)")
    print(f"Vehicles: {departed} departed, {arrived} arrived")
    print("Target traffic lights: " + ", ".join(f"{tls_id}={program}" for tls_id, program in programs.items()))
    print(f"Status: {status}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
