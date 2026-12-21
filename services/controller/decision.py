"""Stateful, simulation-time recommendations for the existing signal plans."""

from collections import Counter
from copy import deepcopy
from dataclasses import asdict, dataclass
import hashlib
import json
from xml.etree import ElementTree as ET

from .congestion import (
    COUNTS, IDENTITY, INDICATORS, LEVELS, SOURCE_TIMES, evaluate_indicators, identity_error, load_policy,
    observed_indicators, safe_scalar, summary_error,
)

VERSION = 1


def digest(value):
    content = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(content.encode()).hexdigest()


def load_rules(config, root):
    control = config["control"]
    names = ("consecutive_high_windows", "recovery_windows", "min_control_interval_seconds")
    timing = {name: control[name] for name in names}
    for name, value in timing.items():
        minimum = 0 if name == "min_control_interval_seconds" else 1
        if type(value) is not int or value < minimum:
            raise ValueError(f"{name} must be an integer >= {minimum}")
    plans = control["signal_plans"]
    alternatives = plans["alternative_programs"]
    baseline = plans["baseline_program"]
    if not isinstance(alternatives, list) or len(alternatives) != len(LEVELS):
        raise ValueError("alternative_programs must list low, medium and high in order")
    program_ids = [baseline, *alternatives]
    if any(not isinstance(name, str) or not name for name in program_ids) or len(set(program_ids)) != 4:
        raise ValueError("baseline and all three alternative program IDs must be distinct strings")
    intersections = config["simulation"]["intersection_ids"]
    if (not isinstance(intersections, list) or not intersections
            or any(not isinstance(i, str) or not i for i in intersections)
            or len(set(intersections)) != len(intersections)):
        raise ValueError("intersection_ids must contain distinct nonempty TLS IDs")
    catalog = ET.parse(root / plans["file"])
    available = Counter((logic.get("id"), logic.get("programID")) for logic in catalog.findall("tlLogic")
                        if logic.get("type") == "static" and logic.findall("phase"))
    for intersection in intersections:
        for program in program_ids:
            if available[intersection, program] != 1:
                raise ValueError(f"Expected one static program {program!r} for TLS {intersection!r}")
    return {**timing, "intersection_ids": sorted(intersections), "classification_policy": load_policy(config),
            "baseline_program": baseline, "program_by_level": dict(zip(LEVELS, alternatives, strict=True))}


@dataclass
class WindowState:
    reference_program: str
    last_window_end_s: int | None = None
    last_metric_id: str | None = None
    last_recommendation_end_s: int | None = None
    high_streak: int = 0
    recovery_level: str | None = None
    recovery_streak: int = 0

    def reset_streaks(self):
        self.high_streak = 0
        self.recovery_level = None
        self.recovery_streak = 0


class DecisionEngine:
    def __init__(self, rules):
        self._rules = deepcopy(rules)
        self._rule_id = digest({"schema_version": VERSION, "rules": self._rules})
        self._runs = {}
        self._states = {}

    def decide(self, classification):
        row = classification if isinstance(classification, dict) else {}
        metric_id = row.get("source_metric_id")
        output = {
            "schema_version": VERSION, "rule_id": self._rule_id, "decision_id": None,
            "source_metric_id": safe_scalar(metric_id),
            **{field: safe_scalar(row.get(field)) for field in (*IDENTITY, *COUNTS, *SOURCE_TIMES)},
            "source_disposition": safe_scalar(row.get("disposition")),
            "source_congestion_level": safe_scalar(row.get("congestion_level")),
            "indicators": observed_indicators(row["indicators"] if isinstance(row.get("indicators"), dict) else {}),
            "rules": deepcopy(self._rules),
            "outcome": "ignored", "recommended_program": None, "state_before": None, "state_after": None,
            "gap": False,
        }
        if type(row.get("schema_version")) is not int or row["schema_version"] != 1:
            return dict(output, reason="unsupported_classification_schema")
        if issue := identity_error({**row, "metric_id": metric_id}):
            return dict(output, reason=issue)
        run_id, intersection = row["run_id"], row["intersection_id"]
        if intersection not in self._rules["intersection_ids"]:
            return dict(output, reason="unknown_intersection")
        start, end = row["window_start_s"], row["window_end_s"]
        context = (row["scenario_id"], row["seed"], row["control_mode"], end - start)
        if self._runs.setdefault(run_id, context) != context:
            return dict(output, reason="inconsistent_run_context")
        state = self._states.setdefault((run_id, intersection), WindowState(self._rules["baseline_program"]))
        output["state_before"] = output["state_after"] = asdict(state)
        if metric_id == state.last_metric_id:
            return dict(output, reason="duplicate_window")
        if state.last_window_end_s is not None and start < state.last_window_end_s:
            return dict(output, reason="out_of_order_window")

        output["gap"] = state.last_window_end_s is not None and start > state.last_window_end_s
        if output["gap"]:
            state.reset_streaks()
        state.last_window_end_s = end
        state.last_metric_id = metric_id
        output.update(outcome="hold", decision_id=digest([VERSION, self._rule_id, metric_id]))

        level, reason = self._qualified_level(row)
        if level is None:
            state.reset_streaks()
        else:
            target, reason = self._target(state, level)
            if target == state.reference_program:
                reason = "same_program"
            elif target is not None:
                previous = state.last_recommendation_end_s
                if previous is not None and end - previous < self._rules["min_control_interval_seconds"]:
                    reason = "cooldown"
                else:
                    state.reference_program = target
                    state.last_recommendation_end_s = end
                    output.update(outcome="recommend", recommended_program=target)
        return dict(output, reason=reason, state_after=asdict(state))

    def _qualified_level(self, row):
        if row.get("policy") != self._rules["classification_policy"]:
            return None, "classification_policy_mismatch"
        if row.get("disposition") != "classified":
            return None, "unclassified_window"
        indicators = row.get("indicators")
        if not isinstance(indicators, dict) or summary_error(row) or row["sample_count"] == 0:
            return None, "invalid_classification_evidence"
        evidence = {name: row[name] for name in COUNTS}
        evidence.update({name: indicators[name] for name in INDICATORS if name in indicators})
        expected = evaluate_indicators(evidence, self._rules["classification_policy"])
        if any(row.get(field) != expected[field] for field in ("congestion_level", "disposition", "reason")):
            return None, "invalid_classification_evidence"
        return expected["congestion_level"], "eligible"

    def _target(self, state, level):
        programs = self._rules["program_by_level"]
        if level == "high":
            state.recovery_level = None
            state.recovery_streak = 0
            state.high_streak += 1
            if state.high_streak < self._rules["consecutive_high_windows"] and state.reference_program != programs["high"]:
                return None, "high_streak_pending"
            return programs["high"], "consecutive_high_windows"

        state.high_streak = 0
        if state.reference_program != programs["high"]:
            state.recovery_level = None
            state.recovery_streak = 0
            return programs[level], "classified_level"
        if state.recovery_level != level:
            state.recovery_level, state.recovery_streak = level, 0
        state.recovery_streak += 1
        if state.recovery_streak < self._rules["recovery_windows"]:
            return None, "recovery_pending"
        return programs[level], "consecutive_recovery_windows"
