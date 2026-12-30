"""Generate integer-time FJSP instances using the OptMATH generator interface.

The instance is JSON-ready. All intervals are half-open. A fixture stays
reserved through pauses; only flexible work may yield its machine to another job.
"""

from __future__ import annotations

import copy
import math
import random
import secrets
from collections import defaultdict
from collections.abc import Mapping

from ortools.sat.python import cp_model

from fjsp_forge.fjsp.modeling import (
    DEFAULT_TIME_LIMIT, OBJECTIVE_MAKESPAN, OBJECTIVE_TOTAL_TARDINESS, build_cp_model, solve_built_model,
)
from fjsp_forge.fjsp.schema import TIME_UNITS, pause_policy, validate_fjsp_instance
from fjsp_forge.fjsp.texts import CONTEXTS, STYLE_COUNT, build_instance_data_text, build_mathematical_model


# Edit the defaults here. A count or duration accepts an integer or an inclusive
# [minimum, maximum] pair. Durations, releases and limits use the same time unit.
# Explicit per-run values override the selected preset, which overrides this table.
DEFAULT_PARAMETERS = {
    # No preset means use the complete default configuration below, not basic.
    "preset": None,
    # Unit of each integer tick: second, minute or hour. No implicit rescaling.
    "time_unit": "minute",
    # Resume after breaks and machine outages, forbid interruptions entirely
    # (non_interruptible), or allow voluntary pauses on the same machine (flexible).
    "pause_policy": "calendar_only",
    # Independent jobs in a shop; each has its own ordered operation chain.
    "num_jobs": (3, 5),
    # Available machines, each handling at most one operation at any time.
    "num_machines": (3, 4),
    # Number of operations drawn independently for each job.
    "operations_per_job": (2, 4),
    # Machine choices per operation, capped at the actual machine count.
    "eligible_machines_per_operation": (1, 3),
    # Positive processing time for each eligible operation-machine pair.
    "processing_time_range": (1, 9),
    # Independent setup probability per pair. Zero setups in a job or lot are valid.
    "setup_probability": 0.7,
    # Positive duration when setup is triggered; a zero upper bound disables setup.
    "setup_time_range": (1, 3),
    # Earliest start of the first operation (including setup), per job.
    "release_time_range": (0, 4),
    # Probability of minimizing total tardiness instead of makespan, per instance.
    "tardiness_probability": 0.4,
    # Soft due date = release + fastest chain duration + sampled slack per job.
    "due_date_slack_range": (0, 4),
    # Optional hard completion limits by job name, e.g. {"J1": 20}. May be infeasible.
    "deadlines": {},

    # Probability of enabling fixture requirements for an instance.
    "fixture_probability": 0.5,
    # Distinct fixture types (F1, F2, ...), at most one type per operation.
    "num_fixture_types": (1, 4),
    # Simultaneous copies per type. Large capacities may produce nonbinding cases.
    "fixture_capacity_range": (1, 4),
    # Probability of assigning each remaining operation after seeding shared demand.
    "fixture_assignment_probability": 0.5,
    # Per-type chance of reserving the fixture for just one selected operation.
    "dedicated_fixture_probability": 0.2,
    # Explicit type-to-requirement mapping overrides all random fixture settings.
    # Example: {"F1": {"capacity": 3, "operations": ["J1-O1", "J2-O1"]}}.
    "fixture_config": None,

    # Probability of sampling machine-specific maintenance for the instance.
    "downtime_probability": 0.4,
    # Fraction of distinct machines affected when enabled; round up to a machine.
    "downtime_machine_ratio_range": (0.2, 0.8),
    # Number of nonoverlapping maintenance windows on each affected machine.
    "downtime_windows_per_machine": (1, 3),
    # Length of each individual machine outage.
    "downtime_duration_range": (1, 10),
    # Absolute start range, or None to estimate it from the shop's workload.
    "downtime_start_range": None,
    # Manual replacement for sampled outages, e.g. {"M1": [[0, 4], [8, 10]]}.
    "downtimes": None,

    # Probability of generating breaks that block all machines at once.
    "shift_calendar_probability": 0.4,
    # Number of breaks, not shifts: 0 means none and 1 means exactly one break.
    "break_count_range": (1, 4),
    # Length sampled separately for each global break.
    "break_duration_range": (1, 5),
    # Work time before each break, or None for workload-relative placement.
    "working_period_range": None,
    # Manual replacement for global breaks, e.g. [[5, 7], [16, 20]].
    "shift_calendar": None,
}

# Presets change only listed fields, never silently override manual parameters.
PRESETS = {
    "basic": {
        "num_jobs": (2, 4), "num_machines": (2, 3), "operations_per_job": (2, 3),
        "processing_time_range": (1, 5), "setup_probability": 0, "release_time_range": 0,
        "fixture_probability": 0, "downtime_probability": 0, "shift_calendar_probability": 0,
        "tardiness_probability": 0,
    },
    "intermediate": {
        "num_jobs": (4, 8), "num_machines": (3, 7), "operations_per_job": (3, 5),
        "num_fixture_types": (1, 3), "fixture_probability": 0.65,
    },
    "advanced": {
        "num_jobs": (8, 15), "num_machines": (5, 10), "operations_per_job": (4, 8),
        "eligible_machines_per_operation": (1, 4), "num_fixture_types": (2, 5),
        "fixture_probability": 0.9, "downtime_probability": 0.8,
        "shift_calendar_probability": 0.8, "break_count_range": (2, 5),
    },
}


def _bounds(value) -> tuple:
    return tuple(value) if isinstance(value, (tuple, list)) else (value, value)


def _probability(value) -> bool:
    return type(value) in (float, int) and 0 <= value <= 1


def resolve_parameters(parameters: dict | None = None) -> dict:
    """Resolve a fresh configuration and reject invalid or unused option names."""
    if parameters is None:
        parameters = {}
    if not isinstance(parameters, Mapping):
        raise ValueError("FJSP parameters must be an object")
    unknown = set(parameters) - DEFAULT_PARAMETERS.keys()
    if unknown:
        raise ValueError(f"Unknown FJSP parameters: {', '.join(sorted(map(str, unknown)))}")
    preset = parameters.get("preset", DEFAULT_PARAMETERS["preset"])
    if preset is not None and (not isinstance(preset, str) or preset not in PRESETS):
        raise ValueError(f"preset must be one of {tuple(PRESETS)} or None")
    p = copy.deepcopy({**DEFAULT_PARAMETERS, **PRESETS.get(preset, {}), **parameters})
    if p["time_unit"] not in TIME_UNITS:
        raise ValueError(f"time_unit must be one of {TIME_UNITS}")
    pause_policy(p)
    for key, value in p.items():
        if key.endswith("_probability") and not _probability(value):
            raise ValueError(f"{key} must be a number in [0, 1]")
    ratio = _bounds(p["downtime_machine_ratio_range"])
    if len(ratio) != 2 or not all(map(_probability, ratio)) or not 0 < ratio[0] <= ratio[1]:
        raise ValueError("downtime_machine_ratio_range must satisfy 0 < lower <= upper <= 1")
    for key in (
        "num_jobs", "num_machines", "operations_per_job", "eligible_machines_per_operation",
        "processing_time_range", "setup_time_range", "release_time_range", "due_date_slack_range",
        "num_fixture_types", "fixture_capacity_range", "downtime_windows_per_machine",
        "downtime_duration_range", "downtime_start_range", "break_count_range",
        "break_duration_range", "working_period_range",
    ):
        if key in ("working_period_range", "downtime_start_range") and p[key] is None:
            continue
        limits = _bounds(p[key])
        minimum = 0 if key in ("release_time_range", "due_date_slack_range", "setup_time_range",
                               "break_count_range", "downtime_start_range") else 1
        if (len(limits) != 2 or any(type(n) is not int for n in limits)
                or not minimum <= limits[0] <= limits[1]):
            raise ValueError(f"{key} requires integers with {minimum} <= lower <= upper")
    if not isinstance(p["deadlines"], dict) or any(
        not isinstance(job, str) or type(value) is not int or value < 0
        for job, value in p["deadlines"].items()
    ):
        raise ValueError("deadlines must map job names to nonnegative integers")
    for field in ("fixture_config", "downtimes"):
        if p[field] is not None and not isinstance(p[field], dict):
            raise ValueError(f"{field} must be an object or None")
    if p["shift_calendar"] is not None and not isinstance(p["shift_calendar"], (list, tuple)):
        raise ValueError("shift_calendar must be an array or None")
    return p


def _refresh_labels(instance: dict) -> None:
    features = []
    if instance.get("fixtures"):
        features.append("fixture")
        if any(n > 1 for n in instance.get("fixture_capacities", {}).values()):
            features.append("multi_fixture")
    if instance.get("downtimes"):
        features.append("downtime")
    if instance.get("shift_calendar"):
        features.append("shift_calendar")
    if instance["objective"] == OBJECTIVE_TOTAL_TARDINESS:
        features.append("tardiness")
    if any(j.get("deadline") is not None for j in instance["jobs"]):
        features.append("deadline")
    instance.update(features=features, variant="_".join(features) or "basic")


def without_breaks(instance: dict) -> dict:
    """Pair an existing instance with the same shop excluding only global breaks."""
    paired = copy.deepcopy(instance)
    paired["shift_calendar"] = []
    _refresh_labels(paired)
    return paired


def _fastest(operation: dict) -> int:
    return min(t + operation["setup"][m] for m, t in operation["eligible"].items())


def _active_window(instance: dict) -> tuple[int, int]:
    """Estimate the active period using parallel workload and critical-chain bounds."""
    first = min(j["release"] for j in instance["jobs"])
    finish = first
    machine_load = defaultdict(int)
    fixture_load = defaultdict(int)
    work = 0
    for job in instance["jobs"]:
        chain = job["release"]
        for op in job["operations"]:
            duration = _fastest(op)
            work += duration
            chain += duration
            if len(op["eligible"]) == 1:
                machine_load[next(iter(op["eligible"]))] += duration
            if op["fixture"] is not None:
                fixture_load[op["fixture"]] += duration
        finish = max(finish, chain)
    fixture_bounds = [math.ceil(load / instance["fixture_capacities"][f])
                      for f, load in fixture_load.items()]
    span = max(finish - first, math.ceil(work / len(instance["machines"])),
               *machine_load.values(), *fixture_bounds)
    return first, span


class Generator:
    """Sample a complete FJSP problem and build its reference CP-SAT model."""

    without_breaks = staticmethod(without_breaks)

    def __init__(self, parameters: dict | None = None, seed: int | None = None):
        self.parameters = resolve_parameters(parameters)
        if seed is not None and type(seed) is not int:
            raise ValueError("seed must be an integer or None")
        self.seed = secrets.randbits(63) if seed is None else seed
        self.rng = random.Random(self.seed)
        self.problem_type = "flexible_job_shop_scheduling"
        self.instance: dict | None = None
        self.model: cp_model.CpModel | None = None
        self.status: str | None = None
        self.objective: int | None = None
        self.solve_time: float | None = None

    def _sample(self, key: str) -> int:
        return self.rng.randint(*_bounds(self.parameters[key]))

    def _enabled(self, key: str) -> bool:
        return self.rng.random() < self.parameters[key]

    def _jobs(self, machines: list[str], objective: str) -> list[dict]:
        p = self.parameters
        count = self._sample("num_jobs")
        jobs = []
        operation_counts = [self._sample("operations_per_job") for _ in range(count)]
        low, high = (min(len(machines), n) for n in _bounds(p["eligible_machines_per_operation"]))
        option_counts = [self.rng.randint(low, high) for _ in range(sum(operation_counts))]
        # Use every machine when the requested option limits allow it. Never add
        # an unrequested alternative to a deliberately single-choice instance.
        needed = max(len(machines) - sum(option_counts), int(high > 1 and max(option_counts) == 1))
        for i in self.rng.sample(range(len(option_counts)), len(option_counts)):
            if needed <= 0:
                break
            extra = min(needed, high - option_counts[i])
            option_counts[i] += extra
            needed -= extra
        unused = self.rng.sample(machines, len(machines))
        for j, size in enumerate(operation_counts, 1):
            operations = []
            for k in range(1, size + 1):
                choices = option_counts.pop()
                selected = [unused.pop() for _ in range(min(len(unused), choices))]
                selected += self.rng.sample([m for m in machines if m not in selected], choices - len(selected))
                eligible = {m: self._sample("processing_time_range") for m in selected}
                lo, hi = _bounds(p["setup_time_range"])
                setup = {m: self.rng.randint(max(1, lo), hi) if hi and self._enabled("setup_probability")
                         else 0 for m in selected}
                operations.append({"name": f"J{j}-O{k}", "eligible": eligible, "setup": setup, "fixture": None})
            release = self._sample("release_time_range")
            due = None
            if objective == OBJECTIVE_TOTAL_TARDINESS:
                due = release + sum(map(_fastest, operations)) + self._sample("due_date_slack_range")
            name = f"J{j}"
            job = {"name": name, "release": release, "due": due, "operations": operations}
            if name in p["deadlines"]:
                job["deadline"] = p["deadlines"][name]
            jobs.append(job)
        if set(p["deadlines"]) - {j["name"] for j in jobs}:
            raise ValueError("deadlines references a job not present in this instance")
        return jobs

    def _fixtures(self, jobs: list[dict]) -> dict[str, int]:
        operations = {op["name"]: op for j in jobs for op in j["operations"]}
        capacities = {}
        manual = self.parameters["fixture_config"]
        if manual is not None:
            for fixture, spec in manual.items():
                if not isinstance(spec, dict) or set(spec) != {"capacity", "operations"}:
                    raise ValueError("fixture_config entries need capacity and operations")
                names = spec["operations"]
                if not isinstance(names, (tuple, list)) or not names:
                    raise ValueError(f"{fixture} must be assigned to at least one operation")
                for name in names:
                    if not isinstance(name, str) or name not in operations:
                        raise ValueError(f"{fixture} references unknown operation {name!r}")
                    if operations[name]["fixture"] is not None:
                        raise ValueError(f"{name} may use only one fixture type")
                    operations[name]["fixture"] = fixture
                capacities[fixture] = spec["capacity"]
            return capacities
        if not self._enabled("fixture_probability"):
            return capacities

        # Seed different jobs first so the shared pool can actually bottleneck.
        # Dedicated types have one owner and never receive any extra assignments.
        lo, hi = _bounds(self.parameters["num_fixture_types"])
        if lo > len(operations):
            raise ValueError("num_fixture_types exceeds the number of operations")
        count = self.rng.randint(lo, min(hi, len(operations)))
        job_name = {op["name"]: j["name"] for j in jobs for op in j["operations"]}
        remaining = list(operations.values())
        self.rng.shuffle(remaining)
        shared = {}
        for i in range(1, count + 1):
            fixture = f"F{i}"
            op = remaining.pop()
            op["fixture"] = fixture
            capacities[fixture] = self._sample("fixture_capacity_range")
            if not self._enabled("dedicated_fixture_probability"):
                shared[fixture] = {job_name[op["name"]]}
        for level in range(2, min(len(jobs), max(capacities.values()) + 1) + 1):
            for fixture, owners in shared.items():
                if not remaining or level > capacities[fixture] + 1:
                    continue
                candidates = [op for op in remaining if job_name[op["name"]] not in owners]
                if candidates:
                    op = self.rng.choice(candidates)
                    op["fixture"] = fixture
                    owners.add(job_name[op["name"]])
                    remaining.remove(op)
        for op in remaining:
            if shared and self._enabled("fixture_assignment_probability"):
                op["fixture"] = self.rng.choice(list(shared))
        return capacities

    def _downtimes(self, machines: list[str], first: int, span: int) -> dict:
        p = self.parameters
        if p["downtimes"] is not None:
            return copy.deepcopy(p["downtimes"])
        if not self._enabled("downtime_probability"):
            return {}
        fraction = self.rng.uniform(*_bounds(p["downtime_machine_ratio_range"]))
        selected = self.rng.sample(machines, math.ceil(fraction * len(machines)))
        result = {}
        for m in selected:
            count = self._sample("downtime_windows_per_machine")
            lengths = [self._sample("downtime_duration_range") for _ in range(count)]
            # Leave a working tick between windows and guarantee the requested count.
            reserved = sum(lengths[:-1]) + count - 1
            if p["downtime_start_range"] is None:
                lo, hi = first, first + max(reserved, span * 4 // 5)
            else:
                lo, hi = _bounds(p["downtime_start_range"])
            if hi - lo < reserved:
                raise ValueError("downtime_start_range is too short for the sampled nonoverlapping windows")
            starts = sorted(self.rng.randint(lo, hi - reserved) for _ in range(count))
            offset = 0
            result[m] = []
            for base, length in zip(starts, lengths):
                start = base + offset
                result[m].append([start, start + length])
                offset += length + 1
        return result

    def _breaks(self, first: int, span: int) -> list:
        p = self.parameters
        if p["shift_calendar"] is not None:
            return copy.deepcopy(p["shift_calendar"])
        if not self._enabled("shift_calendar_probability"):
            return []
        count = self._sample("break_count_range")
        calendar = []
        cursor = 0
        if p["working_period_range"] is None:
            cursor = first
        for _ in range(count):
            if p["working_period_range"] is None:
                # Keep the first break inside the estimated production interval.
                work = max(1, round(self.rng.uniform(0.75, 1.25) * span / (count + 1)))
                if not calendar:
                    work = min(work, span - 1)
            else:
                work = self._sample("working_period_range")
            start = cursor + work
            cursor = start + self._sample("break_duration_range")
            calendar.append([start, cursor])
        return calendar

    def _generate_data(self) -> dict:
        machines = [f"M{i + 1}" for i in range(self._sample("num_machines"))]
        objective = (OBJECTIVE_TOTAL_TARDINESS if self._enabled("tardiness_probability")
                     else OBJECTIVE_MAKESPAN)
        jobs = self._jobs(machines, objective)
        capacities = self._fixtures(jobs)
        context_en, context_zh = self.rng.choice(CONTEXTS)
        instance = {
            "context_en": context_en, "context_zh": context_zh,
            "difficulty": self.parameters["preset"] or "default",
            "question_style": {lang: self.rng.randrange(STYLE_COUNT) for lang in ("en", "zh")},
            "time_unit": self.parameters["time_unit"], "objective": objective,
            "pause_policy": self.parameters["pause_policy"],
            "machines": machines, "jobs": jobs,
            "fixtures": list(capacities), "fixture_capacities": capacities,
        }
        # Validate explicit capacities before using them in workload bounds.
        validate_fjsp_instance(instance)
        first, span = _active_window(instance)
        instance["downtimes"] = self._downtimes(machines, first, span)
        instance["shift_calendar"] = self._breaks(first, span)
        validate_fjsp_instance(instance)
        instance["shift_calendar"] = [list(w) for w in instance["shift_calendar"]]
        instance["downtimes"] = {m: [list(w) for w in windows] for m, windows in instance["downtimes"].items()
                                 if windows}
        _refresh_labels(instance)
        return instance

    def generate_instance(self) -> cp_model.CpModel:
        """Sample a fresh instance and return its model, clearing prior results."""
        self.status = self.objective = self.solve_time = None
        self.instance = self.model = None
        self.instance = self._generate_data()
        self.model = build_cp_model(self.instance)
        return self.model

    def solve(self, time_limit: float = DEFAULT_TIME_LIMIT, num_workers: int = 8,
              random_seed: int = 0) -> int | None:
        """Return a found objective, or None; inspect status for optimality."""
        if self.model is None:
            self.generate_instance()
        self.status, self.objective, self.solve_time = solve_built_model(
            self.model, time_limit, num_workers, random_seed
        )
        return self.objective

    def to_optmath_instance(self) -> dict:
        """Expose the problem using the original OptMATH-compatible field names."""
        if self.instance is None:
            raise RuntimeError("generate_instance() must be called first")
        return {
            "subclass": "Flexible Job Shop Scheduling",
            "mathematical_expression": build_mathematical_model(self.instance),
            "lp_data": build_instance_data_text(self.instance, "en"),
            "status": self.status, "objective": self.objective,
            "objective_type": self.instance["objective"], "solve_time": self.solve_time,
        }
