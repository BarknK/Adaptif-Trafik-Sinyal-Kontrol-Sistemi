"""Replay WP13 JSON Lines in run/intersection/simulation-window order."""

import argparse
import json
from pathlib import Path
import sys
from xml.etree.ElementTree import ParseError

from services.streaming.read_telemetry import ROOT, load_project_settings
from .decision import DecisionEngine, load_rules


def read_records(stream):
    for line in stream:
        if not line.strip():
            continue
        try:
            yield json.loads(line)
        except (ValueError, RecursionError):
            yield None


def replay_key(record):
    row = record if isinstance(record, dict) else {}
    run, intersection = (row.get(name) for name in ("run_id", "intersection_id"))
    start = row.get("window_start_s")
    return (run if isinstance(run, str) else "", intersection if isinstance(intersection, str) else "",
            start if type(start) is int else -1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, help="Read WP13 JSON Lines from this file. Default: stdin.")
    args = parser.parse_args()
    try:
        engine = DecisionEngine(load_rules(load_project_settings(), ROOT))
        if args.input is None:
            records = sorted(read_records(sys.stdin), key=replay_key)
        else:
            with args.input.open(encoding="utf-8") as stream:
                records = sorted(read_records(stream), key=replay_key)
        for record in records:
            print(json.dumps(engine.decide(record), allow_nan=False))
    except (OSError, ValueError, TypeError, KeyError, ParseError) as error:
        print(f"Decision replay failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
