"""Run one isolated, paced fixed/adaptive integration pair using standalone services."""

import argparse
from base64 import b64encode, urlsafe_b64encode
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import secrets
import signal
import socket
import subprocess
import sys
from time import monotonic, sleep
from types import SimpleNamespace
from urllib.request import Request, urlopen
from uuid import uuid4
from xml.etree import ElementTree as ET

from experiments.capture import capture
from infrastructure.grafana.smoke import request
from scripts.wp21_checks import MODES, TLS, WINDOW_ENDS, check, jsonl, pair
from services.producer.run_simulation import step_delay_seconds
from services.streaming.read_telemetry import load_project_settings


class Harness:
    def __init__(self, args):
        self.args = args
        self.directory = args.output.resolve()
        self.directory.mkdir(parents=True, exist_ok=False)
        self.processes = {}
        self.matrix = []
        self.broker = f"127.0.0.1:{args.kafka_port}"
        self.clickhouse = f"http://127.0.0.1:{args.clickhouse_port}"
        self.grafana = f"http://127.0.0.1:{args.grafana_port}"
        self.group = f"wp21-{uuid4()}"
        self.env = os.environ.copy()
        self.env.update(KAFKA_BOOTSTRAP_SERVERS=self.broker, CLICKHOUSE_URL=self.clickhouse,
                        CLICKHOUSE_DATABASE="traffic_analytics", CLICKHOUSE_USER="default", CLICKHOUSE_PASSWORD="",
                        TRAFFIC_CONFIG_PATH="config/project.json",
                        SPARK_LOCAL_IP="127.0.0.1", TRAFFIC_SPARK_KAFKA_JAR_DIR=str(args.spark_jars),
                        PYSPARK_SUBMIT_ARGS="--master local[2] --conf spark.sql.shuffle.partitions=3 "
                                            "--conf spark.ui.enabled=false pyspark-shell",
                        KAFKA_HEAP_OPTS="-Xms128m -Xmx256m", PYTHONDONTWRITEBYTECODE="1")

    def record(self, test, status, evidence):
        row = dict(test=test, status=status, evidence=evidence)
        self.matrix.append(row)
        print(json.dumps(row, ensure_ascii=False), flush=True)
        temporary = self.directory / "matrix.json.tmp"
        temporary.write_text(json.dumps(self.matrix, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary.replace(self.directory / "matrix.json")

    def start(self, name, args, *, cwd=None, env=None):
        with (self.directory / f"{name}.log").open("xb") as log:
            process = subprocess.Popen(args, env=env or self.env, cwd=cwd, stdout=log,
                                       stderr=subprocess.STDOUT, start_new_session=True)
        self.processes[name] = process
        return process

    def stop(self, name):
        process = self.processes.get(name)
        if process is None or process.poll() is not None:
            return
        os.killpg(process.pid, signal.SIGTERM)
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=5)

    def command(self, name, module, *args, timeout=120, expected=0):
        process = self.start(name, [sys.executable, "-m", module, *map(str, args)])
        try:
            actual = process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            self.stop(name)
            raise TimeoutError(f"{name} exceeded {timeout}s, see {name}.log") from None
        check(actual == expected, f"{name} exited {actual}, expected {expected}. See {name}.log")
        return (self.directory / f"{name}.log").read_text(encoding="utf-8")

    def wait(self, label, test, process, timeout):
        deadline = monotonic() + timeout
        while monotonic() < deadline:
            check(process.poll() is None, f"{label} process exited before ready")
            try:
                value = test()
                if value:
                    return value
            except OSError:
                pass
            sleep(0.3)
        raise TimeoutError(f"{label} not ready after {timeout}s")

    def setup(self):
        ports = (self.args.kafka_port, self.args.controller_port, self.args.clickhouse_port,
                 self.args.clickhouse_native_port, self.args.grafana_port)
        check(len(set(ports)) == len(ports), "ports must be distinct")
        for port in ports:
            with closing(socket.socket()) as probe:
                probe.bind(("127.0.0.1", port))
        props = self.directory / "kafka.properties"
        controller = f"127.0.0.1:{self.args.controller_port}"
        props.write_text(f"""process.roles=broker,controller
node.id=1
controller.quorum.bootstrap.servers={controller}
listeners=PLAINTEXT://{self.broker},CONTROLLER://{controller}
advertised.listeners=PLAINTEXT://{self.broker},CONTROLLER://{controller}
controller.listener.names=CONTROLLER
listener.security.protocol.map=CONTROLLER:PLAINTEXT,PLAINTEXT:PLAINTEXT
inter.broker.listener.name=PLAINTEXT
log.dirs={self.directory / 'broker-data'}
offsets.topic.replication.factor=1
offsets.topic.num.partitions=5
transaction.state.log.replication.factor=1
transaction.state.log.min.isr=1
group.initial.rebalance.delay.ms=0
auto.create.topics.enable=false
""")
        cluster_id = urlsafe_b64encode(uuid4().bytes).decode().rstrip("=")
        formatter = self.start("kafka-format", [self.args.kafka_home / "bin/kafka-storage.sh", "format",
                                                "--standalone", "-t", cluster_id, "-c", props])
        check(formatter.wait(timeout=35) == 0, "Kafka format failed")
        self.start("kafka", [self.args.kafka_home / "bin/kafka-server-start.sh", props])
        self.command("kafka-init", "infrastructure.kafka.init_topics", "--timeout", "25", timeout=35)
        self.command("kafka-smoke", "infrastructure.kafka.smoke_test", "--timeout", "15", timeout=40)
        self.record("kafka_standalone", "PASS", "KRaft, topics and independent probe round trip")

        clickhouse_dir = self.directory / "clickhouse"
        clickhouse_dir.mkdir()
        process = self.start("clickhouse", [self.args.clickhouse_bin, "server", "--config-file",
                             Path("infrastructure/clickhouse/server-local.xml").resolve(), "--",
                             f"--http_port={self.args.clickhouse_port}", f"--tcp_port={self.args.clickhouse_native_port}"],
                             cwd=clickhouse_dir)
        self.wait("ClickHouse", lambda: self.sql("SELECT 1") == "1", process, 30)
        self.command("clickhouse-init", "infrastructure.clickhouse.ingest", "--init-only", timeout=30)

    def sql(self, query):
        with urlopen(Request(self.clickhouse, data=query.encode()), timeout=8) as response:
            return response.read().decode().strip()

    def spark(self, mode, run_id, available_now=False):
        command = [sys.executable, "-m", "services.streaming.window_metrics",
                   "--run-id", run_id, "--checkpoint", self.directory / f"checkpoint-{mode}",
                   "--lateness-seconds", "5"]
        if available_now:
            return self.start(f"spark-{mode}-available", [*command, "--available-now"])
        marker = self.directory / f"ready-{mode}"
        process = self.start(f"spark-{mode}", [*command, "--ready-file", marker])
        self.wait("Spark query", marker.exists, process, 65)
        return process

    def snapshot(self):
        return capture(SimpleNamespace(kafka_timeout=30, bootstrap_servers=self.broker, internal=False, max_records=5000))

    def drain_windows(self, process, mode, run_id):
        expected = {(tls, end) for tls in TLS for end in WINDOW_ENDS}

        def complete():
            rows = self.snapshot()
            windows = {(item["record"]["intersection_id"], item["record"]["window_end_s"])
                       for item in rows if item["stream"] == "metrics" and item["record"]["run_id"] == run_id}
            return expected <= windows

        self.wait("Spark finalized windows", complete, process, 60)
        self.stop(f"spark-{mode}")

    def run_pair(self):
        ids = {mode: str(uuid4()) for mode in MODES}
        config = load_project_settings()["simulation"]
        scenario = Path(config["sumo_config_pattern"].format(scenario="normal", seed=42))
        routes = ET.parse(scenario).find("./input/route-files").get("value")
        paths = [Path(config["network_file"]), scenario, *(scenario.parent / p for p in routes.split(","))]
        fingerprints = {str(p): sha256(p.read_bytes()).hexdigest() for p in paths}
        start = datetime.now(timezone.utc)
        common = ["--scenario", "normal", "--seed", "42", "--max-steps", "145", "--sample-interval", "5",
                  "--step-delay", str(self.args.pace)]
        fixed = self.spark("fixed_time", ids["fixed_time"])
        self.command("baseline", "services.producer.run_telemetry", "--run-id", ids["fixed_time"], *common,
                     "--kafka", "--jsonl", self.directory / "baseline.jsonl", timeout=380)
        self.drain_windows(fixed, "fixed_time", ids["fixed_time"])
        adaptive = self.spark("adaptive", ids["adaptive"])
        self.command("adaptive", "services.controller.run_adaptive", "--run-id", ids["adaptive"], *common,
                     "--events", self.directory / "control.jsonl", "--phase-trace", self.directory / "phases.jsonl",
                     timeout=380)
        self.drain_windows(adaptive, "adaptive", ids["adaptive"])
        end = datetime.now(timezone.utc)
        original = self.snapshot()
        path = self.directory / "source.jsonl"
        with path.open("x", encoding="utf-8") as stream:
            stream.writelines(json.dumps(row, ensure_ascii=False) + "\n" for row in original)
        details = pair(original, ids, self.directory)
        check(fingerprints == {str(p): sha256(p.read_bytes()).hexdigest() for p in paths}, "simulation input changed")
        details.update(run_ids=ids, input_sha256=fingerprints, steps=145, sample_every_steps=5, step_delay=self.args.pace, spark="live_both_modes")
        self.record("matched_pair", "PASS", details)
        self.measurements(ids, start, end, path, details)
        self.check_spark_restart(ids["fixed_time"], original)
        self.ingestion(ids, original, details)

    def measurements(self, ids, start, end, path, details):
        for mode in MODES:
            audit = ["--expected-raw-jsonl", self.directory / "baseline.jsonl"] if mode == "fixed_time" else []
            out = self.command(f"measurement-{mode}", "experiments.measure_pipeline", "--run-id", ids[mode],
                               "--control-mode", mode, "--from-utc", start.isoformat(), "--to-utc", end.isoformat(),
                               "--first-step", 1, "--last-step", 145, "--sample-every-steps", 5,
                               "--snapshot", path, *audit)
            report = json.loads(out)
            check(report["rates"]["raw"]["records"] == details["raw_counts"][mode], "raw WP19 rate count differs")
            check(all(v["observed_samples"] == v["expected_samples"] == 29 for v in report["continuity"].values()),
                  "WP19 continuity not complete")
            expected = len(details["applied"]) if mode == "adaptive" else 0
            check(report["latency_s"]["from_newest"]["n"] == expected, "WP19 verified-applies mismatch")
        self.record("measurements", "PASS", "29/29 samples per TLS/mode and latency only for verified adaptive applications")

    def check_spark_restart(self, run_id, original):
        query = [sys.executable, "-m", "services.streaming.window_metrics", "--run-id", run_id,
                 "--checkpoint", self.directory / "checkpoint-fixed_time", "--lateness-seconds", "5", "--available-now"]
        check(self.start("spark-checkpoint-restart", query).wait(timeout=80) == 0, "checkpoint restart failed")

        def observed(rows):
            return {(r["partition"], r["offset"]) for r in rows
                    if r["stream"] == "metrics" and r["record"]["run_id"] == run_id}

        check(observed(original) == observed(self.snapshot()), "baseline checkpoint republished metrics")
        self.record("spark_restart", "PASS", "same checkpoint, no new fixed-time metric offsets")

    def ingestion(self, ids, snapshot, details):
        from confluent_kafka import Producer

        def drain(name):
            raw = self.command(name, "infrastructure.clickhouse.ingest", "--group", self.group,
                               "--idle-exit-seconds", "7", "--batch-size", "100", timeout=45)
            return sum(sum(json.loads(line)["rows"].values()) for line in raw.splitlines() if line.startswith("{"))

        tables = {"metrics": "intersection_metrics_unique", "control": "control_events_unique"}

        def logical_counts():
            counts = {}
            for stream, table in tables.items():
                for mode in MODES:
                    counts[stream, mode] = int(self.sql(f"SELECT count() FROM traffic_analytics.{table} "
                                                       f"WHERE run_id=toUUID('{ids[mode]}')"))
            return counts

        expected = {("metrics", m): details["metric_counts"][m] for m in MODES}
        expected.update({("control", "fixed_time"): 0, ("control", "adaptive"): sum(details["control_by_status"].values())})
        physical_count = sum(row["stream"] in tables for row in snapshot)
        check(drain("ingest-first") == physical_count, "initial ingestion batch count differs")
        check(logical_counts() == expected, "ClickHouse view counts differ")
        proposal = self.sql("SELECT count() FROM traffic_analytics.control_events_unique WHERE status='proposed'")
        check(int(proposal) > 0, "ClickHouse lost proposals")
        applied_sql = self.sql(
            "SELECT toString(event_id) AS event_id, source_metric_id, intersection_id, new_program "
            "FROM traffic_analytics.control_events_unique WHERE status='applied' FORMAT JSONEachRow"
        )
        applied_pairs = {(r["event_id"], r["source_metric_id"], r["intersection_id"], r["new_program"])
                         for r in map(json.loads, applied_sql.splitlines())}
        check(applied_pairs == {(r["event_id"], r["metric_id"], r["tls"], r["program"]) for r in details["applied"]},
              "ClickHouse applied provenance mismatch")
        duplicate = next(r for r in snapshot if r["stream"] == "metrics")
        invalid = load_project_settings()["kafka_topics"]["control_events"]
        producer = Producer({"bootstrap.servers": self.broker})
        producer.produce(duplicate["topic"], json.dumps(duplicate["record"]).encode())
        producer.produce(invalid, b"{broken")
        check(producer.flush(10) == 0, "failed to publish the duplicate/invalid probe")
        check(drain("ingest-restart") == 2, "consumer group did not resume at the two new messages")
        check(logical_counts() == expected, "deduplicated counts inflated on restart")
        check(self.sql("SELECT count() FROM traffic_analytics.ingestion_rejections_unique") == "1", "bad input not quarantined")
        self.record("clickhouse_restart_input", "PASS", "same ingest group resumed two new messages, one rejection, logical counts unchanged")

    def dashboard(self):
        if self.args.grafana_home is None:
            self.record("grafana_provision", "SKIP", "no standalone Grafana supplied")
            self.record("grafana_datasource", "SKIP", "no standalone Grafana supplied")
            return
        env = self.env.copy()
        plugins = self.directory / "empty-plugins"
        plugins.mkdir()
        env.update(
            GRAFANA_HOME=str(self.args.grafana_home), GF_PATHS_PLUGINS=str(plugins),
            GF_PATHS_DATA=str(self.directory / "grafana-data"), GF_SERVER_HTTP_PORT=str(self.args.grafana_port),
            GF_SECURITY_ADMIN_PASSWORD=secrets.token_hex(24), GF_SECURITY_SECRET_KEY=secrets.token_hex(32),
            GRAFANA_CLICKHOUSE_PASSWORD=secrets.token_hex(24), GRAFANA_CLICKHOUSE_PORT=str(self.args.clickhouse_native_port),
            GF_PLUGINS_PREINSTALL_DISABLED="true",
        )
        process = self.start("grafana", ["bash", "infrastructure/grafana/start-local.sh"], env=env)
        auth = b64encode(f"admin:{env['GF_SECURITY_ADMIN_PASSWORD']}".encode()).decode()

        def provisioned():
            try:
                return request(self.grafana, auth, "/api/dashboards/uid/golcuk-d130-traffic")
            except ValueError:
                return None

        panel = self.wait("Grafana dashboard", provisioned, process, 50)
        check(panel["meta"]["provisioned"] and len(panel["dashboard"]["panels"]) == 6, "dashboard not provisioned")
        ds = request(self.grafana, auth, "/api/datasources/uid/traffic-clickhouse")
        check(ds["readOnly"] and ds["secureJsonFields"]["password"], "Grafana data source configuration missing")
        self.record("grafana_provision", "PASS", "live API returned six panels and the configured datasource UID")
        self.stop("grafana")
        self.record("grafana_datasource", "SKIP", "standalone harness provisions the dashboard; run plugin queries on a supported host")

    def check_missing_broker(self):
        self.stop("kafka")
        output = self.command("missing-broker", "services.controller.run_adaptive",
                              "--events", self.directory / "missing-broker-events.jsonl",
                              "--max-steps", 1, expected=1, timeout=20)
        check("Kafka readiness timed out" in output and "Run ID:" not in output, "missing broker did not fail closed")
        self.record("missing_broker", "PASS", "adaptive job failed before starting SUMO at the bounded broker deadline")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--kafka-home", type=Path, required=True)
    parser.add_argument("--clickhouse-bin", type=Path, required=True)
    parser.add_argument("--spark-jars", type=Path, required=True)
    parser.add_argument("--grafana-home", type=Path)
    parser.add_argument("--pace", type=step_delay_seconds, default=0.50)
    parser.add_argument("--kafka-port", type=int, default=20092)
    parser.add_argument("--controller-port", type=int, default=20093)
    parser.add_argument("--clickhouse-port", type=int, default=18129)
    parser.add_argument("--clickhouse-native-port", type=int, default=19104)
    parser.add_argument("--grafana-port", type=int, default=13302)
    args = parser.parse_args()
    for name in ("kafka_home", "clickhouse_bin", "spark_jars", "grafana_home"):
        value = getattr(args, name)
        if value is not None:
            setattr(args, name, value.resolve())
    try:
        run = Harness(args)
    except OSError as error:
        parser.exit(1, f"Cannot create the integration output: {error}\n")
    try:
        run.setup()
        run.run_pair()
        run.dashboard()
        run.check_missing_broker()
        run.record("docker_runtime", "SKIP", "use docs/COMPOSE_STACK.md on a Docker host")
    except (ValueError, OSError, RuntimeError, StopIteration, KeyError, subprocess.TimeoutExpired) as error:
        run.record("standalone", "FAIL", str(error))
        return 1
    finally:
        for name in reversed(list(run.processes)):
            run.stop(name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
