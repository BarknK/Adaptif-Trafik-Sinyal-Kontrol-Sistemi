"""Read the delivered WP22 ledger and calculate descriptive paired statistics."""

from datetime import datetime
from hashlib import sha256
from itertools import product
import json
from math import ceil, isclose, isfinite
from pathlib import Path
from statistics import mean, stdev
from uuid import UUID

SCENARIOS = {
    "normal": "Normal",
    "main_road_surge": "Ana yol artışı",
    "side_road_surge": "Yan yol artışı",
}
SEEDS = (42, 123, 456)
MODES = ("fixed_time", "adaptive")
TLS = ("1625834504", "5553356464", "donanma_joined")
MANIFEST_SHA256 = "74943f0af6b9032515e913f0a6ef3ce9bb2ce1b9cf3142de02011ad44bfe5b97"
ARCHIVE_SHA256 = "9eff0babb433fdf6d67d443ee5f6c57fe0eb0b0cb138e5867674955b5a0ef823"
TRAFFIC = {
    "waiting_s": ("Yolculuk beklemesi", "sn/araç"),
    "queue_m": ("Kavşak kuyruğu", "m/kavşak örneği"),
    "trip_s": ("Seyahat süresi", "sn/araç"),
    "throughput": ("Varış hızı", "araç/sim. saati"),
    "speed_mps": ("Yolculuk hızı", "m/sn"),
    "stops": ("Duruş sayısı", "duruş/araç"),
}
SYSTEM = {
    "raw_rate": ("Ham Kafka hızı", "kayıt/sn"),
    "metrics_rate": ("Pencere yayım hızı", "kayıt/sn"),
    "control_rate": ("Kontrol olay hızı", "kayıt/sn"),
    "continuity_pct": ("Örnek sürekliliği", "%"),
}
METRICS = TRAFFIC | SYSTEM


def require(valid, message):
    if not valid:
        raise ValueError(message)


def signed_percent(fixed, adaptive):
    if fixed is None or adaptive is None or fixed == 0:
        return None
    return 100 * (adaptive - fixed) / fixed


def stats(values):
    present = [value for value in values if value is not None]
    return {
        "n": len(present),
        "mean": mean(present) if present else None,
        "sd": stdev(present) if len(present) > 1 else None,
        "min": min(present) if present else None,
        "max": max(present) if present else None,
    }


def latency_stats(values):
    ordered = sorted(values)
    if not ordered:
        return dict(n=0, mean=None, p50=None, p95=None)
    return dict(n=len(ordered), mean=mean(ordered), p50=ordered[ceil(.5 * len(ordered)) - 1],
                p95=ordered[ceil(.95 * len(ordered)) - 1])


def read_hash(path, expected):
    data = path.read_bytes()
    require(sha256(data).hexdigest() == expected, f"SHA-256 mismatch: {path}")
    return json.loads(data)


def weighted_queue(intersections):
    total = sum(v["samples"] for v in intersections.values())
    return sum(v["mean_queue_m"] * v["samples"] for v in intersections.values()) / total if total else None


def load_runs(evidence):
    manifest = read_hash(evidence / "manifest.json", MANIFEST_SHA256)
    protocol = manifest["protocol"]
    require((protocol["stage"], protocol["steps"], protocol["step_delay_s"], protocol["spark"])
            == ("matrix", 1800, .25, "live_both_modes"), "Unexpected WP22 protocol")
    identities = list(product(SCENARIOS, SEEDS, MODES))
    require(set(manifest["cases"]) == {f"{s}/{n}/{m}" for s, n, m in identities}, "WP22 matrix is incomplete")
    runs, events, seen = [], [], set()
    for scenario, seed, mode in identities:
        key = f"{scenario}/{seed}/{mode}"
        item = manifest["cases"][key]
        successes = [row for row in item["attempts"] if row["status"] == "success"]
        require(item["status"] == "success" and len(successes) == 1, f"No unique successful run: {key}")
        attempt = successes[0]
        uid = str(UUID(attempt["run_id"]))
        require(uid not in seen and (scenario, seed, mode) ==
                (attempt["scenario"], attempt["seed"], attempt["mode"]), f"Run identity mismatch: {key}")
        seen.add(uid)
        folder = (evidence / attempt["directory"]).resolve()
        require(folder.is_relative_to(evidence.resolve()), f"Attempt escaped evidence path: {key}")
        result = read_hash(folder / "result.json", attempt["evidence_sha256"]["result.json"])
        values = result["pipeline"]
        require((values["scenario_id"], values["seed"], values["control_mode"], values["run_id"]) ==
                (scenario, seed, mode, uid), f"Result identity mismatch: {key}")
        require(result["traffic"] == attempt["traffic"] and
                result["input_sha256"] == protocol["input_sha256"][f"{scenario}/{seed}"], f"Manifest mismatch: {key}")
        run, applied = run_values(result, key)
        runs.append(dict(scenario=scenario, seed=seed, mode=mode, run_id=uid,
                         evidence=f"{attempt['directory']}/result.json",
                         result_sha256=attempt["evidence_sha256"]["result.json"], **run))
        events.extend(dict(scenario=scenario, seed=seed, mode=mode, run_id=uid, **event) for event in applied)
    require(len({event["event_id"] for event in events}) == len(events), "Duplicate validated application ID")
    return runs, events


def run_values(result, key):
    traffic, intersections, pipeline = (result[n] for n in ("traffic", "intersections", "pipeline"))
    observation = pipeline["observation"]
    seconds = (datetime.fromisoformat(observation["to_utc"]) - datetime.fromisoformat(observation["from_utc"])).total_seconds()
    require(seconds > 0 and seconds == observation["wall_seconds"], f"Invalid wall-time denominator: {key}")
    require(set(intersections) == set(pipeline["continuity"]) == set(TLS), f"Incomplete intersection coverage: {key}")
    observed = sum(v["observed_samples"] for v in pipeline["continuity"].values())
    expected = sum(v["expected_samples"] for v in pipeline["continuity"].values())
    require(expected == 1080 and sum(v["samples"] for v in intersections.values()) == observed,
            f"Sample count mismatch: {key}")
    rates = pipeline["rates"]
    rate_values = {name + "_rate": values["records"] / seconds for name, values in rates.items()}
    require(all(isclose(rates[name]["records_per_wall_second"], rate_values[name + "_rate"]) for name in rates),
            f"Kafka rate mismatch: {key}")
    require(isclose(traffic["arrived"] * 2, traffic["network_arrivals_per_sim_hour"]),
            f"SUMO throughput mismatch: {key}")

    applications = pipeline["latency_s"]["events"]
    applied_count = pipeline["control_by_status"].get("applied", 0)
    require(len(applications) == applied_count and (pipeline["control_mode"] == "adaptive" or applied_count == 0),
            f"Application count mismatch: {key}")
    measured = [row for row in applications if row["disposition"] == "measured"]
    for row in measured:
        target = datetime.fromisoformat(row["verified_applied_at_utc"])
        for source, elapsed in (("earliest_sample_utc", "earliest_elapsed_s"), ("newest_sample_utc", "newest_elapsed_s")):
            delta = (target - datetime.fromisoformat(row[source])).total_seconds()
            require(delta >= 0 and isclose(delta, row[elapsed]), f"Application UTC mismatch: {key}")
    latency = {f"latency_{source}": latency_stats([row[f"{source}_elapsed_s"] for row in measured])
               for source in ("earliest", "newest")}
    for source in ("earliest", "newest"):
        archived = pipeline["latency_s"]["from_" + source]
        require(all(archived[name] == value or (
            name == "mean" and value is not None and isclose(value, archived[name])
        ) for name, value in latency["latency_" + source].items()), f"Latency summary mismatch: {key}")

    sample = {
        "waiting_s": traffic["mean_arrived_waiting_time_s"],
        "queue_m": weighted_queue(intersections),
        "trip_s": traffic["mean_arrived_trip_time_s"],
        "throughput": traffic["network_arrivals_per_sim_hour"],
        "speed_mps": traffic["mean_arrived_trip_speed_mps"],
        "stops": traffic["mean_arrived_stops"],
        "continuity_pct": 100 * observed / expected,
        **rate_values,
    }
    require(set(sample) == set(METRICS) and
            all(v is None or isfinite(v) and v >= 0 for v in sample.values()), f"Invalid metric: {key}")
    return {
        **sample,
        "arrived": traffic["arrived"],
        "running_at_end": traffic["running_at_end"],
        "pending_insertion_at_end": traffic["pending_insertion_at_end"],
        "undeparted_in_tripinfo": traffic["undeparted_in_tripinfo"],
        "removed_after_departure": traffic["removed_after_departure"],
        "departed": traffic["departed"],
        "discarded_at_end": traffic["discarded_at_end"],
        "teleports": traffic["teleports"],
        "collisions": traffic["collisions"],
        "wall_seconds": seconds,
        "observed_samples": observed,
        "expected_samples": expected,
        "raw_records": rates["raw"]["records"],
        "metrics_records": rates["metrics"]["records"],
        "control_records": rates["control"]["records"],
        "applied": applied_count,
        "latency_excluded": applied_count - len(measured),
        **{f"{label}_{stat}": value for label, values in latency.items() for stat, value in values.items()},
    }, applications


def compare_runs(runs):
    indexed = {(row["scenario"], row["seed"], row["mode"]): row for row in runs}
    pairs = []
    for scenario, seed in product(SCENARIOS, SEEDS):
        fixed, adaptive = (indexed[scenario, seed, mode] for mode in MODES)
        for metric in METRICS:
            first, second = fixed[metric], adaptive[metric]
            pairs.append(dict(scenario=scenario, seed=seed, metric=metric,
                              fixed_run_id=fixed["run_id"], adaptive_run_id=adaptive["run_id"],
                              fixed=first, adaptive=second,
                              delta=second-first if first is not None and second is not None else None,
                              percentage=signed_percent(first, second)))
    return pairs


def summarize_pairs(pairs):
    overview = []
    for scenario, metric in product(SCENARIOS, METRICS):
        selected = [row for row in pairs if row["scenario"] == scenario and row["metric"] == metric]
        complete = [row for row in selected if row["delta"] is not None]
        fixed, adaptive, delta, percentages = (stats([r[k] for r in complete])
                                               for k in ("fixed", "adaptive", "delta", "percentage"))
        overview.append(dict(scenario=scenario, metric=metric, pairs_n=len(complete),
                             fixed_mean=fixed["mean"], fixed_sd=fixed["sd"],
                             adaptive_mean=adaptive["mean"], adaptive_sd=adaptive["sd"],
                             delta_mean=delta["mean"], delta_sd=delta["sd"],
                             percent_of_means=signed_percent(fixed["mean"], adaptive["mean"]),
                             defined_pair_percents_n=percentages["n"], mean_pair_percent=percentages["mean"],
                             min_pair_percent=percentages["min"], max_pair_percent=percentages["max"]))
    return overview


def analyze(evidence: Path):
    runs, events = load_runs(evidence)
    pairs = compare_runs(runs)
    latencies = []
    for scenario in (*SCENARIOS, "all"):
        group = [row for row in events if scenario == "all" or row["scenario"] == scenario]
        measured = [row for row in group if row["disposition"] == "measured"]
        latencies.append(dict(scenario=scenario, fixed=None, paired_percentage=None, applied=len(group),
                              excluded=len(group) - len(measured),
                              **{f"{source}_{stat}": value for source in ("earliest", "newest")
                                 for stat, value in latency_stats([r[source + "_elapsed_s"] for r in measured]).items()}))
    return {"source_archive_sha256": ARCHIVE_SHA256, "source_manifest_sha256": MANIFEST_SHA256,
            "runs": runs, "pairs": pairs, "summary": summarize_pairs(pairs),
            "latency_events": events, "latency_summary": latencies}
