"""Run the selected project's existing entry point with one shared run UUID."""

import argparse
import os
from pathlib import Path
import sys
from uuid import UUID

from .local_env import demo_defaults


def command(service, env):
    env = {**{k: str(v) for k, v in demo_defaults().items()}, **env}
    run_value = env.get("TRAFFIC_RUN_ID")
    if not run_value:
        raise ValueError("TRAFFIC_RUN_ID must be set to the shared run UUID")
    run_id = str(UUID(run_value))
    if run_id == str(UUID(int=0)):
        raise ValueError("TRAFFIC_RUN_ID cannot be nil")
    if service == "spark":
        return "services.streaming.window_metrics", [
            "--run-id", run_id, "--checkpoint", f"/checkpoints/{run_id}",
            "--lateness-seconds", env["TRAFFIC_LATENESS_SECONDS"],
            "--ready-file", "/tmp/traffic-spark-ready",
        ]
    output = Path("/runs") / run_id
    arguments = [
        "--run-id", run_id, "--scenario", env["TRAFFIC_SCENARIO"],
        "--seed", env["TRAFFIC_SEED"], "--max-steps", env["TRAFFIC_MAX_STEPS"],
        "--sample-interval", env["TRAFFIC_SAMPLE_SECONDS"],
        "--step-delay", env["TRAFFIC_STEP_DELAY"],
    ]
    if service == "baseline":
        return "services.producer.run_telemetry", [*arguments, "--kafka", "--jsonl", str(output / "raw.jsonl")]
    if service == "adaptive":
        return "services.controller.run_adaptive", [
            *arguments,
            "--events", str(output / "control.jsonl"), "--phase-trace", str(output / "phases.jsonl"),
        ]
    raise ValueError(f"unknown service {service}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("service", choices=("spark", "baseline", "adaptive"))
    args = parser.parse_args()
    try:
        module, arguments = command(args.service, os.environ)
        if args.service != "spark":
            Path("/runs", arguments[1]).mkdir(exist_ok=False)
        os.execv(sys.executable, [sys.executable, "-m", module, *arguments])
    except (OSError, ValueError) as error:
        parser.exit(1, f"Cannot start {args.service}: {error}\n")


if __name__ == "__main__":
    main()
