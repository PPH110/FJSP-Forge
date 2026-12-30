"""CP-SAT FJSP model and standalone target-code generation.

Adapted and modified from Google OR-Tools' flexible job shop example.
Copyright 2010-2025 Google LLC, Apache License 2.0.

The instance schema extends the basic flexible job shop with:

- machine-dependent setup times;
- shared fixture capacities (one or more copies);
- machine availability / downtime windows;
- a global shift calendar (shared machine-unavailable intervals);
- optional hard deadlines, and soft due dates for total-tardiness minimization.
"""

from __future__ import annotations

import ast
import collections
import json
import math
import re

from ortools.sat.python import cp_model
from fjsp_forge.common.execution import (
    DEFAULT_GENERATED_PROGRAM_TIMEOUT_SECONDS, MAX_GENERATED_CODE_BYTES,
    MAX_GENERATED_OUTPUT_BYTES, GeneratedProgramError, _execute_verified_python,
)
from .schema import TIME_UNITS, pause_policy, physical_ir, validate_fjsp_instance


DEFAULT_TIME_LIMIT = 1800.0
OBJECTIVE_MAKESPAN = "makespan"
OBJECTIVE_TOTAL_TARDINESS = "total_tardiness"


def merge_intervals(
    windows: list[tuple[int, int]] | list[list[int]],
) -> list[tuple[int, int]]:
    """Validate and merge overlapping or adjacent half-open intervals."""
    merged: list[tuple[int, int]] = []
    for start, end in sorted((a, b) for a, b in windows):
        if type(start) is not int or type(end) is not int or start < 0 or end <= start:
            raise ValueError(f"Invalid unavailable interval [{start}, {end})")
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged

_PROGRAM_HEAD = '''# Adapted and modified from the Google OR-Tools flexible job shop example.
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
    time_unit = __TIME_UNIT__

    def merge_intervals(windows):
        merged = []
        for start, end in sorted((int(a), int(b)) for a, b in windows):
            if start < 0 or end <= start:
                raise ValueError(f"Invalid unavailable interval [{start}, {end})")
            if merged and start <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], end))
            else:
                merged.append((start, end))
        return merged

    model = cp_model.CpModel()

    # Serial processing after all outages bounds the horizon; deadlines may still conflict.
    all_unavailable = list(shift_calendar)
    all_unavailable.extend(window for windows in downtimes.values() for window in windows)
    last_unavailable_end = max((end for _, end in all_unavailable), default=0)
    total_max_duration = sum(
        max(setup + processing for setup, processing, _ in task["alternatives"])
        for job in jobs
        for task in job["tasks"]
    )
    horizon = max(max(job["release"] for job in jobs), last_unavailable_end) + total_max_duration

    intervals_per_machine = collections.defaultdict(list)
    fixture_intervals = {fixture: [] for fixture in fixtures}
    starts = {}
    presences = {}
    job_ends = []

'''

_V1_OPERATIONS = '''    # Choose one machine and reserve the whole setup and processing interval.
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
        # Hard deadlines must not be violated, unlike soft due dates.
        if job.get("deadline") is not None:
            model.add(previous_end <= job["deadline"])
        job_ends.append(previous_end)

    # Merge machine downtime and global breaks before adding fixed intervals.
    for machine_id in range(len(machines)):
        windows = merge_intervals(
            list(downtimes.get(machine_id, [])) + list(shift_calendar)
        )
        for idx, (gap_start, gap_end) in enumerate(windows):
            intervals_per_machine[machine_id].append(
                model.new_fixed_size_interval_var(
                    gap_start,
                    gap_end - gap_start,
                    f"unavailable_{machine_id}_{idx}",
                )
            )

'''

_PROGRAM_SOLVE = '''    for machine_id in range(len(machines)):
        intervals = intervals_per_machine[machine_id]
        if len(intervals) > 1:
            model.add_no_overlap(intervals)

    # Fixture intervals span the full setup-plus-processing operation.
    # Capacity 1 is no-overlap; larger capacities use a cumulative constraint.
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

    # Never report a timeout or a malformed model as proof of infeasibility.
    print(f"Status: {solver.status_name(status)}")
    print(f"TimeUnit: {time_unit}")
    print(f"ObjectiveType: {objective}")
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return

    makespan_value = max(
        solver.value(job_ends[job_id]) for job_id in range(len(jobs))
    )
    print(f"ObjectiveValue: {int(round(solver.objective_value))}")
    print(f"Makespan: {makespan_value}")
    for job_id, job in enumerate(jobs):
        for task_id, task in enumerate(job["tasks"]):
            start_value = solver.value(starts[(job_id, task_id)])
'''

_V1_OUTPUT = '''            chosen_machine = -1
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
                f"Schedule: {task['name']}: machine={machines[chosen_machine]}, "
                f"start={start_value}, end={start_value + chosen_duration}"
            )


if __name__ == "__main__":
    solve_fjsp()
'''

# Keep the published V1 programs byte-for-byte reproducible for legacy inputs.
CODE_TEMPLATE = _PROGRAM_HEAD + _V1_OPERATIONS + _PROGRAM_SOLVE + _V1_OUTPUT

_POLICY_OPERATIONS = '''    pause_policy = __PAUSE_POLICY__
    ends, ticks = {}, {}
    closed = {}
    for machine_id in range(len(machines)):
        closed[machine_id] = merge_intervals(
            list(downtimes.get(machine_id, [])) + list(shift_calendar)
        )
        if pause_policy != "calendar_only":
            for a, b in closed[machine_id]:
                intervals_per_machine[machine_id].append(model.new_fixed_size_interval_var(a, b-a, "closed"))

    def work_clock(boundary, is_end, windows, presence):
        # Subtract completed closures. The first and last actual ticks must be open.
        lost = []
        for a, b in windows:
            later = model.new_bool_var("after_gap")
            model.add(boundary >= b + int(is_end)).only_enforce_if([presence, later])
            model.add(boundary <= a - int(not is_end)).only_enforce_if([presence, later.Not()])
            lost.append((b-a) * later)
        return boundary - sum(lost)

    for job_id, job in enumerate(jobs):
        previous_end = None
        for task_id, task in enumerate(job["tasks"]):
            key = (job_id, task_id)
            start = starts[key] = model.new_int_var(0, horizon, "start")
            end = ends[key] = model.new_int_var(0, horizon, "end")
            span = model.new_int_var(1, horizon, "elapsed")
            interval = model.new_interval_var(start, span, end, "reservation")
            if previous_end is None:
                if job["release"] > 0:
                    model.add(start >= job["release"])
            else:
                model.add(start >= previous_end)
            previous_end = end
            options = []
            for alt_id, (setup, processing, machine_id) in enumerate(task["alternatives"]):
                presence = model.new_bool_var("chosen")
                presences[(job_id, task_id, alt_id)] = presence
                options.append(presence)
                uses = intervals_per_machine[machine_id]
                alt_duration = setup + processing
                if pause_policy == "flexible":
                    # Each selected tick uses the same machine; idle gaps may serve other jobs.
                    work = [model.new_int_var(0, horizon-1, "tick") for _ in range(alt_duration)]
                    ticks[(job_id, task_id, alt_id)] = work
                    model.add(start == work[0]).only_enforce_if(presence)
                    model.add(end == work[-1]+1).only_enforce_if(presence)
                    for i, t in enumerate(work):
                        if i:
                            model.add(t >= work[i-1]+1).only_enforce_if(presence)
                        uses.append(model.new_optional_fixed_size_interval_var(t, 1, presence, "work"))
                else:
                    windows = closed[machine_id] if pause_policy == "calendar_only" else []
                    begin = work_clock(start, False, windows, presence)
                    finish = work_clock(end, True, windows, presence)
                    model.add(finish - begin == alt_duration).only_enforce_if(presence)
                    uses.append(model.new_optional_interval_var(start, span, end, presence, "machine"))
            model.add_exactly_one(options)
            if task["fixture"] is not None:
                fixture_intervals[task["fixture"]].append(interval)
        # Hard deadlines must not be violated, unlike soft due dates.
        if job.get("deadline") is not None:
            model.add(previous_end <= job["deadline"])
        job_ends.append(previous_end)

'''

_POLICY_OUTPUT = '''            end_value = solver.value(ends[(job_id, task_id)])
            alt_id = next(i for i in range(len(task["alternatives"]))
                          if solver.boolean_value(presences[(job_id, task_id, i)]))
            chosen_machine = task["alternatives"][alt_id][2]
            extra = ""
            if pause_policy == "flexible":
                pieces = merge_intervals([(solver.value(t), solver.value(t)+1)
                                          for t in ticks[(job_id, task_id, alt_id)]])
                extra = f", segments={[list(pair) for pair in pieces]}"
            print(f"Schedule: {task['name']}: machine={machines[chosen_machine]}, "
                  f"start={start_value}, end={end_value}{extra}")


if __name__ == "__main__":
    solve_fjsp()
'''

_POLICY_TEMPLATE = _PROGRAM_HEAD + _POLICY_OPERATIONS + _PROGRAM_SOLVE + _POLICY_OUTPUT

CODE_BLOCK_RE = re.compile(r"```python\n(.*?)\n```", re.DOTALL)
STATUS_RE = re.compile(r"^Status:\s*(\S+)$", re.MULTILINE)
OBJECTIVE_TYPE_RE = re.compile(r"^ObjectiveType:\s*(\S+)$", re.MULTILINE)
OBJECTIVE_VALUE_RE = re.compile(r"^ObjectiveValue:\s*(-?\d+)$", re.MULTILINE)
MAKESPAN_RE = re.compile(r"^Makespan:\s*(\d+)$", re.MULTILINE)
TIME_UNIT_RE = re.compile(r"^TimeUnit:\s*(.+)$", re.MULTILINE)
SCHEDULE_RE = re.compile(
    r"^Schedule: (?P<operation>[^:\r\n]+): machine=(?P<machine>[^,\r\n]+), "
    r"start=(?P<start>\d+), end=(?P<end>\d+)(?:, segments=(?P<segments>\[[\d, \[\]]+\]))?$",
    re.MULTILINE,
)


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
    all_unavailable = list(shift_calendar)
    all_unavailable.extend(
        window for windows in downtimes.values() for window in windows
    )
    last_unavailable_end = max((end for _, end in all_unavailable), default=0)
    return max(max(job["release"] for job in jobs), last_unavailable_end) + sum(
        task_max_durations
    )


def _closures(instance: dict, machine: str) -> list[tuple[int, int]]:
    return merge_intervals([*instance.get("shift_calendar", ()),
                            *instance.get("downtimes", {}).get(machine, ())])


def work_segments(instance: dict, row: dict) -> list[tuple[int, int]]:
    """Recover actual work (setup first) independently of the CP encoding."""
    start, end = row["start"], row["end"]
    policy = pause_policy(instance)
    if policy == "non_interruptible":
        return [(start, end)]
    if policy == "flexible":
        spans = row.get("segments")
        if not isinstance(spans, list) or not spans:
            raise ValueError("flexible schedules require a nonempty segments list")
        result = []
        for span in spans:
            if (not isinstance(span, (list, tuple)) or len(span) != 2
                    or any(type(t) is not int for t in span)
                    or not start <= span[0] < span[1] <= end
                    or (result and result[-1][1] > span[0])):
                raise ValueError("invalid or overlapping flexible segments")
            result.append(tuple(span))
        return result
    result = []
    cursor = start
    for a, b in _closures(instance, row["machine"]):
        if a >= end:
            break
        if cursor < a:
            result.append((cursor, a))
        cursor = max(cursor, b)
    if cursor < end:
        result.append((cursor, end))
    return result


def _reserve_work(model, policy, start, end, chosen, effort, windows, horizon, intervals):
    """Calendar crossings are all-or-none; only flexible work can yield the machine."""
    if policy == "flexible":
        ticks = [model.new_int_var(0, horizon - 1, "work") for _ in range(effort)]
        model.add(start == ticks[0]).only_enforce_if(chosen)
        model.add(end == ticks[-1] + 1).only_enforce_if(chosen)
        for previous, current in zip(ticks, ticks[1:]):
            model.add(previous < current).only_enforce_if(chosen)
        for tick in ticks:
            intervals.append(model.new_optional_fixed_size_interval_var(tick, 1, chosen, "tick"))
        return ticks

    gaps = []
    if policy == "calendar_only":
        for a, b in windows:
            before, after, spanning = (model.new_bool_var(label) for label in ("before", "after", "spans"))
            model.add(before + after + spanning == chosen)
            model.add(end <= a).only_enforce_if(before)
            model.add(start >= b).only_enforce_if(after)
            # No idle leading/trailing ticks: both sides of a pause must do work.
            model.add(start < a).only_enforce_if(spanning)
            model.add(end > b).only_enforce_if(spanning)
            gaps.append((b - a) * spanning)
    span = model.new_int_var(effort, horizon, "elapsed")
    model.add(span == effort + sum(gaps))
    intervals.append(model.new_optional_interval_var(start, span, end, chosen, "machine_use"))
    return []


def build_cp_model(instance: dict) -> cp_model.CpModel:
    """Build the in-process CP-SAT model for an FJSP instance."""
    return _build(instance, {}, 0)


def _build(instance, bindings, cut):
    validate_fjsp_instance(instance)
    model = cp_model.CpModel()
    machine_ids = _machine_ids(instance)
    machines = instance["machines"]
    jobs = instance["jobs"]
    fixtures = instance.get("fixtures", [])
    fixture_capacities = _fixture_capacities(instance)
    policy = pause_policy(instance)
    windows = {idx: _closures(instance, name) for name, idx in machine_ids.items()}
    objective = _objective(instance)
    horizon = _horizon(instance) + cut

    intervals_per_machine = collections.defaultdict(list)
    fixture_intervals = {fixture: [] for fixture in fixtures}
    job_ends = []

    for job in jobs:
        previous_end = None
        for operation in job["operations"]:
            alternatives = _operation_alternatives(instance, operation)
            min_duration = min(setup + processing for setup, processing, _ in alternatives)
            start = model.new_int_var(0, horizon, "start")
            duration = model.new_int_var(min_duration, horizon, "duration")
            end = model.new_int_var(0, horizon, "end")
            interval = model.new_interval_var(start, duration, end, "interval")

            if previous_end is None:
                if job["release"] > 0:
                    model.add(start >= job["release"])
            else:
                model.add(start >= previous_end)
            previous_end = end

            options = {}
            for setup, processing, idx in alternatives:
                chosen = model.new_bool_var("chosen")
                ticks = _reserve_work(model, policy, start, end, chosen, setup + processing,
                                      windows[idx], horizon, intervals_per_machine[idx])
                options[machines[idx]] = (chosen, ticks)
            model.add_exactly_one(chosen for chosen, _ in options.values())
            bindings[operation["name"]] = (start, end, options)

            if operation.get("fixture") is not None:
                fixture_intervals[operation["fixture"]].append(interval)
        if job.get("deadline") is not None:
            model.add(previous_end <= job["deadline"])
        job_ends.append(previous_end)

    if policy != "calendar_only":
        for idx, closures in windows.items():
            for a, b in closures:
                intervals_per_machine[idx].append(model.new_fixed_size_interval_var(a, b - a, "down"))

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


def solve_built_model(
    model: cp_model.CpModel,
    time_limit: float = DEFAULT_TIME_LIMIT,
    num_workers: int = 8,
    random_seed: int = 0,
) -> tuple[str, int | None, float]:
    """Solve a built model without confusing feasible and optimal results."""
    if type(time_limit) not in (int, float) or not math.isfinite(time_limit) or time_limit <= 0:
        raise ValueError("time_limit must be positive and finite")
    if type(num_workers) is not int or num_workers < 1:
        raise ValueError("num_workers must be a positive integer")
    if type(random_seed) is not int or not 0 <= random_seed < 2**31:
        raise ValueError("random_seed must be a nonnegative 32-bit signed integer")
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


def solve_cp_model(
    instance: dict,
    time_limit: float = DEFAULT_TIME_LIMIT,
    num_workers: int = 8,
    random_seed: int = 0,
) -> tuple[str, int | None, float]:
    """Solve an instance with CP-SAT and return (status, objective, wall_time)."""
    return solve_built_model(build_cp_model(instance), time_limit, num_workers, random_seed)


def _fix_prefix(model, bindings, history, cut):
    """Only the prefix is binding. New orders absent from history start no earlier than cut."""
    rows = history.get("schedule") if isinstance(history, dict) else history
    if not isinstance(rows, list):
        raise ValueError("history must be a schedule list or solution")
    started = {}
    seen = set()
    for row in rows:
        if (not isinstance(row, dict) or not isinstance(row.get("operation"), str)
                or row["operation"] in seen or type(row.get("start")) is not int
                or type(row.get("end")) is not int or not 0 <= row["start"] < row["end"]):
            raise ValueError("invalid or duplicate historical operation")
        name = row["operation"]
        seen.add(name)
        if row["start"] < cut:
            if (name not in bindings or not isinstance(row.get("machine"), str)
                    or row["machine"] not in bindings[name][2]):
                raise ValueError("a started operation cannot disappear or change machine")
            started[name] = row
    for name, (start, end, options) in bindings.items():
        if name not in started:
            model.add(start >= cut)
            continue
        row = started[name]
        chosen, ticks = options[row["machine"]]
        model.add(chosen == 1)
        model.add(start == row["start"])
        model.add(end == row["end"] if row["end"] <= cut else end > cut)
        # Calendar-only work before cut is deterministic from the unchanged
        # historical calendar, start and machine. Voluntary pauses are not.
        if ticks:
            segments = work_segments({"pause_policy": "flexible"}, row)
            if segments[0][0] != row["start"] or segments[-1][1] != row["end"]:
                raise ValueError("historical work segments disagree with the reported boundaries")
            count = 0
            for a, b in segments:
                for value in range(a, min(b, cut)):
                    if count == len(ticks):
                        raise ValueError("historical work exceeds the new workload")
                    model.add(ticks[count] == value)
                    count += 1
            if count < len(ticks):
                model.add(ticks[count] >= cut)


def solve_frozen_schedule(instance: dict, history, cut: int, *, time_limit=30, num_workers=4) -> dict:
    """Re-optimize with a known prefix. Past calendars and workloads must be unchanged.

    A zero cut needs no history. At cut, a previously planned but not started
    operation may be rescheduled, including one originally starting exactly there.
    """
    if type(cut) is not int or cut < 0:
        raise ValueError("cut must be a nonnegative integer")
    if type(time_limit) not in (int, float) or not math.isfinite(time_limit) or time_limit <= 0:
        raise ValueError("time_limit must be positive and finite")
    if type(num_workers) is not int or num_workers < 1:
        raise ValueError("num_workers must be a positive integer")
    bindings = {}
    model = _build(instance, bindings, cut)
    if cut:
        _fix_prefix(model, bindings, history, cut)
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit
    solver.parameters.num_search_workers = num_workers
    solver.parameters.random_seed = 0
    status = solver.solve(model)
    result = {"status": solver.status_name(status), "objective_type": _objective(instance),
              "time_unit": instance["time_unit"], "objective_value": None, "makespan": None, "schedule": []}
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return result
    for name, (start, end, options) in bindings.items():
        machine = next(m for m, (flag, _) in options.items() if solver.boolean_value(flag))
        row = {"operation": name, "machine": machine, "start": solver.value(start), "end": solver.value(end)}
        ticks = options[machine][1]
        if ticks:
            row["segments"] = [list(pair) for pair in merge_intervals(
                [(solver.value(t), solver.value(t) + 1) for t in ticks])]
        result["schedule"].append(row)
    result["objective_value"] = int(round(solver.objective_value))
    result["makespan"] = max(row["end"] for row in result["schedule"])
    errors = validate_schedule(instance, result)
    if errors:
        raise ValueError(f"Replanned schedule failed independent validation: {errors[:3]}")
    return result


def quote(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def format_jobs_for_code(instance: dict) -> str:
    lines = ["["]
    for job in instance["jobs"]:
        due = job.get("due")
        due_value = "None" if due is None else str(int(due))
        lines.append("        {")
        lines.append(f'            "name": {quote(job["name"])},')
        lines.append(f'            "release": {job["release"]},')
        lines.append(f'            "due": {due_value},')
        if job.get("deadline") is not None:
            lines.append(f'            "deadline": {job["deadline"]},')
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
                if operation.get("fixture") is None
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


_CHINESE_COMMENTS = {
    "Adapted and modified from the Google OR-Tools flexible job shop example.":
        "本程序根据 Google OR-Tools 柔性作业车间示例改编并修改。",
    "Copyright 2010-2025 Google LLC, licensed under the Apache License 2.0.":
        "Copyright 2010-2025 Google LLC，采用 Apache License 2.0 许可。",
    "Instance data": "生产数据：候选项依次为准备时间、加工时间和从零计数的机器编号。",
    "Serial processing after all outages bounds the horizon; deadlines may still conflict.":
        "最后一次停机后串行加工可给出规划时域上界，硬截止条件仍可能导致无解。",
    "Choose one machine and reserve the whole setup and processing interval.":
        "为每道工序选择一台机器，准备和加工期间持续占用机器。",
    "Hard deadlines must not be violated, unlike soft due dates.":
        "硬截止时间必须满足；用于计算拖期的交期允许超出。",
    "Merge machine downtime and global breaks before adding fixed intervals.":
        "合并单机停机和全车间休息时间，再设置固定的不可用时段。",
    "Subtract completed closures. The first and last actual ticks must be open.":
        "扣除已结束的停工时段；首次和末次工作必须落在可用时段。",
    "Each selected tick uses the same machine; idle gaps may serve other jobs.":
        "所有工作片段固定在同一台机器；暂停时允许其他工件使用该机器。",
    "Fixture intervals span the full setup-plus-processing operation.":
        "夹具占用覆盖准备和加工的整个区间。",
    "Capacity 1 is no-overlap; larger capacities use a cumulative constraint.":
        "夹具仅有一份时禁止重叠；多份时使用累计容量约束。",
    "Never report a timeout or a malformed model as proof of infeasibility.":
        "保留求解状态，不将超时或模型错误误判为已证明无解。",
}


def build_python_code(instance: dict, language: str = "en") -> str:
    """Render one executable solver; only its comments differ by language."""
    validate_fjsp_instance(instance)
    if language not in ("en", "zh"):
        raise ValueError("language must be en or zh")
    template = _POLICY_TEMPLATE if "pause_policy" in instance else CODE_TEMPLATE
    if language == "zh":
        template = re.sub(r"^( *)# (.+)$", lambda m: m[1] + "# " + _CHINESE_COMMENTS[m[2]],
                          template, flags=re.MULTILINE)
    literals = {
        "MACHINES": json.dumps(instance["machines"], ensure_ascii=False),
        "JOBS": format_jobs_for_code(instance),
        "FIXTURES": json.dumps(instance.get("fixtures", []), ensure_ascii=False),
        "FIXTURE_CAPACITIES": json.dumps(_fixture_capacities(instance), ensure_ascii=False),
        "DOWNTIMES": format_downtimes_for_code(instance),
        "SHIFT_CALENDAR": json.dumps(_shift_calendar(instance)),
        "OBJECTIVE": quote(_objective(instance)),
        "TIME_UNIT": quote(instance["time_unit"]),
        "PAUSE_POLICY": quote(pause_policy(instance)),
        "TIME_LIMIT": repr(DEFAULT_TIME_LIMIT),
    }
    # One pass prevents names that resemble template markers from being rewritten.
    return re.sub(r"__([A-Z_]+)__", lambda m: literals[m[1]], template)


def _parse_source(code: str, label: str) -> ast.Module:
    if not isinstance(code, str):
        raise TypeError("code must be str")
    if len(code.encode("utf-8")) > MAX_GENERATED_CODE_BYTES:
        raise GeneratedProgramError(f"{label}: generated code exceeds size limit")
    try:
        return ast.parse(code, filename=f"<{label}>")
    except (SyntaxError, ValueError, RecursionError) as exc:
        raise GeneratedProgramError(f"{label}: invalid generated Python: {exc}") from exc


def _parse_literals(tree: ast.Module) -> dict:
    functions = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "solve_fjsp"]
    if len(functions) != 1:
        raise GeneratedProgramError("expected exactly one solve_fjsp function")
    fields = {"machines", "jobs", "fixtures", "fixture_capacities", "downtimes",
              "shift_calendar", "objective", "time_unit"}
    data = {}
    for node in functions[0].body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
            if isinstance(target, ast.Name) and (target.id in fields or target.id == "pause_policy"):
                if target.id in data:
                    raise GeneratedProgramError(f"duplicate instance assignment: {target.id}")
                data[target.id] = ast.literal_eval(node.value)
    if not fields.issubset(data):
        raise GeneratedProgramError(f"missing instance fields: {sorted(fields - data.keys())}")

    machines = data["machines"]
    if not isinstance(machines, list) or not isinstance(data["jobs"], list):
        raise GeneratedProgramError("jobs and machines must be lists")

    def machine_name(index: int) -> str:
        if type(index) is not int or not 0 <= index < len(machines):
            raise GeneratedProgramError("invalid machine index")
        return machines[index]

    for job in data["jobs"]:
        operations = []
        for task in job.pop("tasks"):
            eligible, setup = {}, {}
            for prep, duration, machine_id in task["alternatives"]:
                machine = machine_name(machine_id)
                if machine in eligible:
                    raise GeneratedProgramError("duplicate eligible machine")
                eligible[machine], setup[machine] = duration, prep
            operations.append({"name": task["name"], "eligible": eligible,
                               "setup": setup, "fixture": task.get("fixture")})
        job["operations"] = operations
    data["downtimes"] = {machine_name(k): v for k, v in data["downtimes"].items()}
    return physical_ir(data)


def parse_instance_from_code(code: str) -> dict:
    """Read literal parameters without executing code or certifying program logic."""
    try:
        return _parse_literals(_parse_source(code, "instance"))
    except (ValueError, TypeError, AttributeError, KeyError, RecursionError) as exc:
        raise GeneratedProgramError(f"invalid FJSP instance literals: {exc}") from exc


def _validate_generated_program_source(code: str, label: str) -> None:
    tree = _parse_source(code, label)
    try:
        instance = _parse_literals(tree)
        canonical = ast.parse(build_python_code(instance))
    except (ValueError, TypeError, AttributeError, KeyError, RecursionError) as exc:
        raise GeneratedProgramError(f"{label}: invalid FJSP instance literals: {exc}") from exc
    if ast.dump(tree) != ast.dump(canonical):
        raise GeneratedProgramError(f"{label}: program does not match the canonical FJSP renderer")


def execute_python_code(
    code: str,
    label: str,
    *,
    timeout_seconds: float = DEFAULT_GENERATED_PROGRAM_TIMEOUT_SECONDS,
    max_output_bytes: int = MAX_GENERATED_OUTPUT_BYTES,
) -> str:
    """Execute only a canonical generated FJSP program.

    The canonical AST check limits this API to code rendered from a
    literal FJSP instance. It is an integrity gate, not a security sandbox.
    """
    _validate_generated_program_source(code, label)
    return _execute_verified_python(
        code,
        label,
        timeout_seconds=timeout_seconds,
        max_output_bytes=max_output_bytes,
    )


def parse_program_output(output: str) -> dict:
    """Read the standalone solver protocol, preserving unsuccessful statuses."""
    if not isinstance(output, str):
        raise TypeError("output must be str")
    # OR-Tools on Windows may emit CRLF. Anchor-based records are defined on
    # logical lines, so normalize line endings before applying their regexes.
    output = output.replace("\r\n", "\n").replace("\r", "\n")
    if len(output.encode("utf-8")) > MAX_GENERATED_OUTPUT_BYTES:
        raise GeneratedProgramError("program output exceeds size limit")
    status_matches = list(STATUS_RE.finditer(output))
    objective_type_matches = list(OBJECTIVE_TYPE_RE.finditer(output))
    objective_value_matches = list(OBJECTIVE_VALUE_RE.finditer(output))
    makespan_matches = list(MAKESPAN_RE.finditer(output))
    time_unit_matches = list(TIME_UNIT_RE.finditer(output))
    return {
        "status": status_matches[0].group(1) if len(status_matches) == 1 else None,
        "objective_type": (
            objective_type_matches[0].group(1)
            if len(objective_type_matches) == 1
            else None
        ),
        "objective_value": (
            int(objective_value_matches[0].group(1))
            if len(objective_value_matches) == 1 else None
        ),
        "makespan": (
            int(makespan_matches[0].group(1))
            if len(makespan_matches) == 1 else None
        ),
        "time_unit": (
            time_unit_matches[0].group(1).strip()
            if len(time_unit_matches) == 1
            else None
        ),
        "schedule": [
            {
                "operation": match.group("operation"),
                "machine": match.group("machine"),
                "start": int(match.group("start")),
                "end": int(match.group("end")),
                **({"segments": json.loads(match.group("segments"))} if match.group("segments") else {}),
            }
            for match in SCHEDULE_RE.finditer(output)
        ],
    }


def run_generated_program(code: str, label: str) -> dict:
    output = execute_python_code(code, label)
    parsed = parse_program_output(output)
    solved = parsed["status"] in ("OPTIMAL", "FEASIBLE")
    if (not solved and parsed["status"] not in ("INFEASIBLE", "UNKNOWN", "MODEL_INVALID")
            or parsed["objective_type"] not in (OBJECTIVE_MAKESPAN, OBJECTIVE_TOTAL_TARDINESS)
            or parsed["time_unit"] not in TIME_UNITS
            or solved != (parsed["objective_value"] is not None)
            or solved != (parsed["makespan"] is not None)
            or solved != bool(parsed["schedule"])):
        raise GeneratedProgramError(f"{label}: incomplete or ambiguous solver output")
    return parsed


def validate_schedule(instance: dict, parsed: dict) -> list[str]:
    """Check returned schedule feasibility and its reported objective.

    This validates the returned intervals against instance data. It does not
    establish global optimality. Requiring OPTIMAL remains the caller's job.
    """
    errors: list[str] = []
    validate_fjsp_instance(instance)
    if not isinstance(parsed, dict) or not isinstance(parsed.get("schedule"), list):
        return ["schedule must be a list of operation records"]
    if parsed.get("status") not in ("OPTIMAL", "FEASIBLE"):
        errors.append("schedule must have a feasible status")
    if parsed.get("time_unit") != instance["time_unit"]:
        errors.append("reported time unit does not match instance")
    expected = {op["name"] for job in instance["jobs"] for op in job["operations"]}

    rows: dict[str, dict] = {}
    for row in parsed.get("schedule", []):
        if (not isinstance(row, dict) or not isinstance(row.get("operation"), str)
                or not isinstance(row.get("machine"), str)
                or type(row.get("start")) is not int or type(row.get("end")) is not int):
            errors.append("invalid operation record or non-integer interval")
            continue
        name = row["operation"]
        if name in rows:
            errors.append(f"duplicate schedule row for {name}")
        rows[name] = row
    if set(rows) != expected:
        errors.append(
            "schedule operation set mismatch: "
            f"missing={sorted(expected - set(rows))}, "
            f"extra={sorted(set(rows) - expected)}"
        )
        return errors

    intervals_by_machine: dict[str, list[tuple[int, int, str]]] = collections.defaultdict(list)
    intervals_by_fixture: dict[str, list[tuple[int, int, str]]] = collections.defaultdict(list)
    job_end: dict[str, int] = {}
    for job in instance["jobs"]:
        previous_end = int(job["release"])
        for operation in job["operations"]:
            row = rows[operation["name"]]
            start, end, machine = row["start"], row["end"], row["machine"]
            if start < 0 or end <= start:
                errors.append(f"invalid interval for {operation['name']}")
                continue
            if machine not in operation["eligible"]:
                errors.append(
                    f"ineligible machine {machine} for {operation['name']}"
                )
                continue
            expected_duration = (
                int(operation.get("setup", {}).get(machine, 0))
                + int(operation["eligible"][machine])
            )
            try:
                spans = work_segments(instance, row)
                if "segments" in row and pause_policy(instance) != "flexible":
                    explicit = work_segments({"pause_policy": "flexible"}, row)
                    if merge_intervals(explicit) != spans:
                        errors.append(f"incorrect declared segments for {operation['name']}")
            except ValueError as exc:
                errors.append(f"{operation['name']}: {exc}")
                continue
            if not spans or spans[0][0] != start or spans[-1][1] != end:
                errors.append(f"unavailable or idle boundary for {operation['name']}")
            if sum(b - a for a, b in spans) != expected_duration:
                errors.append(f"duration mismatch for {operation['name']}")
            if start < previous_end:
                errors.append(f"precedence/release violation at {operation['name']}")
            previous_end = end
            intervals_by_machine[machine].extend((a, b, operation["name"]) for a, b in spans)
            fixture = operation.get("fixture")
            if fixture is not None:
                intervals_by_fixture[fixture].append((start, end, operation["name"]))
        job_end[job["name"]] = previous_end
        if job.get("deadline") is not None and previous_end > job["deadline"]:
            errors.append(f"hard deadline exceeded for {job['name']}")

    unavailable_by_machine = {m: _closures(instance, m) for m in instance["machines"]}
    for machine, intervals in intervals_by_machine.items():
        ordered = sorted(intervals)
        for left, right in zip(ordered, ordered[1:]):
            if left[1] > right[0]:
                errors.append(f"machine overlap on {machine}: {left[2]}, {right[2]}")
        for start, end, operation in intervals:
            if any(
                start < block_end and block_start < end
                for block_start, block_end in unavailable_by_machine.get(machine, [])
            ):
                errors.append(f"unavailable-window overlap for {operation} on {machine}")

    capacities = instance.get("fixture_capacities", {})
    for fixture, intervals in intervals_by_fixture.items():
        capacity = int(capacities.get(fixture, 1))
        events = []
        for start, end, _ in intervals:
            events.extend(((start, 1), (end, -1)))
        active = 0
        for _, delta in sorted(events, key=lambda item: (item[0], item[1])):
            active += delta
            if active > capacity:
                errors.append(f"fixture capacity exceeded for {fixture}")
                break

    makespan = max(job_end.values(), default=0)
    if type(parsed.get("makespan")) is not int or parsed["makespan"] != makespan:
        errors.append("reported makespan does not match schedule")
    objective_type = instance.get("objective", OBJECTIVE_MAKESPAN)
    if parsed.get("objective_type") != objective_type:
        errors.append("reported objective type does not match instance")
    if objective_type == OBJECTIVE_MAKESPAN:
        objective_value = makespan
    elif objective_type == OBJECTIVE_TOTAL_TARDINESS:
        objective_value = sum(
            max(0, job_end[job["name"]] - int(job["due"]))
            for job in instance["jobs"]
            if job.get("due") is not None
        )
    else:
        errors.append(f"unsupported objective {objective_type}")
        return errors
    if type(parsed.get("objective_value")) is not int or parsed["objective_value"] != objective_value:
        errors.append("reported objective value does not match schedule")
    return errors
