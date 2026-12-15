"""CP-SAT FJSP model and standalone target-code generation.

The modeling pattern is adapted from Google OR-Tools'
``examples/python/flexible_job_shop_sat.py`` (Apache-2.0). See
``third_party/or_tools/PROVENANCE.md`` for the upstream source hash.

The instance schema extends the basic flexible job shop with:

- machine-dependent setup times;
- shared fixture capacities (one or more copies);
- machine availability / downtime windows;
- a global shift calendar (shared machine-unavailable intervals);
- optional due dates and total-tardiness minimization.
"""

from __future__ import annotations

import collections
import contextlib
import io
import json
import re

from ortools.sat.python import cp_model


DEFAULT_TIME_LIMIT = 1800.0
OBJECTIVE_MAKESPAN = "makespan"
OBJECTIVE_TOTAL_TARDINESS = "total_tardiness"

CODE_TEMPLATE = '''# Modeling pattern adapted from Google OR-Tools
# examples/python/flexible_job_shop_sat.py
# Copyright 2010-2025 Google LLC, licensed under the Apache License 2.0.
import collections

from ortools.sat.python import cp_model


def solve_fjsp():
    # Instance data
    machines = __MACHINES__
    jobs = __JOBS__
    fixtures = __FIXTURES__
    fixture_capacities = __FIXTURE_CAPACITIES__
    downtimes = __DOWNTIMES__
    shift_calendar = __SHIFT_CALENDAR__
    objective = __OBJECTIVE__

    model = cp_model.CpModel()

    # A safe time horizon: max release + total/max task durations + machine
    # unavailability + global shift breaks.  A task duration includes setup.
    max_task_duration = max(
        max(setup + processing for setup, processing, _ in task["alternatives"])
        for job in jobs
        for task in job["tasks"]
    )
    horizon = (
        max(job["release"] for job in jobs)
        + sum(
            max(
                setup + processing
                for setup, processing, _ in task["alternatives"]
            )
            for job in jobs
            for task in job["tasks"]
        )
        + max_task_duration
        + sum(
            end - start
            for windows in downtimes.values()
            for start, end in windows
        )
        + sum(end - start for start, end in shift_calendar)
    )

    intervals_per_machine = collections.defaultdict(list)
    fixture_intervals = {fixture: [] for fixture in fixtures}
    starts = {}
    presences = {}
    job_ends = []

    # Create task intervals and alternative intervals, following the
    # flexible job shop example in the OR-Tools repository.
    for job_id, job in enumerate(jobs):
        previous_end = None
        for task_id, task in enumerate(job["tasks"]):
            alternatives = task["alternatives"]
            min_duration = min(
                setup + processing for setup, processing, _ in alternatives
            )
            max_duration = max(
                setup + processing for setup, processing, _ in alternatives
            )

            suffix_name = f"_j{job_id}_t{task_id}"
            start = model.new_int_var(0, horizon, "start" + suffix_name)
            duration = model.new_int_var(
                min_duration, max_duration, "duration" + suffix_name
            )
            end = model.new_int_var(0, horizon, "end" + suffix_name)
            interval = model.new_interval_var(
                start, duration, end, "interval" + suffix_name
            )
            starts[(job_id, task_id)] = start

            if previous_end is None:
                if job["release"] > 0:
                    model.add(start >= job["release"])
            else:
                model.add(start >= previous_end)
            previous_end = end

            if len(alternatives) > 1:
                l_presences = []
                for alt_id, (
                    setup,
                    processing,
                    machine_id,
                ) in enumerate(alternatives):
                    alt_duration = setup + processing
                    alt_suffix = f"{suffix_name}_a{alt_id}"
                    presence = model.new_bool_var("presence" + alt_suffix)
                    l_start = model.new_int_var(
                        0, horizon, "start" + alt_suffix
                    )
                    l_end = model.new_int_var(0, horizon, "end" + alt_suffix)
                    l_interval = model.new_optional_interval_var(
                        l_start,
                        alt_duration,
                        l_end,
                        presence,
                        "interval" + alt_suffix,
                    )
                    l_presences.append(presence)
                    model.add(start == l_start).only_enforce_if(presence)
                    model.add(duration == alt_duration).only_enforce_if(
                        presence
                    )
                    model.add(end == l_end).only_enforce_if(presence)
                    intervals_per_machine[machine_id].append(l_interval)
                    presences[(job_id, task_id, alt_id)] = presence
                model.add_exactly_one(l_presences)
            else:
                _, _, machine_id = alternatives[0]
                intervals_per_machine[machine_id].append(interval)
                presences[(job_id, task_id, 0)] = model.new_constant(1)

            if task["fixture"] is not None:
                fixture_intervals[task["fixture"]].append(interval)
        job_ends.append(previous_end)

    for machine_id, windows in downtimes.items():
        for idx, (down_start, down_end) in enumerate(windows):
            intervals_per_machine[machine_id].append(
                model.new_fixed_size_interval_var(
                    down_start,
                    down_end - down_start,
                    f"down_{machine_id}_{idx}",
                )
            )

    # All machines are unavailable during global shift-calendar breaks.
    for machine_id in range(len(machines)):
        for idx, (gap_start, gap_end) in enumerate(shift_calendar):
            intervals_per_machine[machine_id].append(
                model.new_fixed_size_interval_var(
                    gap_start,
                    gap_end - gap_start,
                    f"shift_{machine_id}_{idx}",
                )
            )

    for machine_id in range(len(machines)):
        intervals = intervals_per_machine[machine_id]
        if len(intervals) > 1:
            model.add_no_overlap(intervals)

    # Shared fixture: capacity 1 is a no-overlap constraint; a larger
    # capacity is a cumulative constraint with unit demand per operation.
    for fixture, intervals in fixture_intervals.items():
        if len(intervals) > 1:
            capacity = fixture_capacities.get(fixture, 1)
            if capacity <= 1:
                model.add_no_overlap(intervals)
            else:
                model.add_cumulative(
                    intervals, [1] * len(intervals), capacity
                )

    if objective == "makespan":
        makespan = model.new_int_var(0, horizon, "makespan")
        model.add_max_equality(makespan, job_ends)
        model.minimize(makespan)
    elif objective == "total_tardiness":
        tardiness_vars = []
        for job_id, job in enumerate(jobs):
            if job["due"] is None:
                raise ValueError("total_tardiness requires a due date per job")
            tardiness = model.new_int_var(
                0, horizon, f"tardiness_{job_id}"
            )
            model.add(tardiness >= job_ends[job_id] - job["due"])
            tardiness_vars.append(tardiness)
        model.minimize(sum(tardiness_vars))
    else:
        raise ValueError(f"Unsupported objective: {objective}")

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = __TIME_LIMIT__
    solver.parameters.num_search_workers = 8
    solver.parameters.random_seed = 0
    status = solver.solve(model)

    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        print("No feasible schedule found.")
        return

    makespan_value = max(
        solver.value(job_ends[job_id]) for job_id in range(len(jobs))
    )
    print(f"Status: {solver.status_name(status)}")
    print(f"ObjectiveType: {objective}")
    print(f"ObjectiveValue: {int(round(solver.objective_value))}")
    print(f"Makespan: {makespan_value}")
    for job_id, job in enumerate(jobs):
        for task_id, task in enumerate(job["tasks"]):
            start_value = solver.value(starts[(job_id, task_id)])
            chosen_machine = -1
            chosen_duration = -1
            for alt_id, (
                setup,
                processing,
                machine_id,
            ) in enumerate(task["alternatives"]):
                if solver.boolean_value(presences[(job_id, task_id, alt_id)]):
                    chosen_machine = machine_id
                    chosen_duration = setup + processing
            print(
                f"{task['name']}: machine={machines[chosen_machine]}, "
                f"start={start_value}, end={start_value + chosen_duration}"
            )


if __name__ == "__main__":
    solve_fjsp()
'''

CODE_BLOCK_RE = re.compile(r"```python\n(.*?)\n```", re.DOTALL)
STATUS_RE = re.compile(r"^Status:\s*(\S+)$", re.MULTILINE)
OBJECTIVE_TYPE_RE = re.compile(r"^ObjectiveType:\s*(\S+)$", re.MULTILINE)
OBJECTIVE_VALUE_RE = re.compile(r"^ObjectiveValue:\s*(-?\d+)$", re.MULTILINE)
MAKESPAN_RE = re.compile(r"^Makespan:\s*(\d+)$", re.MULTILINE)


def _machine_ids(instance: dict) -> dict[str, int]:
    return {
        machine: machine_id
        for machine_id, machine in enumerate(instance["machines"])
    }


def _fixture_capacities(instance: dict) -> dict[str, int]:
    capacities = instance.get("fixture_capacities", {})
    return {
        fixture: int(capacities.get(fixture, 1))
        for fixture in instance.get("fixtures", [])
    }


def _shift_calendar(instance: dict) -> list[tuple[int, int]]:
    return [
        (int(start), int(end))
        for start, end in instance.get("shift_calendar", [])
    ]


def _objective(instance: dict) -> str:
    return instance.get("objective", OBJECTIVE_MAKESPAN)


def _operation_alternatives(
    instance: dict, operation: dict
) -> list[tuple[int, int, int]]:
    machine_ids = _machine_ids(instance)
    setups = operation.get("setup", {})
    return [
        (
            int(setups.get(machine, 0)),
            int(processing_time),
            machine_ids[machine],
        )
        for machine, processing_time in operation["eligible"].items()
    ]


def _task_max_duration(instance: dict, operation: dict) -> int:
    return max(
        setup + processing
        for setup, processing, _ in _operation_alternatives(instance, operation)
    )


def _horizon(instance: dict) -> int:
    jobs = instance["jobs"]
    downtimes = instance.get("downtimes", {})
    shift_calendar = _shift_calendar(instance)
    task_max_durations = [
        _task_max_duration(instance, operation)
        for job in jobs
        for operation in job["operations"]
    ]
    return (
        max(job["release"] for job in jobs)
        + sum(task_max_durations)
        + max(task_max_durations)
        + sum(
            end - start
            for windows in downtimes.values()
            for start, end in windows
        )
        + sum(end - start for start, end in shift_calendar)
    )


def build_cp_model(instance: dict) -> cp_model.CpModel:
    """Build the in-process CP-SAT model for an FJSP instance.

    This mirrors the standalone program emitted in the target completion.
    """
    model = cp_model.CpModel()
    machine_ids = _machine_ids(instance)
    machines = instance["machines"]
    jobs = instance["jobs"]
    fixtures = instance.get("fixtures", [])
    fixture_capacities = _fixture_capacities(instance)
    downtimes = instance.get("downtimes", {})
    shift_calendar = _shift_calendar(instance)
    objective = _objective(instance)
    horizon = _horizon(instance)

    intervals_per_machine = collections.defaultdict(list)
    fixture_intervals = {fixture: [] for fixture in fixtures}
    job_ends = []

    for job in jobs:
        previous_end = None
        for operation in job["operations"]:
            alternatives = _operation_alternatives(instance, operation)
            min_duration = min(setup + processing for setup, processing, _ in alternatives)
            max_duration = max(setup + processing for setup, processing, _ in alternatives)

            start = model.new_int_var(0, horizon, "start")
            duration = model.new_int_var(
                min_duration, max_duration, "duration"
            )
            end = model.new_int_var(0, horizon, "end")
            interval = model.new_interval_var(start, duration, end, "interval")

            if previous_end is None:
                if job["release"] > 0:
                    model.add(start >= job["release"])
            else:
                model.add(start >= previous_end)
            previous_end = end

            if len(alternatives) > 1:
                presences = []
                for setup, processing, machine_id in alternatives:
                    alt_duration = setup + processing
                    presence = model.new_bool_var("presence")
                    alt_start = model.new_int_var(0, horizon, "alt_start")
                    alt_end = model.new_int_var(0, horizon, "alt_end")
                    alt_interval = model.new_optional_interval_var(
                        alt_start,
                        alt_duration,
                        alt_end,
                        presence,
                        "alt_interval",
                    )
                    presences.append(presence)
                    model.add(start == alt_start).only_enforce_if(presence)
                    model.add(duration == alt_duration).only_enforce_if(
                        presence
                    )
                    model.add(end == alt_end).only_enforce_if(presence)
                    intervals_per_machine[machine_id].append(alt_interval)
                model.add_exactly_one(presences)
            else:
                _, _, machine_id = alternatives[0]
                intervals_per_machine[machine_id].append(interval)

            if operation["fixture"] is not None:
                fixture_intervals[operation["fixture"]].append(interval)
        job_ends.append(previous_end)

    for machine, windows in downtimes.items():
        for down_start, down_end in windows:
            intervals_per_machine[machine_ids[machine]].append(
                model.new_fixed_size_interval_var(
                    down_start, down_end - down_start, "down"
                )
            )

    for machine_id in range(len(machines)):
        for gap_start, gap_end in shift_calendar:
            intervals_per_machine[machine_id].append(
                model.new_fixed_size_interval_var(
                    gap_start, gap_end - gap_start, "shift"
                )
            )

    for machine_id in range(len(machines)):
        intervals = intervals_per_machine[machine_id]
        if len(intervals) > 1:
            model.add_no_overlap(intervals)

    for fixture, intervals in fixture_intervals.items():
        if len(intervals) > 1:
            capacity = fixture_capacities.get(fixture, 1)
            if capacity <= 1:
                model.add_no_overlap(intervals)
            else:
                model.add_cumulative(
                    intervals, [1] * len(intervals), capacity
                )

    if objective == OBJECTIVE_MAKESPAN:
        makespan = model.new_int_var(0, horizon, "makespan")
        model.add_max_equality(makespan, job_ends)
        model.minimize(makespan)
    elif objective == OBJECTIVE_TOTAL_TARDINESS:
        tardiness_vars = []
        for job_id, job in enumerate(jobs):
            due = job.get("due")
            if due is None:
                raise ValueError("total_tardiness requires a due date per job")
            tardiness = model.new_int_var(
                0, horizon, f"tardiness_{job_id}"
            )
            model.add(tardiness >= job_ends[job_id] - due)
            tardiness_vars.append(tardiness)
        model.minimize(sum(tardiness_vars))
    else:
        raise ValueError(f"Unsupported objective: {objective}")

    return model


def solve_cp_model(
    instance: dict,
    time_limit: float = DEFAULT_TIME_LIMIT,
    num_workers: int = 8,
    random_seed: int = 0,
) -> tuple[str, int | None, float]:
    """Solve an instance with CP-SAT and return (status, objective, wall_time)."""
    model = build_cp_model(instance)
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit
    solver.parameters.num_search_workers = num_workers
    solver.parameters.random_seed = random_seed
    status = solver.solve(model)
    status_name = solver.status_name(status)
    objective = (
        int(round(solver.objective_value))
        if status in (cp_model.OPTIMAL, cp_model.FEASIBLE)
        else None
    )
    return status_name, objective, solver.wall_time


def quote(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def format_jobs_for_code(instance: dict) -> str:
    machine_ids = _machine_ids(instance)
    lines = ["["]
    for job in instance["jobs"]:
        due = job.get("due")
        due_value = "None" if due is None else str(int(due))
        lines.append("        {")
        lines.append(f'            "name": {quote(job["name"])},')
        lines.append(f'            "release": {job["release"]},')
        lines.append(f'            "due": {due_value},')
        lines.append('            "tasks": [')
        for operation in job["operations"]:
            alternatives = ", ".join(
                f"({setup}, {processing}, {machine_id})"
                for setup, processing, machine_id in _operation_alternatives(
                    instance, operation
                )
            )
            fixture_value = (
                "None"
                if operation["fixture"] is None
                else quote(operation["fixture"])
            )
            lines.append(
                "                {"
                + f'"name": {quote(operation["name"])}, '
                + f'"alternatives": [{alternatives}], '
                + f'"fixture": {fixture_value}'
                + "},"
            )
        lines.append("            ],")
        lines.append("        },")
    lines.append("    ]")
    return "\n".join(lines)


def format_downtimes_for_code(instance: dict) -> str:
    downtimes = instance.get("downtimes", {})
    if not downtimes:
        return "{}"
    machine_ids = _machine_ids(instance)
    items = []
    for machine in sorted(downtimes, key=lambda name: machine_ids[name]):
        windows = ", ".join(
            f"({start}, {end})" for start, end in downtimes[machine]
        )
        items.append(f"{machine_ids[machine]}: [{windows}]")
    return "{" + ", ".join(items) + "}"


def build_python_code(instance: dict) -> str:
    """Render the standalone CP-SAT program for an instance."""
    code = CODE_TEMPLATE
    code = code.replace(
        "__MACHINES__", json.dumps(instance["machines"], ensure_ascii=False)
    )
    code = code.replace("__JOBS__", format_jobs_for_code(instance))
    code = code.replace(
        "__FIXTURES__", json.dumps(instance.get("fixtures", []), ensure_ascii=False)
    )
    code = code.replace(
        "__FIXTURE_CAPACITIES__",
        json.dumps(_fixture_capacities(instance), ensure_ascii=False),
    )
    code = code.replace("__DOWNTIMES__", format_downtimes_for_code(instance))
    code = code.replace(
        "__SHIFT_CALENDAR__",
        json.dumps(_shift_calendar(instance), ensure_ascii=False),
    )
    code = code.replace("__OBJECTIVE__", quote(_objective(instance)))
    code = code.replace("__TIME_LIMIT__", repr(DEFAULT_TIME_LIMIT))
    return code


def execute_python_code(code: str, label: str) -> str:
    stdout = io.StringIO()
    try:
        with contextlib.redirect_stdout(stdout):
            exec(
                compile(code, f"<{label}>", "exec"),
                {"__name__": "__main__"},
            )
    except Exception as exc:
        raise ValueError(f"{label}: generated code failed: {exc}") from exc
    return stdout.getvalue()


def _parse_int(pattern: re.Pattern[str], output: str) -> int | None:
    match = pattern.search(output)
    return int(match.group(1)) if match else None


def parse_program_output(output: str) -> dict:
    """Parse the status/objective/makespan lines printed by a generated program.

    New programs print ``ObjectiveType``, ``ObjectiveValue`` and ``Makespan``.
    Older programs only print ``Status`` and ``Makespan``; for those,
    ``objective_type`` and ``objective_value`` are returned as ``None``.
    """
    status_match = STATUS_RE.search(output)
    objective_type_match = OBJECTIVE_TYPE_RE.search(output)
    return {
        "status": status_match.group(1) if status_match else None,
        "objective_type": (
            objective_type_match.group(1) if objective_type_match else None
        ),
        "objective_value": _parse_int(OBJECTIVE_VALUE_RE, output),
        "makespan": _parse_int(MAKESPAN_RE, output),
    }


def run_generated_program(code: str, label: str) -> dict:
    output = execute_python_code(code, label)
    return parse_program_output(output)
