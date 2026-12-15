# fjsp_correction_en_0156

> en | restrict_eligibility | candidate=OPTIMAL | objective=total_tardiness:10 | instance=fjsp_cpsat_0078

**Input - Natural Language Problem:**

A precision machining plant must schedule five jobs—J1, J2, J3, J4, and J5—across four machines, M1, M2, M3, and M4. Each job consists of an ordered sequence of operations that must be completed in order, and each operation must be assigned to exactly one of its eligible machines. No shared fixtures are required for any operation. The plant has no global shift-calendar breaks, no machine downtime windows, and no machine availability windows, so all workstations are continuously available.

The jobs, their release times, due dates, and operations are as follows.

J1 has release time 0 and due date 14. Its first operation, J1-O1, can run on M4 with setup time 2 and processing time 3, on M2 with setup time 2 and processing time 6, or on M3 with setup time 0 and processing time 6. Its second operation, J1-O2, must run on M1 with setup time 0 and processing time 3. Its third operation, J1-O3, must run on M1 with setup time 1 and processing time 2. Its fourth operation, J1-O4, can run on M3 with setup time 1 and processing time 3, or on M2 with setup time 2 and processing time 1.

J2 has release time 0 and due date 20. Its first operation, J2-O1, can run on M3 with setup time 2 and processing time 5, or on M4 with setup time 3 and processing time 8. Its second operation, J2-O2, can run on M4 with setup time 2 and processing time 7, on M2 with setup time 3 and processing time 2, or on M3 with setup time 3 and processing time 6. Its third operation, J2-O3, must run on M2 with setup time 0 and processing time 7.

J3 has release time 4 and due date 29. Its first operation, J3-O1, can run on M1 with setup time 1 and processing time 4, on M3 with setup time 3 and processing time 3, or on M2 with setup time 2 and processing time 8. Its second operation, J3-O2, can run on M4 with setup time 2 and processing time 1, on M3 with setup time 3 and processing time 9, or on M1 with setup time 1 and processing time 5. Its third operation, J3-O3, must run on M1 with setup time 3 and processing time 8. Its fourth operation, J3-O4, can run on M3 with setup time 0 and processing time 6, on M1 with setup time 2 and processing time 8, or on M4 with setup time 2 and processing time 1.

J4 has release time 0 and due date 20. Its first operation, J4-O1, can run on M3 with setup time 1 and processing time 5, or on M1 with setup time 2 and processing time 2. Its second operation, J4-O2, can run on M2 with setup time 3 and processing time 1, or on M1 with setup time 0 and processing time 1. Its third operation, J4-O3, can run on M3 with setup time 2 and processing time 9, or on M2 with setup time 0 and processing time 7. Its fourth operation, J4-O4, can run on M4 with setup time 3 and processing time 2, on M3 with setup time 0 and processing time 5, or on M2 with setup time 2 and processing time 8.

J5 has release time 2 and due date 13. Its first operation, J5-O1, must run on M4 with setup time 2 and processing time 4. Its second operation, J5-O2, can run on M2 with setup time 0 and processing time 1, on M4 with setup time 2 and processing time 8, or on M1 with setup time 0 and processing time 9.

Each operation's duration on its assigned machine is the sum of that machine's setup time and processing time for the operation. An operation cannot start before its job's release time, and each operation must start only after the preceding operation of the same job has completed. On each machine, no two assigned operations may overlap in time, meaning the machine can work on only one operation at a time. The completion time of a job is the completion time of its last operation. A job's tardiness is the amount by which its completion time exceeds its due date, or zero if it completes on or before the due date. The objective is to assign operations to eligible machines and schedule their start times so as to minimize the total tardiness summed over all five work items.

**Input - Candidate (Faulty) Mathematical Model and Program:**

## Mathematical Model:

### Sets and Parameters
- $J$: set of jobs, indexed by $j$.
- $K_j$: ordered set of operations of job $j$, indexed by $k$.
- $M$: set of machines, indexed by $m$.
- $M_{j,k}\subseteq M$: set of eligible machines for operation $(j,k)$.
- $p_{j,k,m}\in\mathbb{Z}_{>0}$: processing time of operation $(j,k)$ on eligible machine $m$.
- $q_{j,k,m}\in\mathbb{Z}_{\ge 0}$: setup time of operation $(j,k)$ on eligible machine $m$.
- $r_j\in\mathbb{Z}_{\ge 0}$: release time of job $j$.
- $d_j\in\mathbb{Z}_{\ge 0}$: due date of job $j$.

### Decision Variables
- $x_{j,k,m}\in\{0,1\}$: 1 if operation $(j,k)$ is assigned to machine $m$, 0 otherwise; defined for $m\in M_{j,k}$.
- $s_{j,k}\ge 0$: start time of operation $(j,k)$ (including its setup).
- $e_{j,k}\ge 0$: completion time of operation $(j,k)$.
- $T_j\ge 0$: tardiness of job $j$.

### Objective and Constraints

$$
\min \sum_{j\in J} T_j
$$

subject to:

1. **Assignment.** For every $j\in J$, $k\in K_j$:
$$
\sum_{m\in M_{j,k}} x_{j,k,m}=1.
$$

2. **Completion time.** For every $j\in J$, $k\in K_j$:
$$
e_{j,k}=s_{j,k}+\sum_{m\in M_{j,k}} (p_{j,k,m}+q_{j,k,m})x_{j,k,m}.
$$

3. **Operation precedence.** For every job $j$ and consecutive operations $k,k+1\in K_j$:
$$
s_{j,k+1}\ge e_{j,k}.
$$

4. **Release time.** For every job $j$:
$$
s_{j,1}\ge r_j.
$$

5. **Machine capacity and availability.** For each machine $m$, no two operations assigned to $m$ may overlap in time.

6. **Tardiness.** For every job $j$:
$$
T_j\ge e_{j,|K_j|}-d_j,\qquad T_j\ge 0.
$$

The model is solved as a constraint programming problem with OR-Tools CP-SAT. Optional intervals represent machine alternatives, and `AddNoOverlap` enforces machine capacity. Operation precedence, setup-inclusive durations, release times, and the objective are encoded as linear constraints.

## Program using CP-SAT solver:
```python
# Modeling pattern adapted from Google OR-Tools
# examples/python/flexible_job_shop_sat.py
# Copyright 2010-2025 Google LLC, licensed under the Apache License 2.0.
import collections

from ortools.sat.python import cp_model


def solve_fjsp():
    # Instance data
    machines = ["M1", "M2", "M3", "M4"]
    jobs = [
        {
            "name": "J1",
            "release": 0,
            "due": 14,
            "tasks": [
                {"name": "J1-O1", "alternatives": [(2, 3, 3), (2, 6, 1), (0, 6, 2)], "fixture": None},
                {"name": "J1-O2", "alternatives": [(0, 3, 0)], "fixture": None},
                {"name": "J1-O3", "alternatives": [(1, 2, 0)], "fixture": None},
                {"name": "J1-O4", "alternatives": [(1, 3, 2), (2, 1, 1)], "fixture": None},
            ],
        },
        {
            "name": "J2",
            "release": 0,
            "due": 20,
            "tasks": [
                {"name": "J2-O1", "alternatives": [(3, 8, 3)], "fixture": None},
                {"name": "J2-O2", "alternatives": [(2, 7, 3), (3, 2, 1), (3, 6, 2)], "fixture": None},
                {"name": "J2-O3", "alternatives": [(0, 7, 1)], "fixture": None},
            ],
        },
        {
            "name": "J3",
            "release": 4,
            "due": 29,
            "tasks": [
                {"name": "J3-O1", "alternatives": [(1, 4, 0), (3, 3, 2), (2, 8, 1)], "fixture": None},
                {"name": "J3-O2", "alternatives": [(2, 1, 3), (3, 9, 2), (1, 5, 0)], "fixture": None},
                {"name": "J3-O3", "alternatives": [(3, 8, 0)], "fixture": None},
                {"name": "J3-O4", "alternatives": [(0, 6, 2), (2, 8, 0), (2, 1, 3)], "fixture": None},
            ],
        },
        {
            "name": "J4",
            "release": 0,
            "due": 20,
            "tasks": [
                {"name": "J4-O1", "alternatives": [(1, 5, 2), (2, 2, 0)], "fixture": None},
                {"name": "J4-O2", "alternatives": [(3, 1, 1), (0, 1, 0)], "fixture": None},
                {"name": "J4-O3", "alternatives": [(2, 9, 2), (0, 7, 1)], "fixture": None},
                {"name": "J4-O4", "alternatives": [(3, 2, 3), (0, 5, 2), (2, 8, 1)], "fixture": None},
            ],
        },
        {
            "name": "J5",
            "release": 2,
            "due": 13,
            "tasks": [
                {"name": "J5-O1", "alternatives": [(2, 4, 3)], "fixture": None},
                {"name": "J5-O2", "alternatives": [(0, 1, 1), (2, 8, 3), (0, 9, 0)], "fixture": None},
            ],
        },
    ]
    fixtures = []
    fixture_capacities = {}
    downtimes = {}
    shift_calendar = []
    objective = "total_tardiness"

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
    solver.parameters.max_time_in_seconds = 1800.0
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

```

**Target - Corrected Mathematical Model and Program:**

## Mathematical Model:

### Sets and Parameters
- $J$: set of jobs, indexed by $j$.
- $K_j$: ordered set of operations of job $j$, indexed by $k$.
- $M$: set of machines, indexed by $m$.
- $M_{j,k}\subseteq M$: set of eligible machines for operation $(j,k)$.
- $p_{j,k,m}\in\mathbb{Z}_{>0}$: processing time of operation $(j,k)$ on eligible machine $m$.
- $q_{j,k,m}\in\mathbb{Z}_{\ge 0}$: setup time of operation $(j,k)$ on eligible machine $m$.
- $r_j\in\mathbb{Z}_{\ge 0}$: release time of job $j$.
- $d_j\in\mathbb{Z}_{\ge 0}$: due date of job $j$.

### Decision Variables
- $x_{j,k,m}\in\{0,1\}$: 1 if operation $(j,k)$ is assigned to machine $m$, 0 otherwise; defined for $m\in M_{j,k}$.
- $s_{j,k}\ge 0$: start time of operation $(j,k)$ (including its setup).
- $e_{j,k}\ge 0$: completion time of operation $(j,k)$.
- $T_j\ge 0$: tardiness of job $j$.

### Objective and Constraints

$$
\min \sum_{j\in J} T_j
$$

subject to:

1. **Assignment.** For every $j\in J$, $k\in K_j$:
$$
\sum_{m\in M_{j,k}} x_{j,k,m}=1.
$$

2. **Completion time.** For every $j\in J$, $k\in K_j$:
$$
e_{j,k}=s_{j,k}+\sum_{m\in M_{j,k}} (p_{j,k,m}+q_{j,k,m})x_{j,k,m}.
$$

3. **Operation precedence.** For every job $j$ and consecutive operations $k,k+1\in K_j$:
$$
s_{j,k+1}\ge e_{j,k}.
$$

4. **Release time.** For every job $j$:
$$
s_{j,1}\ge r_j.
$$

5. **Machine capacity and availability.** For each machine $m$, no two operations assigned to $m$ may overlap in time.

6. **Tardiness.** For every job $j$:
$$
T_j\ge e_{j,|K_j|}-d_j,\qquad T_j\ge 0.
$$

The model is solved as a constraint programming problem with OR-Tools CP-SAT. Optional intervals represent machine alternatives, and `AddNoOverlap` enforces machine capacity. Operation precedence, setup-inclusive durations, release times, and the objective are encoded as linear constraints.

## Program using CP-SAT solver:
```python
# Modeling pattern adapted from Google OR-Tools
# examples/python/flexible_job_shop_sat.py
# Copyright 2010-2025 Google LLC, licensed under the Apache License 2.0.
import collections

from ortools.sat.python import cp_model


def solve_fjsp():
    # Instance data
    machines = ["M1", "M2", "M3", "M4"]
    jobs = [
        {
            "name": "J1",
            "release": 0,
            "due": 14,
            "tasks": [
                {"name": "J1-O1", "alternatives": [(2, 3, 3), (2, 6, 1), (0, 6, 2)], "fixture": None},
                {"name": "J1-O2", "alternatives": [(0, 3, 0)], "fixture": None},
                {"name": "J1-O3", "alternatives": [(1, 2, 0)], "fixture": None},
                {"name": "J1-O4", "alternatives": [(1, 3, 2), (2, 1, 1)], "fixture": None},
            ],
        },
        {
            "name": "J2",
            "release": 0,
            "due": 20,
            "tasks": [
                {"name": "J2-O1", "alternatives": [(2, 5, 2), (3, 8, 3)], "fixture": None},
                {"name": "J2-O2", "alternatives": [(2, 7, 3), (3, 2, 1), (3, 6, 2)], "fixture": None},
                {"name": "J2-O3", "alternatives": [(0, 7, 1)], "fixture": None},
            ],
        },
        {
            "name": "J3",
            "release": 4,
            "due": 29,
            "tasks": [
                {"name": "J3-O1", "alternatives": [(1, 4, 0), (3, 3, 2), (2, 8, 1)], "fixture": None},
                {"name": "J3-O2", "alternatives": [(2, 1, 3), (3, 9, 2), (1, 5, 0)], "fixture": None},
                {"name": "J3-O3", "alternatives": [(3, 8, 0)], "fixture": None},
                {"name": "J3-O4", "alternatives": [(0, 6, 2), (2, 8, 0), (2, 1, 3)], "fixture": None},
            ],
        },
        {
            "name": "J4",
            "release": 0,
            "due": 20,
            "tasks": [
                {"name": "J4-O1", "alternatives": [(1, 5, 2), (2, 2, 0)], "fixture": None},
                {"name": "J4-O2", "alternatives": [(3, 1, 1), (0, 1, 0)], "fixture": None},
                {"name": "J4-O3", "alternatives": [(2, 9, 2), (0, 7, 1)], "fixture": None},
                {"name": "J4-O4", "alternatives": [(3, 2, 3), (0, 5, 2), (2, 8, 1)], "fixture": None},
            ],
        },
        {
            "name": "J5",
            "release": 2,
            "due": 13,
            "tasks": [
                {"name": "J5-O1", "alternatives": [(2, 4, 3)], "fixture": None},
                {"name": "J5-O2", "alternatives": [(0, 1, 1), (2, 8, 3), (0, 9, 0)], "fixture": None},
            ],
        },
    ]
    fixtures = []
    fixture_capacities = {}
    downtimes = {}
    shift_calendar = []
    objective = "total_tardiness"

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
    solver.parameters.max_time_in_seconds = 1800.0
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

```

**Repair Advice and Method:**

### Diagnosis

For operation J2-O1, the candidate omits eligible machine M3. In the original problem that machine has setup 2 and processing time 5; the remaining options are M4.

### Repair Method

Restore M3 in the operation's `eligible` and `setup` dictionaries and restore the alternative `(2, 5, machine_id)` in the generated program. After restoring the data, rebuild the CP-SAT model, solve it, and verify `Status: OPTIMAL` and the expected objective.

---

## 检查信息（非训练内容）

- **instance_id**: `fjsp_cpsat_0078`
- **fault_type**: `restrict_eligibility`
- **fault_summary**: `Removed an eligible machine from an operation`
- **candidate_program_status**: `OPTIMAL`
- **candidate_objective_value**: `16`
- **correct_objective_value**: `10`
- **source_record_id**: `fjsp_cpsat_en_0078`

**fault_details：**

```json
{
  "fault_type": "restrict_eligibility",
  "job": "J2",
  "operation": "J2-O1",
  "removed_machine": "M3",
  "removed_setup": 2,
  "removed_processing": 5,
  "remaining_machines": [
    "M4"
  ]
}
```
