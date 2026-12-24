"""Run resumable WP22 matched cases against isolated live standalone services."""

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import gzip
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
from time import monotonic, sleep
from types import SimpleNamespace
from uuid import uuid4
from experiments.matrix_inputs import FULL_STEPS, digest, fingerprints

from experiments.capture import capture
from experiments.wp22_evidence import LATENESS, SAMPLE, WINDOW, expected_window_ends, validate_case
from scripts.wp21_checks import MODES, TLS, check
from scripts.wp21_integration import Harness
from services.producer.run_simulation import step_delay_seconds
from services.streaming.read_telemetry import load_project_settings

PILOT_STEPS = 180
READY_SETTLE_SECONDS = 5


def utc_now():
    return datetime.now(timezone.utc)


def atomic_json(path, payload):
    temp = path.with_name(f".{path.name}.pending")
    with temp.open("w", encoding="utf-8") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    temp.replace(path)
    parent = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(parent)
    finally:
        os.close(parent)


@contextmanager
def lock(directory):
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / ".runner.lock").open("a") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def runtime_fingerprints(args):
    from importlib.metadata import version

    return {
        "python": sys.version.split()[0],
        "pyspark": version("pyspark"), "traci": version("traci"), "sumo": version("eclipse-sumo"),
        "confluent_kafka": version("confluent-kafka"),
        "java": subprocess.check_output(["java", "-version"], stderr=subprocess.STDOUT, text=True, timeout=10).splitlines()[0],
        "kafka": {p.name: digest(p) for p in sorted((args.kafka_home / "libs").glob("kafka_2.13-*.jar"))},
        "clickhouse_binary_sha256": digest(args.clickhouse_bin),
        "spark_connector_jars": {p.name: digest(p) for p in sorted(args.spark_jars.glob("*.jar"))},
        "environment": "standalone_loopback",
    }


def protocol(args, config):
    simulation = config["simulation"]
    check((simulation["duration_seconds"], simulation["step_seconds"]) == (FULL_STEPS, 1),
          "project simulation duration or step differs")
    pairs = [(scenario, seed) for scenario in simulation["scenario_ids"] for seed in simulation["random_seeds"]]
    check(len(pairs) == len(set(pairs)) == 9, "the experiment requires nine distinct pairs")
    cases = [(pairs[0][0], pairs[0][1], "adaptive")] if args.pilot else [
        (scenario, seed, mode) for index, (scenario, seed) in enumerate(pairs)
        for mode in (MODES if index % 2 == 0 else MODES[::-1])]
    return {"stage": "pilot" if args.pilot else "matrix", "steps": PILOT_STEPS if args.pilot else FULL_STEPS,
            "simulation_step_s": 1, "step_delay_s": args.pace, "sample_every_steps": SAMPLE, "window_s": WINDOW,
            "lateness_s": LATENESS, "spark": "live_both_modes", "spark_ready_settle_s": READY_SETTLE_SECONDS,
            "runtime": runtime_fingerprints(args),
            "input_sha256": {f"{s}/{n}": fingerprints(config, s, n) for s, n in pairs},
            "cases": [f"{s}/{n}/{mode}" for s, n, mode in cases]}


class CaseHarness(Harness):
    def __init__(self, args):
        super().__init__(args)
        self.command_log = []

    def start(self, name, args, *, cwd=None, env=None):
        self.command_log.append({"name": name, "argv": list(map(str, args)), "cwd": str(cwd or Path.cwd())})
        atomic_json(self.directory / "commands.json", self.command_log)
        return super().start(name, args, cwd=cwd, env=env)

    def close(self):
        for name in reversed(list(self.processes)):
            self.stop(name)

    def capture(self):
        return capture(SimpleNamespace(kafka_timeout=30, bootstrap_servers=self.broker, internal=False, max_records=150000))

    def wait_for_windows(self, spark, steps):
        from confluent_kafka import Consumer, TopicPartition

        topic = load_project_settings()["kafka_topics"]["intersection_metrics"]
        expected = len(TLS) * len(expected_window_ends(steps))
        consumer = Consumer({"bootstrap.servers": self.broker, "group.id": self.group,
                             "enable.auto.commit": False, "enable.auto.offset.store": False})
        try:
            partitions = consumer.list_topics(topic=topic, timeout=4).topics[topic].partitions

            def high_watermarks():
                high = sum(consumer.get_watermark_offsets(TopicPartition(topic, partition), timeout=2)[1]
                           for partition in partitions)
                return high >= expected

            self.wait("Kafka finalized windows", high_watermarks, spark, 65)
        finally:
            consumer.close()

    def case(self, case, steps):
        self.setup()
        mode = case["mode"]
        spark = self.spark(mode, case["run_id"])
        sleep(READY_SETTLE_SECONDS)
        check(spark.poll() is None, "Spark exited before SUMO startup")
        common = ["--scenario", case["scenario"], "--seed", case["seed"], "--run-id", case["run_id"],
                  "--max-steps", steps, "--sample-interval", SAMPLE, "--step-delay", self.args.pace, "--until-end",
                  "--tripinfo", self.directory / "trips.xml", "--summary", self.directory / "summary.xml"]
        if mode == "fixed_time":
            module = "services.producer.run_telemetry"
            args = ["--kafka", "--jsonl", self.directory / "raw-local.jsonl"]
        else:
            module = "services.controller.run_adaptive"
            args = ["--events", self.directory / "control.jsonl", "--phase-trace", self.directory / "phases.jsonl"]

        start, clock = utc_now(), monotonic()
        simulation = self.start("simulation", [sys.executable, "-m", module, *map(str, (*common, *args))])
        deadline = clock + steps * self.args.pace + 210
        while simulation.poll() is None:
            check(spark.poll() is None, "Spark failed during SUMO")
            check(monotonic() < deadline, "SUMO exceeded its case deadline")
            sleep(0.25)
        simulation_end, simulation_seconds = utc_now(), monotonic() - clock
        check(simulation.returncode == 0, f"SUMO exited {simulation.returncode}; see simulation.log")
        self.wait_for_windows(spark, steps)
        self.stop(f"spark-{mode}")
        end = utc_now()

        snapshot = self.capture()
        with gzip.open(self.directory / "kafka.jsonl.gz", "xt", encoding="utf-8") as stream:
            stream.writelines(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n" for row in snapshot)
        result = validate_case(snapshot, case, self.directory, start, end, steps)
        self.command("ingestion", "infrastructure.clickhouse.ingest", "--group", self.group, "--batch-size", 100,
                     "--idle-exit-seconds", 5, timeout=45)
        for stream, table in (("metrics", "intersection_metrics_unique"), ("control", "control_events_unique")):
            count = int(self.sql(f"SELECT count() FROM traffic_analytics.{table} WHERE run_id=toUUID('{case['run_id']}')"))
            check(count == result["pipeline"]["rates"][stream]["records"], f"ClickHouse {stream} count differs")
        check(self.sql("SELECT count() FROM traffic_analytics.ingestion_rejections_unique") == "0",
              "ClickHouse rejected experiment records")
        result.update(simulation_started_at_utc=start.isoformat(), simulation_ended_at_utc=simulation_end.isoformat(),
                      simulation_process_wall_s=simulation_seconds, observation_ended_at_utc=end.isoformat())
        return result


def run(args, directory):
    config = load_project_settings()
    actual = protocol(args, config)
    path = directory / "manifest.json"
    if path.exists():
        manifest = json.loads(path.read_text(encoding="utf-8"))
        check(manifest["protocol"] == actual, "experiment protocol changed; reuse the original parameters")
    else:
        manifest = {"schema_version": 1, "created_at_utc": utc_now().isoformat(), "protocol": actual,
                    "cases": {key: {"status": "pending", "attempts": []} for key in actual["cases"]}}
        atomic_json(path, manifest)

    pending = [(key, entry) for key, entry in manifest["cases"].items() if entry["status"] != "success"]
    for key, entry in pending[:args.limit]:
        if entry["status"] != "pending":
            check(args.retry, f"{key} has a prior attempt. Inspect its log before invoking --retry.")
            previous = entry["attempts"][-1]
            if previous["status"] == "running":
                # On hard disconnect, a durable validated result may already be present.
                result = directory / previous["directory"] / "result.json"
                if result.is_file():
                    summary = json.loads(result.read_text(encoding="utf-8"))
                    check(summary["pipeline"]["run_id"] == previous["run_id"], "recovery result has wrong UUID")
                    record_success(path, manifest, entry, previous, result.parent, summary)
                    continue
                previous.update(status="incomplete", error="previous runner ended before validation")

        scenario, seed, mode = key.split("/")
        run_id = str(uuid4())
        relative = Path("cases") / f"{scenario}-seed{seed}-{mode}-{run_id}"
        case = {"scenario": scenario, "seed": int(seed), "mode": mode, "run_id": run_id, "directory": str(relative),
                "started_at_utc": utc_now().isoformat(), "status": "running"}
        entry["status"] = "running"
        entry["attempts"].append(case)
        atomic_json(path, manifest)
        print(f"START {key} {run_id}", flush=True)

        settings = SimpleNamespace(**vars(args))
        settings.output = directory / relative
        settings.grafana_home = None
        harness = None
        try:
            harness = CaseHarness(settings)
            success = harness.case(case, actual["steps"])
            check(fingerprints(config, scenario, int(seed)) == actual["input_sha256"][f"{scenario}/{seed}"],
                  "simulation files changed during execution")
            if args.pilot:
                check(success["pipeline"]["latency_s"]["from_newest"]["n"] > 0, "pilot did not verify a real application")
                check(success["controller_reasons"].get("stale_metric", 0) == 0, "pilot saw stale finalized inputs")
            success["input_sha256"] = actual["input_sha256"][f"{scenario}/{seed}"]
            success["protocol"] = {name: actual[name] for name in
                                   ("steps", "simulation_step_s", "step_delay_s", "sample_every_steps",
                                    "window_s", "lateness_s", "spark")}
            atomic_json(harness.directory / "result.json", success)
            record_success(path, manifest, entry, case, harness.directory, success)
            print(f"SUCCESS {key} {run_id} {success['traffic']['arrived']} arrivals, "
                  f"{success['pipeline']['latency_s']['from_newest']['n']} verified applications", flush=True)
        except (Exception, KeyboardInterrupt) as error:
            status = "incomplete" if isinstance(error, KeyboardInterrupt) else "failed"
            entry["status"] = status
            case.update(status=status, error=str(error) or "interrupted", ended_at_utc=utc_now().isoformat())
            atomic_json(path, manifest)
            raise
        finally:
            if harness is not None:
                harness.close()

    total = sum(entry["status"] == "success" for entry in manifest["cases"].values())
    print(f"Verified {total}/{len(actual['cases'])} {actual['stage']} cases", flush=True)


def record_success(path, manifest, entry, attempt, case_dir, result):
    names = ["result.json", "commands.json", "trips.xml", "summary.xml", "kafka.jsonl.gz", "simulation.log",
             "ingestion.log", f"spark-{attempt['mode']}.log"]
    names.append(f"checkpoint-{attempt['mode']}/wp12-query.json")
    names.extend(["raw-local.jsonl"] if attempt["mode"] == "fixed_time" else ["control.jsonl", "phases.jsonl"])
    attempt.update(status="success", ended_at_utc=utc_now().isoformat(), traffic=result["traffic"],
                   evidence_sha256={name: digest(case_dir / name) for name in names})
    entry["status"] = "success"
    atomic_json(path, manifest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--kafka-home", required=True, type=Path)
    parser.add_argument("--clickhouse-bin", required=True, type=Path)
    parser.add_argument("--spark-jars", required=True, type=Path)
    parser.add_argument("--pace", type=step_delay_seconds, default=0.25)
    parser.add_argument("--limit", type=int, default=18, help="Maximum pending cases to attempt during this invocation.")
    parser.add_argument("--pilot", action="store_true", help="Run only the separate 180-second adaptive pilot.")
    parser.add_argument("--retry", action="store_true", help="Record a new attempt after a failed or interrupted case.")
    parser.add_argument("--kafka-port", type=int, default=22092)
    parser.add_argument("--controller-port", type=int, default=22093)
    parser.add_argument("--clickhouse-port", type=int, default=18229)
    parser.add_argument("--clickhouse-native-port", type=int, default=19204)
    parser.add_argument("--grafana-port", type=int, default=13402)
    args = parser.parse_args()
    if not 1 <= args.limit <= 18 or not args.pace:
        parser.error("limit must be 1..18 and pace must be positive")
    for name in ("output", "kafka_home", "clickhouse_bin", "spark_jars"):
        setattr(args, name, getattr(args, name).resolve())

    def interrupt(_signal, _frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, interrupt)
    try:
        with lock(args.output):
            run(args, args.output)
    except KeyboardInterrupt:
        return 130
    except Exception as error:
        print(f"WP22: {error}", file=sys.stderr, flush=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
