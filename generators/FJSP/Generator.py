"""FJSP generator following OptMATH's Generator class convention.

OptMATH's generators expose ``Generator(parameters=None, seed=None)`` and
``generate_instance()``. This CP-SAT adaptation keeps that interface but
returns ``cp_model.CpModel`` instead of a Gurobi model. The metadata and
directory layout match the OptMATH loader convention.

The generated instance schema supports machine-dependent setup times, shared
fixture capacities, machine availability windows, a global shift calendar and
two objective modes: makespan minimization and total-tardiness minimization.
"""

from __future__ import annotations

import math
import random
import sys
from pathlib import Path

from ortools.sat.python import cp_model

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from optmath_cpsat.base import BaseGenerator
from optmath_cpsat.modeling import (
    DEFAULT_TIME_LIMIT,
    OBJECTIVE_MAKESPAN,
    OBJECTIVE_TOTAL_TARDINESS,
    build_cp_model,
)
from optmath_cpsat.texts import CONTEXTS, build_instance_data_text, build_mathematical_model


class Generator(BaseGenerator):
    """Generate flexible job shop scheduling instances for CP-SAT."""

    def __init__(self, parameters: dict | None = None, seed: int | None = None):
        default_parameters = {
            "num_jobs": (3, 5),
            "num_machines": (3, 4),
            "operations_per_job": (2, 4),
            "processing_time_range": (1, 9),
            "setup_time_range": (0, 3),
            "release_time_range": (0, 4),
            "due_date_slack_range": (0, 4),
            "fixture_probability": 0.35,
            "fixture_second_copy_probability": 0.35,
            "downtime_probability": 0.25,
            "shift_calendar_probability": 0.25,
            "tardiness_probability": 0.4,
        }
        self.parameters = dict(default_parameters)
        if parameters:
            self.parameters.update(parameters)
        for key, value in self.parameters.items():
            setattr(self, key, value)

        self.problem_type = "flexible_job_shop_scheduling"
        self.seed = seed
        self.rng = random.Random(seed)
        self.instance: dict | None = None
        self.model: cp_model.CpModel | None = None
        self.status: str | None = None
        self.objective: int | None = None
        self.solve_time: float | None = None

    def _sample(self, value):
        if isinstance(value, (tuple, list)) and len(value) == 2:
            return self.rng.randint(int(value[0]), int(value[1]))
        return int(value)

    def _sample_probability(self, value) -> float:
        probability = float(value)
        if not 0.0 <= probability <= 1.0:
            raise ValueError(f"Probability out of range: {probability}")
        return probability

    @staticmethod
    def _task_max_duration(operation: dict) -> int:
        setups = operation.get("setup", {})
        return max(
            int(setups.get(machine, 0)) + processing_time
            for machine, processing_time in operation["eligible"].items()
        )

    def _generate_data(self) -> dict:
        num_jobs = self._sample(self.num_jobs)
        num_machines = self._sample(self.num_machines)
        self.num_jobs = num_jobs
        self.num_machines = num_machines
        machines = [f"M{i + 1}" for i in range(num_machines)]
        context_en, context_zh = CONTEXTS[
            self.rng.randrange(len(CONTEXTS))
        ]
        question_style = {
            "en": self.rng.randrange(3),
            "zh": self.rng.randrange(3),
        }

        jobs = []
        for job_id in range(num_jobs):
            release = self._sample(self.release_time_range)
            operation_count = self._sample(self.operations_per_job)
            operations = []
            for operation_id in range(operation_count):
                num_options = self.rng.randint(
                    1, min(3, num_machines)
                )
                eligible_machines = self.rng.sample(machines, num_options)
                eligible = {
                    machine: self._sample(self.processing_time_range)
                    for machine in eligible_machines
                }
                setup = {
                    machine: self._sample(self.setup_time_range)
                    for machine in eligible
                }
                operations.append(
                    {
                        "name": f"J{job_id + 1}-O{operation_id + 1}",
                        "eligible": eligible,
                        "setup": setup,
                        "fixture": None,
                    }
                )
            jobs.append(
                {
                    "name": f"J{job_id + 1}",
                    "release": release,
                    "due": None,
                    "operations": operations,
                }
            )

        all_operations = [
            operation for job in jobs for operation in job["operations"]
        ]

        # Make every listed machine usable.
        used_machines = {
            machine
            for operation in all_operations
            for machine in operation["eligible"]
        }
        for machine in machines:
            if machine not in used_machines:
                operation = self.rng.choice(all_operations)
                operation["eligible"][machine] = self._sample(
                    self.processing_time_range
                )
                operation["setup"][machine] = self._sample(
                    self.setup_time_range
                )
                used_machines.add(machine)

        # Ensure the instance is genuinely flexible.
        if all(len(operation["eligible"]) == 1 for operation in all_operations):
            operation = self.rng.choice(all_operations)
            candidates = [
                machine for machine in machines if machine not in operation["eligible"]
            ]
            if candidates:
                new_machine = self.rng.choice(candidates)
                operation["eligible"][new_machine] = self._sample(
                    self.processing_time_range
                )
                operation["setup"][new_machine] = self._sample(
                    self.setup_time_range
                )

        # Setup times are always part of the new schema.  Ensure at least
        # one positive setup time so every instance exercises the constraint.
        if not any(
            setup_time > 0
            for operation in all_operations
            for setup_time in operation["setup"].values()
        ):
            operation = self.rng.choice(all_operations)
            machine = self.rng.choice(list(operation["eligible"]))
            operation["setup"][machine] = max(
                1, self._sample(self.setup_time_range)
            )

        # Shared fixtures.  The schema supports a capacity of 1 or 2 copies.
        fixture_probability = self._sample_probability(
            self.fixture_probability
        )
        has_fixture = self.rng.random() < fixture_probability
        fixture_capacities: dict[str, int] = {}
        if has_fixture:
            first_job, second_job = self.rng.sample(jobs, 2)
            chosen = [
                self.rng.choice(first_job["operations"]),
                self.rng.choice(second_job["operations"]),
            ]
            remaining = [op for op in all_operations if op not in chosen]
            extra_count = self.rng.randint(
                0, min(2, len(remaining))
            )
            chosen.extend(self.rng.sample(remaining, extra_count))
            for operation in chosen:
                operation["fixture"] = "F1"
            fixtures = ["F1"]
            second_copy_probability = self._sample_probability(
                self.fixture_second_copy_probability
            )
            fixture_capacities["F1"] = (
                2 if self.rng.random() < second_copy_probability else 1
            )
        else:
            fixtures = []

        # Machine availability / downtime windows.
        downtime_probability = self._sample_probability(
            self.downtime_probability
        )
        has_downtime = self.rng.random() < downtime_probability
        downtimes: dict[str, list[tuple[int, int]]] = {}
        if has_downtime:
            window_count = 1 if self.rng.random() < 0.75 else 2
            for _ in range(window_count):
                machine = self.rng.choice(machines)
                start = self.rng.randint(2, 10)
                duration = self.rng.randint(1, 3)
                end = start + duration
                existing = downtimes.setdefault(machine, [])
                if all(
                    not (start < current_end and current_start < end)
                    for current_start, current_end in existing
                ):
                    existing.append((start, end))
            downtimes = {
                machine: sorted(windows)
                for machine, windows in sorted(downtimes.items())
                if windows
            }
            has_downtime = bool(downtimes)

        # Objective: makespan or total tardiness (with job due dates).
        tardiness_probability = self._sample_probability(
            self.tardiness_probability
        )
        objective = (
            OBJECTIVE_TOTAL_TARDINESS
            if self.rng.random() < tardiness_probability
            else OBJECTIVE_MAKESPAN
        )
        if objective == OBJECTIVE_TOTAL_TARDINESS:
            slack_range = self.due_date_slack_range
            for job in jobs:
                min_job_duration = sum(
                    min(
                        operation["setup"][machine]
                        + operation["eligible"][machine]
                        for machine in operation["eligible"]
                    )
                    for operation in job["operations"]
                )
                job["due"] = (
                    job["release"]
                    + min_job_duration
                    + self._sample(slack_range)
                )

        # Global shift calendar.  We generate two or three long shifts with
        # one or two shared breaks.  The first shift is always long enough to
        # contain all release times, so the horizon remains valid.
        shift_probability = self._sample_probability(
            self.shift_calendar_probability
        )
        has_shift = self.rng.random() < shift_probability
        shift_calendar: list[tuple[int, int]] = []
        if has_shift:
            max_task_duration = max(
                self._task_max_duration(operation)
                for operation in all_operations
            )
            max_release = max(job["release"] for job in jobs)
            total_max_duration = sum(
                self._task_max_duration(operation)
                for operation in all_operations
            )
            total_downtime = sum(
                end - start
                for windows in downtimes.values()
                for start, end in windows
            )
            num_shifts = self.rng.randint(2, 3)
            break_length = self.rng.randint(1, 2)
            shift_length = max(
                max_task_duration + 2,
                max_release + 1,
                math.ceil((total_max_duration + total_downtime) / num_shifts)
                + 1,
                8,
            )
            for index in range(num_shifts - 1):
                gap_start = (
                    (index + 1) * shift_length + index * break_length
                )
                shift_calendar.append(
                    (gap_start, gap_start + break_length)
                )

        features: list[str] = []
        if has_fixture:
            features.append("fixture")
            if any(capacity > 1 for capacity in fixture_capacities.values()):
                features.append("multi_fixture")
        if has_downtime:
            features.append("downtime")
        if has_shift:
            features.append("shift_calendar")
        if objective == OBJECTIVE_TOTAL_TARDINESS:
            features.append("tardiness")
        variant = "_".join(features) if features else "basic"

        return {
            "context_en": context_en,
            "context_zh": context_zh,
            "question_style": question_style,
            "variant": variant,
            "features": features,
            "objective": objective,
            "machines": machines,
            "jobs": jobs,
            "fixtures": fixtures,
            "fixture_capacities": fixture_capacities,
            "downtimes": downtimes,
            "shift_calendar": shift_calendar,
        }

    def generate_instance(self) -> cp_model.CpModel:
        """Generate an instance and return its CP-SAT model."""
        self.instance = self._generate_data()
        self.model = build_cp_model(self.instance)
        return self.model

    def solve(
        self,
        time_limit: float = DEFAULT_TIME_LIMIT,
        num_workers: int = 8,
        random_seed: int = 0,
    ) -> int | None:
        """Solve the generated model with CP-SAT.

        For makespan instances the returned objective is the optimal makespan.
        For total-tardiness instances it is the optimal total tardiness.
        """
        if self.model is None or self.instance is None:
            self.generate_instance()
        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = time_limit
        solver.parameters.num_search_workers = num_workers
        solver.parameters.random_seed = random_seed
        status = solver.solve(self.model)
        self.status = solver.status_name(status)
        self.solve_time = solver.wall_time
        self.objective = (
            int(round(solver.objective_value))
            if status in (cp_model.OPTIMAL, cp_model.FEASIBLE)
            else None
        )
        return self.objective

    def to_optmath_instance(self) -> dict:
        """Return an OptMATH-style instance payload for the generated model."""
        if self.instance is None:
            raise RuntimeError("generate_instance() must be called first")
        return {
            "subclass": "Flexible Job Shop Scheduling",
            "mathematical_expression": build_mathematical_model(self.instance),
            "lp_data": build_instance_data_text(self.instance, "en"),
            "status": self.status,
            "objective": self.objective,
            "objective_type": self.instance.get("objective", "makespan"),
            "solve_time": self.solve_time,
        }
