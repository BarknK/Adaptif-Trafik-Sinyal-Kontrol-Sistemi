"""Shared input checks for the Linux runner and portable offline verification."""
from pathlib import Path
from xml.etree import ElementTree as ET

from experiments.compact_evidence import digest
from scripts.wp21_checks import check

FULL_STEPS = 1800


def fingerprints(config, scenario, seed):
    simulation = config["simulation"]
    scenario_path = Path(simulation["sumo_config_pattern"].format(scenario=scenario, seed=seed))
    xml = ET.parse(scenario_path)
    check(tuple(float(xml.find(tag).get("value")) for tag in
                ("./time/begin", "./time/end", "./time/step-length", "./random_number/seed"))
          == (0, FULL_STEPS, 1, seed), f"scenario clock or seed differs: {scenario_path}")
    paths = {Path("config/project.json"), scenario_path, Path(simulation["scenario_config"]),
             Path(simulation["study_area"]["raw_osm_file"]), Path(config["control"]["signal_plans"]["file"])}
    for tag in ("net-file", "route-files", "additional-files"):
        paths.update(scenario_path.parent / p.strip() for p in xml.find(f"./input/{tag}").get("value").split(","))
    return {path.resolve().relative_to(Path.cwd()).as_posix(): digest(path) for path in sorted(paths)}
