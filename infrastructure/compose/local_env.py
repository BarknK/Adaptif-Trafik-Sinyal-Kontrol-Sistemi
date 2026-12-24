"""Create a private local Compose env file or assign a fresh run UUID."""

import argparse
from hashlib import sha256
import os
from pathlib import Path
from secrets import token_hex
from tempfile import NamedTemporaryFile
from uuid import uuid4


def initialize(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    run_id = str(uuid4())
    reader = token_hex(24)
    settings = {
        "TRAFFIC_RUN_ID": run_id,
        "TRAFFIC_CLICKHOUSE_PASSWORD": token_hex(24),
        "GRAFANA_CLICKHOUSE_PASSWORD": reader,
        "GRAFANA_CLICKHOUSE_PASSWORD_SHA256": sha256(reader.encode()).hexdigest(),
        "GF_SECURITY_ADMIN_PASSWORD": token_hex(24),
        "GF_SECURITY_SECRET_KEY": token_hex(32),
        "TRAFFIC_SCENARIO": "normal",
        "TRAFFIC_SEED": 42,
        "TRAFFIC_MAX_STEPS": 145,
        "TRAFFIC_SAMPLE_SECONDS": 5,
        "TRAFFIC_STEP_DELAY": 0.45,
        "TRAFFIC_LATENESS_SECONDS": 5,
        "KAFKA_HOST_PORT": 9092,
        "KAFKA_INTERNAL_PORT": 29092,
        "KAFKA_CONTROLLER_PORT": 29093,
        "GRAFANA_HOST_PORT": 3000,
    }
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600),
                   "w", encoding="utf-8", newline="\n") as output:
        output.writelines(f"{key}={value}\n" for key, value in settings.items())
    return run_id


def new_run(path):
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    keys = [i for i, line in enumerate(lines) if line.partition("=")[0].strip() == "TRAFFIC_RUN_ID"]
    if len(keys) != 1:
        raise ValueError("Expected exactly one TRAFFIC_RUN_ID in the existing env file")
    run_id = str(uuid4())
    lines[keys[0]] = f"TRAFFIC_RUN_ID={run_id}"
    temporary = NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n",
                                   dir=path.parent, prefix=".compose-env-", delete=False)
    draft = Path(temporary.name)
    try:
        with temporary:
            temporary.write("\n".join(lines) + "\n")
        draft.replace(path)
    finally:
        draft.unlink(missing_ok=True)
    return run_id


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("init", "new-run"))
    parser.add_argument("--file", type=Path, default=Path(".local/compose.env"))
    args = parser.parse_args()
    try:
        run_id = (initialize if args.action == "init" else new_run)(args.file)
    except (OSError, ValueError) as error:
        parser.exit(1, f"Compose env: {error}\n")
    print(f"TRAFFIC_RUN_ID={run_id}")


if __name__ == "__main__":
    main()
