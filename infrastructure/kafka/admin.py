"""Project Kafka configuration, bounded readiness and topic verification."""

from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import time

from confluent_kafka import KafkaError, KafkaException
from confluent_kafka.admin import AdminClient, ConfigResource, NewTopic, ResourceType

PROJECT_ROOT = Path(__file__).resolve().parents[2]
TOPIC_KEYS = {"raw_telemetry", "intersection_metrics", "control_events"}
RPC_TIMEOUT_S = 8


class KafkaSetupError(RuntimeError):
    """Broker connectivity or project topic configuration failed."""


@dataclass(frozen=True)
class TopicSpec:
    name: str
    partitions: int
    replication_factor: int
    retention_ms: int

    @property
    def configs(self) -> dict[str, str]:
        return {"cleanup.policy": "delete", "retention.ms": str(self.retention_ms)}


def load_topics(path: Path) -> tuple[TopicSpec, ...]:
    config = json.loads(path.read_text(encoding="utf-8"))
    names = config["kafka_topics"]
    settings = config["kafka"]["topic_settings"]
    if names.keys() != TOPIC_KEYS or settings.keys() != TOPIC_KEYS:
        raise ValueError("Kafka topic names and settings must cover all three project topic keys.")

    specs = []
    for key, name in names.items():
        if type(name) is not str or not re.fullmatch(r"[A-Za-z0-9._-]{1,249}", name) or name in {".", ".."}:
            raise ValueError(f"Invalid topic name for {key}: {name!r}")
        options = settings[key]
        values = [options[field] for field in ("partitions", "replication_factor", "retention_ms")]
        if any(type(value) is not int or value < 1 for value in values) or values[1] != 1:
            raise ValueError(f"Invalid partition, replication or retention settings for {name}. Require RF=1.")
        specs.append(TopicSpec(name, *values))
    if len({topic.name for topic in specs}) != len(specs):
        raise ValueError("Each project topic must have a distinct Kafka name.")
    return tuple(specs)


def add_connection_arguments(parser) -> None:
    parser.add_argument("--config", type=Path, default=Path(os.environ.get("TRAFFIC_CONFIG_PATH") or
                                                            PROJECT_ROOT / "config/project.json"))
    parser.add_argument("--bootstrap-servers", help="Override the local or internal Kafka bootstrap endpoint.")
    parser.add_argument("--internal", action="store_true", help="Use the Compose-network bootstrap endpoint.")
    parser.add_argument("--timeout", type=float, default=os.environ.get("KAFKA_READY_TIMEOUT_SECONDS") or "45",
                        help="Readiness deadline in seconds (default: 45).")


def bootstrap_servers(explicit: str | None, internal: bool) -> str:
    if explicit:
        return explicit
    if internal:
        return os.environ.get("KAFKA_INTERNAL_BOOTSTRAP_SERVERS") or f"kafka:{os.environ.get('KAFKA_INTERNAL_PORT') or 29092}"
    return os.environ.get("KAFKA_BOOTSTRAP_SERVERS") or f"localhost:{os.environ.get('KAFKA_HOST_PORT') or 9092}"


def connect_settings(args) -> tuple[dict, tuple[TopicSpec, ...]]:
    if not 0 < args.timeout < float("inf"):
        raise ValueError("Readiness timeout must be positive and finite.")
    path = args.config if args.config.is_absolute() else PROJECT_ROOT / args.config
    try:
        topics = load_topics(path)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise KafkaSetupError(f"Cannot read Kafka topics from {path}: {error}") from error
    return {
        "bootstrap.servers": bootstrap_servers(args.bootstrap_servers, args.internal),
        "socket.connection.setup.timeout.ms": 3000,
        "socket.timeout.ms": RPC_TIMEOUT_S * 1000,
        "log_level": 0,
    }, topics


def wait_for_metadata(admin: AdminClient, timeout: float, topics: tuple[str, ...] = ()):
    deadline = time.monotonic() + timeout
    detail = "No broker metadata received."
    while (remaining := deadline - time.monotonic()) > 0:
        try:
            metadata = admin.list_topics(timeout=min(3.0, remaining))
            if metadata.brokers and metadata.controller_id >= 0:
                unavailable = []
                for name in topics:
                    topic = metadata.topics.get(name)
                    if topic is None or topic.error or not topic.partitions or any(
                        partition.leader < 0 for partition in topic.partitions.values()
                    ):
                        unavailable.append(name)
                if not unavailable:
                    return metadata
                detail = "Unavailable topics or partition leaders: " + ", ".join(unavailable)
            else:
                detail = "Broker or KRaft controller is not ready."
        except KafkaException as error:
            detail = str(error)
        time.sleep(min(0.25, max(0, deadline - time.monotonic())))
    raise KafkaSetupError(f"Kafka readiness timed out after {timeout:g} s. {detail}")


def create_topics(admin: AdminClient, specs: tuple[TopicSpec, ...], *, allow_existing: bool = False) -> set[str]:
    if not specs:
        return set()
    new = [NewTopic(spec.name, spec.partitions, spec.replication_factor, config=spec.configs) for spec in specs]
    futures = admin.create_topics(new, operation_timeout=RPC_TIMEOUT_S, request_timeout=RPC_TIMEOUT_S)
    created = set()
    for name, future in futures.items():
        try:
            future.result(timeout=RPC_TIMEOUT_S + 1)
            created.add(name)
        except KafkaException as error:
            if not allow_existing or error.args[0].code() != KafkaError.TOPIC_ALREADY_EXISTS:
                raise KafkaSetupError(f"Could not create the topic {name}: {error}") from error
    return created


def verify_topics(admin: AdminClient, specs: tuple[TopicSpec, ...], timeout: float):
    metadata = wait_for_metadata(admin, timeout, tuple(spec.name for spec in specs))
    resources = [ConfigResource(ResourceType.TOPIC, spec.name) for spec in specs]
    configs = admin.describe_configs(resources, request_timeout=RPC_TIMEOUT_S)
    differences = []
    for spec, resource in zip(specs, resources):
        actual = metadata.topics[spec.name].partitions
        if len(actual) != spec.partitions:
            differences.append(f"{spec.name}: partitions expected {spec.partitions}, found {len(actual)}")
        for number, partition in sorted(actual.items()):
            if len(partition.replicas) != spec.replication_factor:
                differences.append(f"{spec.name}[{number}]: RF expected {spec.replication_factor}, "
                                   f"found {len(partition.replicas)}")
        actual_configs = configs[resource].result(timeout=RPC_TIMEOUT_S + 1)
        for key, expected in spec.configs.items():
            current = actual_configs[key].value if key in actual_configs else None
            if current != expected:
                differences.append(f"{spec.name}: {key} expected {expected}, found {current}")
    if differences:
        raise KafkaSetupError("Topic configuration mismatch. Existing topics were kept.\n" + "\n".join(differences))
    return metadata


def initialize_topics(admin: AdminClient, specs: tuple[TopicSpec, ...], timeout: float) -> set[str]:
    metadata = wait_for_metadata(admin, timeout)
    missing = tuple(spec for spec in specs if spec.name not in metadata.topics)
    created = create_topics(admin, missing, allow_existing=True)
    verify_topics(admin, specs, timeout)
    return created
