"""Shared Kafka endpoint selection."""

import os


def bootstrap_servers(explicit: str | None, internal: bool) -> str:
    if explicit:
        return explicit
    if internal:
        return os.environ.get("KAFKA_INTERNAL_BOOTSTRAP_SERVERS") or f"kafka:{os.environ.get('KAFKA_INTERNAL_PORT') or 29092}"
    return os.environ.get("KAFKA_BOOTSTRAP_SERVERS") or f"localhost:{os.environ.get('KAFKA_HOST_PORT') or 9092}"
