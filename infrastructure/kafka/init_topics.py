"""Create missing project topics and verify existing Kafka topic settings."""

import argparse
import sys

from confluent_kafka import KafkaException
from confluent_kafka.admin import AdminClient

from .admin import KafkaSetupError, add_connection_arguments, connect_settings, initialize_topics


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    add_connection_arguments(parser)
    args = parser.parse_args(argv)
    try:
        config, specs = connect_settings(args)
        admin = AdminClient(config)
        created = initialize_topics(admin, specs, args.timeout)
    except (KafkaException, KafkaSetupError, ValueError, TimeoutError) as error:
        print(f"Topic initialization failed: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130

    for spec in specs:
        status = "created and verified" if spec.name in created else "already present and verified"
        print(f"{spec.name}: {status} ({spec.partitions} partitions, RF={spec.replication_factor}, "
              f"retention.ms={spec.retention_ms})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
