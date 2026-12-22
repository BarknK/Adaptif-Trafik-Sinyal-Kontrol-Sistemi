"""Run opt-in adaptive simulation with finalized Kafka metrics or a timed test replay."""

import argparse
from contextlib import ExitStack
import json
import math
import os
from pathlib import Path
import sys
from time import sleep
from uuid import UUID, uuid4
from xml.etree.ElementTree import ParseError

from infrastructure.kafka.connection import bootstrap_servers
from services.controller.actuation import Audit, SafeActuator, load_catalog
from services.controller.congestion import classify_window
from services.controller.decision import DecisionEngine, load_rules
from services.producer.kafka_publisher import PublishError, open_publisher, open_topic_publisher
from services.producer.run_simulation import positive_int, run_steps
from services.producer.sumo_client import PROJECT_ROOT, SumoClient, SumoError, TRACI_ERRORS, load_project_config
from services.producer.telemetry_collector import TelemetryCollector, load_telemetry_settings
from services.producer.telemetry_schema import RunIdentity


class InputError(RuntimeError):
    pass


class KafkaMetrics:
    def __init__(self, stack, brokers, topics):
        try:
            from confluent_kafka import Consumer, KafkaError, KafkaException
            from confluent_kafka.admin import AdminClient
            from infrastructure.kafka.admin import KafkaSetupError, wait_for_metadata
        except ImportError as error:
            raise InputError("Install infrastructure/kafka/requirements.txt") from error

        def on_error(error):
            if error.code() == KafkaError._ALL_BROKERS_DOWN:
                self.error = str(error)

        self.error = None
        options = {"bootstrap.servers": brokers, "socket.connection.setup.timeout.ms": 3000,
                   "socket.timeout.ms": 8000, "log_level": 0}
        try:
            wait_for_metadata(AdminClient(options), 8, tuple(topics.values()))
            self.consumer = Consumer({
                **options, "group.id": f"wp15-{uuid4()}", "enable.auto.commit": False,
                "auto.offset.reset": "earliest", "allow.auto.create.topics": False, "error_cb": on_error,
            })
            stack.callback(self.consumer.close)
            self.consumer.subscribe([topics["intersection_metrics"]])
        except (KafkaException, KafkaSetupError) as error:
            raise InputError(f"Cannot start metric consumer: {error}") from error
        self.exception = KafkaException

    def read(self, now, limit):
        try:
            messages = self.consumer.consume(num_messages=limit, timeout=0)
        except self.exception as error:
            raise InputError(f"Metric consumer failed: {error}") from error
        if self.error:
            raise InputError(f"Metric consumer lost brokers: {self.error}")
        rows = []
        for message in messages:
            if message.error():
                raise InputError(f"Metric consumer failed: {message.error()}")
            try:
                rows.append(json.loads(message.value().decode("utf-8")))
            except (AttributeError, ValueError, RecursionError):
                rows.append(None)
        return rows


class TimedReplay:
    def __init__(self, path):
        with path.open(encoding="utf-8") as stream:
            rows = [json.loads(line) for line in stream if line.strip()]
        if any(not isinstance(row, dict) or type(row.get("window_end_s")) is not int for row in rows):
            raise ValueError("Replay requires WP12 metric objects with integer window ends")
        self.rows = iter(sorted(rows, key=lambda row: row["window_end_s"]))
        self.next_row = next(self.rows, None)

    def read(self, now, limit):
        rows = []
        while self.next_row is not None and self.next_row["window_end_s"] <= now and len(rows) < limit:
            rows.append(self.next_row)
            self.next_row = next(self.rows, None)
        return rows


def run_loop(simulation, project, run, rules, settings, args, source, audit, trace, telemetry):
    actuator = SafeActuator(simulation, settings["catalog"], rules, settings, run, audit, trace)
    engine = DecisionEngine(rules)
    collector = None
    if telemetry is not None:
        samples = load_telemetry_settings(project, interval_s=args.sample_interval, enabled=True)
        if "intersection" not in samples.event_types:
            raise ValueError("Adaptive Kafka mode requires intersection telemetry")
        collector = TelemetryCollector(simulation, project, samples, run)
    count = 0

    def observe(step, info, status):
        nonlocal count
        if collector is not None:
            for record in collector.observe(step, info, status):
                telemetry.publish(record)
        if audit.publisher is not None:
            audit.publisher.client.poll(0)
            audit.publisher.check()
        rows = source.read(info.time, settings["max_records_per_step"])
        eligible = [row for row in rows if actuator.accepts_metric(row, info.time)]
        for row in sorted(eligible, key=lambda row: row["window_end_s"]):
            count += 1
            decision = engine.decide(classify_window(row, rules["classification_policy"]))
            actuator.offer(decision, info.time)
        actuator.advance(info.time, allow_apply=status == "running")
        if args.step_delay and status == "running":
            sleep(args.step_delay)

    try:
        result = run_steps(simulation, args.max_steps, observe)
    except (KeyboardInterrupt, OSError, ValueError, InputError, PublishError, *TRACI_ERRORS) as error:
        # The local trail remains available even when the broker failed.
        audit.publisher = None
        try:
            actuator.finish("run_aborted")
            audit.emit("failed", "run_aborted", actuator.now, detail=str(error)[:300])
        except OSError as error:
            print(f"Could not append abort to the local audit: {error}", file=sys.stderr)
        raise
    actuator.finish("simulation_finished")
    audit.emit("finished", "simulation_finished" if count else "no_eligible_metrics",
               result.end, eligible_metric_count=count)
    return result, count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", default="normal")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--run-id", type=UUID)
    parser.add_argument("--max-steps", type=positive_int, default=180)
    parser.add_argument("--sample-interval", type=float)
    parser.add_argument("--step-delay", type=float, default=0, help="Optional pacing in wall-clock seconds per step.")
    parser.add_argument("--bootstrap-servers")
    parser.add_argument("--internal", action="store_true")
    parser.add_argument("--replay-metrics", type=Path, help="Timed WP12 JSONL replay. Uses only local event output.")
    parser.add_argument("--events", type=Path, required=True, help="New JSONL file for the local control audit.")
    parser.add_argument("--phase-trace", type=Path, help="Optional new JSONL file for signal phase changes.")
    args = parser.parse_args()
    if args.replay_metrics and args.run_id is None:
        parser.error("--replay-metrics requires the input run ID")
    if not math.isfinite(args.step_delay) or not 0 <= args.step_delay <= 2:
        parser.error("--step-delay must be between 0 and 2 seconds")

    try:
        config_path = PROJECT_ROOT / Path(os.environ.get("TRAFFIC_CONFIG_PATH") or "config/project.json")
        config = json.loads(config_path.read_text(encoding="utf-8"))
        project = load_project_config(config_path)
        if project.step_seconds != 1:
            raise ValueError("WP15 requires the verified one-second simulation step")
        rules = load_rules(config, project.root)
        settings = dict(config["control"]["actuation"])
        for name in ("max_metric_age_seconds", "request_ttl_seconds", "max_records_per_step"):
            limit = 10000 if name == "max_records_per_step" else 86400
            if type(settings[name]) is not int or not 1 <= settings[name] <= limit:
                raise ValueError(f"Invalid actuation setting: {name}")
        scenario_file = project.scenario_file(args.scenario, args.seed)
        additional, settings["catalog"] = load_catalog(project.root, scenario_file, config, rules)
        run = RunIdentity(args.scenario, args.seed, "adaptive", args.run_id or uuid4())
        with ExitStack() as stack:
            stream = stack.enter_context(args.events.open("x", encoding="utf-8"))
            trace = stack.enter_context(args.phase_trace.open("x", encoding="utf-8")) if args.phase_trace else None
            if args.replay_metrics:
                source, telemetry, publisher = TimedReplay(args.replay_metrics), None, None
            else:
                topics = config["kafka_topics"]
                if len({topics[name] for name in ("raw_telemetry", "intersection_metrics", "control_events")}) != 3:
                    raise ValueError("Raw telemetry, metrics and control events require distinct topics")
                brokers = bootstrap_servers(args.bootstrap_servers, args.internal)
                source = KafkaMetrics(stack, brokers, topics)
                telemetry = stack.enter_context(open_publisher(project.root, brokers, False))
                publisher = stack.enter_context(open_topic_publisher(brokers, topics["control_events"]))
            audit = Audit(stream, run, publisher)
            simulation = stack.enter_context(SumoClient(project, args.scenario, args.seed, gui=False,
                                                        additional_files=additional))
            print(f"Run ID: {run.run_id}", flush=True)
            print(f"SUMO: {simulation.version()}", flush=True)
            result, count = run_loop(simulation, project, run, rules, settings, args, source, audit, trace, telemetry)
            programs = simulation.target_programs()
    except KeyboardInterrupt:
        return 130
    except (InputError, PublishError, SumoError, OSError, ValueError, TypeError, KeyError, ParseError, *TRACI_ERRORS) as error:
        print(f"Adaptive run failed: {error}", file=sys.stderr)
        return 1

    print(f"Simulation time: {result.start:g} -> {result.end:g} s")
    print(f"Eligible metrics: {count}")
    print("Target programs: " + ", ".join(f"{tls}={program}" for tls, program in programs.items()))
    print(f"Status: {result.status}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
