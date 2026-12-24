"""Demonstrate local telemetry collection with the existing fixed-time SUMO runner."""

import argparse
from collections import Counter
from contextlib import nullcontext
import json
from pathlib import Path
import sys
from uuid import UUID, uuid4
from xml.etree.ElementTree import ParseError

from .kafka_publisher import PublishError, open_publisher
from .run_simulation import add_run_output_arguments, positive_int, run_steps, step_delay_seconds
from .sumo_client import SumoClient, SumoError, TRACI_ERRORS, load_project_config
from .telemetry_collector import TelemetryCollector, load_telemetry_settings
from .telemetry_schema import EVENT_TYPES, RunIdentity


def main(argv: list[str] | None = None) -> int:
    try:
        project = load_project_config()
    except SumoError as error:
        print(f"Status: failed ({error})", file=sys.stderr)
        return 1

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", choices=project.scenario_ids, default=project.scenario_ids[0])
    parser.add_argument("--seed", choices=project.seeds, type=int, default=project.seeds[0])
    parser.add_argument("--run-id", type=UUID, help="Set the run UUID used by downstream services.")
    parser.add_argument("--max-steps", type=positive_int, default=120)
    parser.add_argument("--step-delay", type=step_delay_seconds, default=0)
    parser.add_argument("--sample-interval", type=float, metavar="SECONDS")
    parser.add_argument("--types", choices=EVENT_TYPES, nargs="+")
    parser.add_argument("--telemetry", action=argparse.BooleanOptionalAction, default=None)
    parser.add_argument("--jsonl", type=Path, help="Write records to a new local JSON Lines file.")
    parser.add_argument("--kafka", action="store_true", help="Publish raw telemetry to Kafka.")
    parser.add_argument("--bootstrap-servers", help="Kafka bootstrap endpoint override.")
    parser.add_argument("--internal", action="store_true", help="Use the Compose-network endpoint.")
    add_run_output_arguments(parser)
    args = parser.parse_args(argv)
    try:
        settings = load_telemetry_settings(
            project, interval_s=args.sample_interval, event_types=args.types, enabled=args.telemetry
        )
    except ValueError as error:
        parser.error(str(error))

    run = RunIdentity(args.scenario, args.seed, run_id=args.run_id or uuid4())
    counts = Counter()
    collector = None
    try:
        with SumoClient(project, args.scenario, args.seed, gui=False, tripinfo=args.tripinfo,
                        summary=args.summary, until_end=args.until_end) as simulation:
            output = args.jsonl.open("x", encoding="utf-8") if args.jsonl else nullcontext()
            with output as stream, (
                open_publisher(project.root, args.bootstrap_servers, args.internal)
                if args.kafka and settings.enabled and settings.event_types else nullcontext()
            ) as publisher:
                if settings.enabled and settings.event_types:
                    collector = TelemetryCollector(simulation, project, settings, run)

                def observe(step, info, status):
                    records = collector.observe(step, info, status)
                    counts.update(row["event_type"] for row in records)
                    if stream is not None:
                        for row in records:
                            stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")

                    if publisher is not None:
                        for row in records:
                            publisher.publish(row)

                result = run_steps(simulation, args.max_steps, observe if collector else None, step_delay=args.step_delay)
            programs = simulation.target_programs()
    except KeyboardInterrupt:
        print("Status: interrupted", file=sys.stderr)
        return 130
    except (PublishError, SumoError, OSError, ValueError, ParseError, *TRACI_ERRORS) as error:
        print(f"Status: failed ({error})", file=sys.stderr)
        return 1

    print(f"Scenario: {run.scenario_id} (seed {run.seed})")
    print(f"Run ID: {run.run_id}")
    print(f"Simulation time: {result.start:g} -> {result.end:g} s ({result.steps} steps)")
    print(f"Vehicles: {result.departed} departed, {result.arrived} arrived")
    print(f"Samples: {collector.sample_count if collector else 0}")
    print("Records: " + ", ".join(f"{kind}={counts[kind]}" for kind in EVENT_TYPES))
    observed = sorted(collector.observed_intersections) if collector else []
    print("Observed intersections: " + (", ".join(observed) or "none"))
    print("Target signal programs: " + ", ".join(f"{tls_id}={program}" for tls_id, program in programs.items()))
    print("Status: " + result.status.replace("_", " "))
    return 0


if __name__ == "__main__":
    sys.exit(main())
