"""Kafka administration tests with fake broker responses."""

from concurrent.futures import Future
from pathlib import Path
from types import SimpleNamespace
import os
import unittest
from unittest.mock import Mock, patch

from confluent_kafka import KafkaError, KafkaException

from infrastructure.kafka.admin import (
    KafkaSetupError, bootstrap_servers, create_topics, initialize_topics, load_topics,
)

PROJECT = Path(__file__).resolve().parents[2]


def completed(value=None, error=None):
    future = Future()
    if error is None:
        future.set_result(value)
    else:
        future.set_exception(error)
    return future


def metadata(specs):
    return SimpleNamespace(
        brokers={1: object()}, controller_id=1,
        topics={
            spec.name: SimpleNamespace(error=None, partitions={
                index: SimpleNamespace(leader=1, replicas=[1]) for index in range(spec.partitions)
            }) for spec in specs
        },
    )


class KafkaAdminTests(unittest.TestCase):
    def setUp(self):
        self.specs = load_topics(PROJECT / "config/project.json")
        self.admin = Mock()

    def provide_configs(self, wrong_retention=False):
        settings = {spec.name: spec.configs for spec in self.specs}
        if wrong_retention:
            settings[self.specs[0].name]["retention.ms"] = "10"
        self.admin.describe_configs.side_effect = lambda resources, **_: {
            resource: completed({key: SimpleNamespace(value=value) for key, value in settings[resource.name].items()})
            for resource in resources
        }

    def test_all_configured_topics_and_host_internal_defaults(self):
        self.assertEqual(len(self.specs), 3)
        self.assertTrue(all(spec.replication_factor == 1 for spec in self.specs))
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(bootstrap_servers(None, False), "localhost:9092")
            self.assertEqual(bootstrap_servers(None, True), "kafka:29092")
        with patch.dict(os.environ, {"KAFKA_HOST_PORT": "19092", "KAFKA_INTERNAL_PORT": "39092"}, clear=True):
            self.assertEqual(bootstrap_servers(None, False), "localhost:19092")
            self.assertEqual(bootstrap_servers(None, True), "kafka:39092")
            self.assertEqual(bootstrap_servers("example:9099", True), "example:9099")
        with patch.dict(os.environ, {"KAFKA_BOOTSTRAP_SERVERS": "localhost:9098",
                                    "KAFKA_INTERNAL_BOOTSTRAP_SERVERS": "kafka:30992"}, clear=True):
            self.assertEqual(bootstrap_servers(None, False), "localhost:9098")
            self.assertEqual(bootstrap_servers(None, True), "kafka:30992")

    def test_creates_only_missing_topics_and_second_run_is_idempotent(self):
        self.provide_configs()
        all_topics = metadata(self.specs)
        self.admin.list_topics.side_effect = [metadata(self.specs[:1]), all_topics, all_topics, all_topics]
        self.admin.create_topics.return_value = {spec.name: completed() for spec in self.specs[1:]}
        self.assertEqual(initialize_topics(self.admin, self.specs, 1), {spec.name for spec in self.specs[1:]})
        self.assertEqual(initialize_topics(self.admin, self.specs, 1), set())
        self.admin.create_topics.assert_called_once()
        submitted = self.admin.create_topics.call_args.args[0]
        self.assertEqual([topic.topic for topic in submitted], [spec.name for spec in self.specs[1:]])

    def test_concurrent_topic_creation_is_accepted_only_for_project_bootstrap(self):
        spec = self.specs[0]
        self.admin.create_topics.return_value = {
            spec.name: completed(error=KafkaException(KafkaError(KafkaError.TOPIC_ALREADY_EXISTS)))
        }
        self.assertEqual(create_topics(self.admin, (spec,), allow_existing=True), set())
        with self.assertRaises(KafkaSetupError):
            create_topics(self.admin, (spec,))

    def test_existing_mismatched_topics_are_preserved(self):
        self.provide_configs(wrong_retention=True)
        self.admin.list_topics.return_value = metadata(self.specs)
        with self.assertRaisesRegex(KafkaSetupError, "retention.ms expected .* found 10"):
            initialize_topics(self.admin, self.specs, 1)
        self.admin.create_topics.assert_not_called()
        self.admin.delete_topics.assert_not_called()
        self.admin.alter_configs.assert_not_called()


if __name__ == "__main__":
    unittest.main()
