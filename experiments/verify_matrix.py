"""Check a WP22 manifest and its persisted observations without launching services."""

import argparse
from datetime import datetime
import gzip
import lzma
import json
from pathlib import Path
from uuid import UUID

from experiments.compact_evidence import expanded
from experiments.matrix_inputs import FULL_STEPS, digest, fingerprints
from experiments.wp22_evidence import validate_case
from scripts.wp21_checks import MODES, check
from services.streaming.read_telemetry import load_project_settings


def verify(directory, allow_partial=False):
    with expanded(directory) as restored:
        return verify_files(restored, allow_partial)


def verify_files(directory, allow_partial):
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    protocol = manifest["protocol"]
    config = load_project_settings()
    sim = config["simulation"]
    expected = {(scenario, seed, mode) for scenario in sim["scenario_ids"] for seed in sim["random_seeds"]
                for mode in MODES}
    expected_text = {f"{s}/{n}/{m}" for s, n, m in expected}
    check(protocol["steps"] == FULL_STEPS and protocol["stage"] == "matrix"
          and len(protocol["cases"]) == 18 and set(protocol["cases"]) == set(manifest["cases"]) == expected_text and len(expected_text) == 18,
          "manifest is not the complete planned 18-case design")
    check(protocol["spark"] == "live_both_modes", "Spark was not configured live in both modes")
    protocols = {name: protocol[name] for name in
                 ("steps", "simulation_step_s", "step_delay_s", "sample_every_steps", "window_s", "lateness_s", "spark")}
    seen, finished, pending = set(), {}, []
    pair_inputs = {}
    for key, entry in manifest["cases"].items():
        for attempt in entry["attempts"]:
            run_id = str(UUID(attempt["run_id"]))
            check(run_id not in seen, "a run UUID was reused")
            seen.add(run_id)
            check(key == f"{attempt['scenario']}/{attempt['seed']}/{attempt['mode']}", "attempt identity differs")
        winners = [a for a in entry["attempts"] if a["status"] == "success"]
        check(len(winners) == (entry["status"] == "success"), "unexpected multiple successes or inconsistent status")
        if not winners:
            pending.append(key)
            continue
        case = winners[0]
        folder = (directory / case["directory"]).resolve()
        check(folder.is_relative_to(directory.resolve()), "attempt directory escaped experiment root")
        required = {"commands.json", "result.json", "summary.xml", "trips.xml", "kafka.jsonl.gz",
                    "simulation.log", "ingestion.log", f"spark-{case['mode']}.log",
                    f"checkpoint-{case['mode']}/wp12-query.json"}
        required.update(["raw-local.jsonl"] if case["mode"] == "fixed_time" else ["control.jsonl", "phases.jsonl"])
        check(required <= case["evidence_sha256"].keys(), f"incomplete file hashes: {key}")
        for name, sha in case["evidence_sha256"].items():
            check((folder / name).resolve().is_relative_to(folder), "invalid evidence path")
            check(digest(folder / name) == sha, f"evidence checksum mismatch: {key}/{name}")
        result = json.loads((folder / "result.json").read_text(encoding="utf-8"))
        scenario, seed = case["scenario"], case["seed"]
        pair = f"{scenario}/{seed}"
        input_sha = fingerprints(config, scenario, seed)
        check(input_sha == result["input_sha256"] == protocol["input_sha256"][pair], "pair inputs changed")
        check(result["protocol"] == protocols, "case execution settings differ")
        pair_inputs.setdefault(pair, {})[case["mode"]] = input_sha
        commands = json.loads((folder / "commands.json").read_text(encoding="utf-8"))
        spark = next(row["argv"] for row in commands if row["name"] == f"spark-{case['mode']}")
        check("services.streaming.window_metrics" in spark and "--available-now" not in spark
              and spark[spark.index("--run-id") + 1] == case["run_id"], "Spark command does not match live case")
        check(Path(spark[spark.index("--checkpoint") + 1]).parent.name == folder.name, "checkpoint not case-isolated")
        simulation = next(row["argv"] for row in commands if row["name"] == "simulation")
        expected_module = ("services.producer.run_telemetry" if case["mode"] == "fixed_time"
                           else "services.controller.run_adaptive")
        check(simulation[simulation.index("-m") + 1] == expected_module, "wrong control mode")
        for opt, value in (("--scenario", scenario), ("--seed", seed), ("--max-steps", FULL_STEPS),
                           ("--sample-interval", protocol["sample_every_steps"]),
                           ("--step-delay", protocol["step_delay_s"]), ("--run-id", case["run_id"])):
            check(simulation[simulation.index(opt) + 1] == str(value), f"SUMO argument differs: {key}/{opt}")
        check("--until-end" in simulation and "--replay-metrics" not in simulation, "invalid experiment command")
        with gzip.open(folder / "kafka.jsonl.gz", "rt", encoding="utf-8") as stream:
            snapshot = [json.loads(line) for line in stream]
        start = datetime.fromisoformat(result["simulation_started_at_utc"])
        end = datetime.fromisoformat(result["observation_ended_at_utc"])
        recomputed = validate_case(snapshot, case, folder, start, end, FULL_STEPS)
        check(all(result[name] == item for name, item in recomputed.items()), f"recalculated evidence differs: {key}")
        check(result["traffic"] == case["traffic"], f"manifest traffic summary differs: {key}")
        finished[key] = case["run_id"]
    paired = sum(len(modes) == 2 and modes[MODES[0]] == modes[MODES[1]] for modes in pair_inputs.values())
    if not allow_partial:
        check(len(finished) == 18 and paired == 9, "experiment matrix incomplete")
    return {"verified_cases": finished, "verified_pairs": paired, "pending_cases": pending}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--allow-partial", action="store_true")
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.output, args.allow_partial), ensure_ascii=False, indent=2))
    except (ValueError, TypeError, KeyError, RuntimeError, OSError, StopIteration, IndexError, EOFError, lzma.LZMAError) as error:
        parser.exit(1, f"WP22 verification: {error}\n")


if __name__ == "__main__":
    main()
