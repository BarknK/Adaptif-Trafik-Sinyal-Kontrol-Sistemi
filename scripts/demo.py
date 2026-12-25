"""Run a short Compose demo from the project root. Python 3.12, no pip installs."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
from time import sleep

from infrastructure.compose.local_env import demo_defaults, initialize, new_run
from scripts.wp21_checks import check, jsonl
from infrastructure.grafana.render import provision
from services.streaming.read_telemetry import load_project_settings
from scripts.wp21_trace_audit import audit_phases

ENV = Path(".local/compose.env")
RUNS = Path(".local/compose-runs")
COMPOSE = ["docker", "compose", "--env-file", str(ENV), "-p", "traffic-local",
           "-f", "compose.yaml", "-f", "compose.stack.yaml"]


def schedule(settings):
    config = load_project_settings()
    sim = config["simulation"]
    sites = sim["intersection_ids"]
    steps = int(settings["TRAFFIC_MAX_STEPS"])
    sample = int(settings["TRAFFIC_SAMPLE_SECONDS"])
    late = int(settings["TRAFFIC_LATENESS_SECONDS"])
    window = int(config["streaming"]["window_seconds"])
    check(sim["step_seconds"] == 1 and 0 < sample <= window and
          1 <= late < steps <= sim["duration_seconds"], "Demo zaman ayarları geçersiz.")
    check(settings["TRAFFIC_SCENARIO"] in sim["scenario_ids"] and
          int(settings["TRAFFIC_SEED"]) in sim["random_seeds"], "Senaryo veya seed geçersiz.")
    ticks = set(range(sample, steps + 1, sample)) | {steps}
    windows = len(sites) * ((steps - late) // window)
    check(windows > 0, "En az bir pencere kapanmalı.")
    return sites, steps, ticks, windows, config["control"]["signal_plans"]


def audit_run(folder, mode, run_id, settings=None):
    sites, steps, ticks, _, plans = schedule(settings or demo_defaults())
    if mode == "baseline":
        rows = jsonl(folder / "raw.jsonl")
        samples = [r for r in rows if r["event_type"] == "intersection"]
        check(all(r["run_id"] == run_id and r["program_id"] == plans["baseline_program"] for r in samples),
              "Sabit kontrol kimliği veya sinyal planı hatalı.")
        expected = {(tls, step) for tls in sites for step in ticks}
        check(len(samples) == len(expected) and
              {(r["intersection_id"], r["simulation_step"]) for r in samples} == expected,
              f"Beklenen {len(expected)} kavşak örneği bulunamadı.")
        return 0
    rows = jsonl(folder / "control.jsonl")
    check(rows and all(r["run_id"] == run_id and r["status"] != "failed" for r in rows)
          and rows[-1]["status"] == "finished" and rows[-1]["simulation_time_s"] == steps
          and rows[-1]["eligible_metric_count"] > 0, "Adaptif kontrol canlı ölçümle tamamlanmadı.")
    phases = jsonl(folder / "phases.jsonl")
    audit_phases(phases, Path(plans["file"]), sites, plans["baseline_program"])
    actual = [(r["intersection_id"], r["simulation_time_s"], r["program_id"], r["state"], r["next_switch_s"])
              for r in phases if r["kind"] == "applied"]
    reported = [(r["intersection_id"], r["simulation_time_s"], r["new_program"], r["signal_state"], r["next_switch_s"])
                for r in rows if r["status"] == "applied"]
    check(sorted(actual) == sorted(reported), "TraCI faz izi ile kontrol olayları farklı.")
    check(reported, "Plan değişimi görülmedi. Spark gecikmesini ve kontrol kayıtlarını inceleyin.")
    return len(reported)


def wait_for_dashboard(settings, start, run_id, applied):
    sites, _, ticks, windows, plans = schedule(settings)
    url = "http://127.0.0.1:" + settings["GRAFANA_HOST_PORT"]
    args = [sys.executable, "-m", "infrastructure.grafana.smoke", "--url", url,
            "--run-id", run_id, "--from", start, "--require-intersections"]
    args += ["--check-dashboard", "--initial-program", plans["baseline_program"]]
    for tls in sites:
        args.extend(["--intersection", tls])
    if not applied:
        args.append("--expect-no-applied")
    env = dict(os.environ, GF_SECURITY_ADMIN_USER="admin",
               GF_SECURITY_ADMIN_PASSWORD=settings["GF_SECURITY_ADMIN_PASSWORD"])
    detail = ""
    for attempt in range(12):
        end = datetime.now(timezone.utc).isoformat()
        result = subprocess.run([*args, "--to", end], env=env, capture_output=True, text=True, timeout=55)
        if result.returncode == 0:
            counts = {item["query"]: item["rows"] for item in map(json.loads, result.stdout.splitlines())}
            detail = str(counts)
            if counts == {"window_metrics.sql": windows, "applied_events.sql": applied,
                          "signal_samples.sql": len(ticks) * len(sites), "dashboard": len(sites)}:
                print(f"Grafana API doğrulandı. {len(sites)} kavşak, {windows} pencere, {applied} uygulama.")
                print(url + "/d/golcuk-d130-traffic")
                return
        else:
            detail = result.stderr.strip()[-500:]
        if attempt < 11:
            sleep(4)
    raise ValueError(f"Grafana doğrulanamadı. Spark ve ingest günlüklerini kontrol edin. {detail}")


def run(mode):
    check(Path("compose.stack.yaml").is_file(), "Proje kökünde çalıştırın.")
    if mode == "down":
        check(ENV.is_file(), "Yerel ortam dosyası bulunamadı.")
        subprocess.run([*COMPOSE, "down"], check=True)
        return
    try:
        subprocess.run(["docker", "compose", "version"], check=True)
    except FileNotFoundError as error:
        raise ValueError("Docker komutu bulunamadı. Docker Desktop kurulumunu ve PATH ayarını kontrol edin.") from error
    system = subprocess.check_output(["docker", "info", "--format", "{{.OSType}}"], text=True)
    check(system.strip() == "linux", "Docker Desktop'ta Linux containers seçin.")
    provision()
    RUNS.mkdir(parents=True, exist_ok=True)
    run_id = new_run(ENV) if ENV.exists() else initialize(ENV)
    settings = dict(line.split("=", 1) for line in ENV.read_text(encoding="utf-8-sig").splitlines()
                    if "=" in line and not line.lstrip().startswith("#"))
    check(settings["GRAFANA_HOST_PORT"].isdigit() and 1 <= int(settings["GRAFANA_HOST_PORT"]) <= 65535,
          "Grafana portunu kontrol edin.")
    env = {k: v for k, v in os.environ.items() if k not in settings and k != "COMPOSE_PROFILES"}
    schedule(settings)
    env.update(TRAFFIC_RUN_ID=run_id, TRAFFIC_RUNS_DIR=RUNS.as_posix())
    print(f"{mode}  {run_id}", flush=True)
    subprocess.run([*COMPOSE, "--profile", mode, "config", "--quiet"], env=env, check=True)
    subprocess.run([*COMPOSE, "up", "-d", "--build", "--wait", "--wait-timeout", "240"], env=env, check=True)
    start = datetime.now(timezone.utc).isoformat()
    subprocess.run([*COMPOSE, "--profile", mode, "run", "--build", "--rm", "--no-deps", mode],
                   env=env, check=True)
    applied = audit_run(RUNS / run_id, mode, run_id, settings)
    print(f"SUMO kaydı doğrulandı. Uygulama sayısı {applied}. Grafana sorgulanıyor.", flush=True)
    wait_for_dashboard(settings, start, run_id, applied)
    return dict(mode=mode, run_id=run_id, applied=applied, windows=schedule(settings)[3],
                checked_at=datetime.now(timezone.utc).isoformat(), grafana_api=True)


def verify():
    results = []
    for mode in ("baseline", "adaptive"):
        result = run(mode)
        results.append(result)
        path = RUNS / result["run_id"] / "verified.json"
        path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print("İki koşu da Grafana API kontrolünü geçti.")
    for result in results:
        print(result["mode"], result["run_id"])
    print("Grafana'da iki koşuyu da seçip plan geçmişini görsel olarak inceleyin.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["baseline", "adaptive", "down", "verify"])
    try:
        mode = parser.parse_args().mode
        if mode == "verify":
            verify()
        else:
            run(mode)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Demo durdu. {error}\n")
