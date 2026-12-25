"""Render the provisioned Grafana dashboard using the same sites as SUMO."""
from copy import deepcopy
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
BASE = Path(__file__).resolve().parent
DASHBOARD = BASE / "dashboards/golcuk-d130.json"


def render(config):
    sim = config["simulation"]
    ids = sim["intersection_ids"]
    labels = {m["sumo_traffic_light_id"]: m["name"].removesuffix(" Kavşağı")
              for m in sim["intersection_mapping"]}
    if not ids or set(ids) != set(labels) or len(set(ids)) != len(ids):
        raise ValueError("Check intersection_ids and intersection_mapping")
    names = [labels[i] for i in ids]
    if len(set(names)) != len(ids) or any(not re.fullmatch(r"[\w .()-]+", n) for n in names):
        raise ValueError("Use unique site names without SQL or Grafana delimiters")
    if any(not re.fullmatch(r"[A-Za-z0-9_-]+", i) for i in ids):
        raise ValueError("Invalid intersection ID")
    d = json.loads((BASE / "dashboard.template.json").read_text(encoding="utf-8"))
    sites = list(zip(ids, names))
    choice = d["templating"]["list"][1]
    choice["options"] = [dict(text=n, value=i, selected=False) for i, n in sites]
    choice["query"] = ", ".join(f"{n} : {i}" for i, n in sites)
    for panel in d["panels"]:
        for target in panel["targets"]:
            target["rawSql"] = (target["rawSql"].replace("__SITES__", repr(sites))
                                .replace("__IDS__", repr(ids)).replace("__NAMES__", repr(names)))
    timeline = d["panels"][-1]
    template, = timeline["targets"]
    timeline["targets"] = []
    for number, (site, name) in enumerate(sites, 1):
        target = deepcopy(template)
        target["refId"] = f"T{number}"
        target["rawSql"] = target["rawSql"].replace("__SITE__", site).replace("__LABEL__", name)
        timeline["targets"].append(target)
    return d


def provision():
    config = json.loads((ROOT / "config/project.json").read_text(encoding="utf-8"))
    data = json.dumps(render(config), ensure_ascii=False, indent=2) + "\n"
    if not DASHBOARD.exists() or DASHBOARD.read_text(encoding="utf-8") != data:
        DASHBOARD.parent.mkdir(parents=True, exist_ok=True)
        temp = DASHBOARD.with_suffix(".tmp")
        temp.write_text(data, encoding="utf-8")
        temp.replace(DASHBOARD)


if __name__ == "__main__":
    provision()
