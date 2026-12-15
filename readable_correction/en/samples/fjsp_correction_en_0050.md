# fjsp_correction_en_0050

> en | change_setup_time | candidate=OPTIMAL | objective=total_tardiness:10 | instance=fjsp_cpsat_0025

**Input - Natural Language Problem:**

We are scheduling work in a machining workshop with three machines, M1, M2, and M3. There are no shared fixtures in this problem. Five jobs, J1 through J5, must be processed. Each job consists of an ordered sequence of operations that must be completed in the given order, and each operation must be assigned to exactly one eligible machine. For each operation on each eligible machine, a setup time and a operation duration are specified. The total time occupied by an operation on a workstation is the sum of its setup time and its processing time on that machine. Machines cannot process two operations at the same time, and no task may overlap the global shift-calendar breaks, which are the intervals [41, 43) and [84, 86). Each job has a release time before which its first operation cannot start, and a due date. The objective is to minimize total tardiness, where the tardiness of a job is the positive part of the completion time of its last operation minus its due date, and total tardiness is the sum of tardiness over all jobs.

The job and operation data are as follows.

Job J1 has release time 4 and due date 25. It has four operations:
- J1-O1 can be processed on M3 with setup 0 and processing 5, or on M1 with setup 0 and processing 3.
- J1-O2 can be processed on M1 with setup 3 and processing 9, or on M3 with setup 0 and processing 5.
- J1-O3 can be processed on M3 with setup 0 and processing 2, or on M1 with setup 0 and processing 8.
- J1-O4 can be processed on M1 with setup 2 and processing 5, on M3 with setup 2 and processing 9, or on M2 with setup 1 and processing 7.

Job J2 has release time 4 and due date 14. It has two operations:
- J2-O1 can be processed on M3 with setup 3 and processing 9, on M1 with setup 1 and processing 8, or on M2 with setup 2 and processing 9.
- J2-O2 can be processed on M3 with setup 0 and processing 1, or on M2 with setup 3 and processing 2.

Job J3 has release time 4 and due date 27. It has four tasks:
- J3-O1 can be processed only on M2 with setup 1 and processing 9.
- J3-O2 can be processed on M1 with setup 1 and processing 3, or on M2 with setup 2 and processing 3.
- J3-O3 can be processed on M2 with setup 2 and processing 5, on M3 with setup 0 and processing 2, or on M1 with setup 2 and processing 6.
- J3-O4 can be processed on M2 with setup 0 and processing 3, on M1 with setup 3 and processing 4, or on M3 with setup 1 and processing 5.

Job J4 has release time 3 and due date 13. It has two operations:
- J4-O1 can be processed on M3 with setup 1 and processing 9, on M1 with setup 3 and processing 9, or on M2 with setup 0 and processing 2.
- J4-O2 can be processed on M3 with setup 2 and processing 9, on M1 with setup 3 and processing 3, or on M2 with setup 1 and processing 4.

Job J5 has release time 3 and due date 18. It has three operations:
- J5-O1 can be processed on M1 with setup 1 and processing 1, or on M2 with setup 0 and processing 4.
- J5-O2 can be processed only on M3 with setup 1 and processing 4.
- J5-O3 can be processed only on M3 with setup 2 and processing 3.

For every job, the first operation cannot start before that job's release time. Consecutive operations of the same job must respect precedence: the next operation cannot start until the previous operation has completed. Each operation must be assigned to exactly one of its eligible machines, and its completion time equals its start time plus the setup-plus-processing duration on the chosen machine. On each machine, assigned operations must not overlap in time. In addition, no operation on any machine may overlap the global shift-calendar breaks [41, 43) or [84, 86). The tardiness of each job is measured from the completion time of its last operation relative to its due date, and the goal is to minimize the sum of these tardiness values across all five jobs.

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
- $C$: set of global shift-calendar intervals $[a,b)$ during which all machines are unavailable.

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

5. **Machine capacity and availability.** For each machine $m$, no two operations assigned to $m$ may overlap in time. No operation on any machine may overlap any interval in the global shift calendar $C$.

6. **Tardiness.** For every job $j$:
$$
T_j\ge e_{j,|K_j|}-d_j,\qquad T_j\ge 0.
$$

The model is solved as a constraint programming problem with OR-Tools CP-SAT. Optional intervals represent machine alternatives, and `AddNoOverlap` enforces machine capacity. Fixed intervals represent global shift-calendar breaks. Operation precedence, setup-inclusive durations, release times, and the objective are encoded as linear constraints.

## Program using CP-SAT solver:
```python
# Modeling pattern adapted from Google OR-Tools
# examples/python/flexible_job_shop_sat.py
# Copyright 2010-2025 Google LLC, licensed under the Apache License 2.0.
import collections

from ortools.sat.python import cp_model


def solve_fjsp():
    # Instance data
    machines = ["M1", "M2", "M3"]
    jobs = [
        {
            "name": "J1",
            "release": 4,
            "due": 25,
            "tasks": [
                {"name": "J1-O1", "alternatives": [(0, 5, 2), (0, 3, 0)], "fixture": None},
                {"name": "J1-O2", "alternatives": [(3, 9, 0), (0, 5, 2)], "fixture": None},
                {"name": "J1-O3", "alternatives": [(0, 2, 2), (0, 8, 0)], "fixture": None},
                {"name": "J1-O4", "alternatives": [(2, 5, 0), (2, 9, 2), (1, 7, 1)], "fixture": None},
            ],
        },
        {
            "name": "J2",
            "release": 4,
            "due": 14,
            "tasks": [
                {"name": "J2-O1", "alternatives": [(3, 9, 2), (1, 8, 0), (2, 9, 1)], "fixture": None},
                {"name": "J2-O2", "alternatives": [(0, 1, 2), (3, 2, 1)], "fixture": None},
            ],
        },
        {
            "name": "J3",
            "release": 4,
            "due": 27,
            "tasks": [
                {"name": "J3-O1", "alternatives": [(1, 9, 1)], "fixture": None},
                {"name": "J3-O2", "alternatives": [(1, 3, 0), (2, 3, 1)], "fixture": None},
                {"name": "J3-O3", "alternatives": [(2, 5, 1), (0, 2, 2), (2, 6, 0)], "fixture": None},
                {"name": "J3-O4", "alternatives": [(0, 3, 1), (3, 4, 0), (1, 5, 2)], "fixture": None},
            ],
        },
        {
            "name": "J4",
            "release": 3,
            "due": 13,
            "tasks": [
                {"name": "J4-O1", "alternatives": [(1, 9, 2), (3, 9, 0), (0, 2, 1)], "fixture": None},
                {"name": "J4-O2", "alternatives": [(2, 9, 2), (3, 3, 0), (1, 4, 1)], "fixture": None},
            ],
        },
        {
            "name": "J5",
            "release": 3,
            "due": 18,
            "tasks": [
                {"name": "J5-O1", "alternatives": [(1, 1, 0), (0, 4, 1)], "fixture": None},
                {"name": "J5-O2", "alternatives": [(1, 4, 2)], "fixture": None},
                {"name": "J5-O3", "alternatives": [(1, 3, 2)], "fixture": None},
            ],
        },
    ]
    fixtures = []
    fixture_capacities = {}
    downtimes = {}
    shift_calendar = [[41, 43], [84, 86]]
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
- $C$: set of global shift-calendar intervals $[a,b)$ during which all machines are unavailable.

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

5. **Machine capacity and availability.** For each machine $m$, no two operations assigned to $m$ may overlap in time. No operation on any machine may overlap any interval in the global shift calendar $C$.

6. **Tardiness.** For every job $j$:
$$
T_j\ge e_{j,|K_j|}-d_j,\qquad T_j\ge 0.
$$

The model is solved as a constraint programming problem with OR-Tools CP-SAT. Optional intervals represent machine alternatives, and `AddNoOverlap` enforces machine capacity. Fixed intervals represent global shift-calendar breaks. Operation precedence, setup-inclusive durations, release times, and the objective are encoded as linear constraints.

## Program using CP-SAT solver:
```python
# Modeling pattern adapted from Google OR-Tools
# examples/python/flexible_job_shop_sat.py
# Copyright 2010-2025 Google LLC, licensed under the Apache License 2.0.
import collections

from ortools.sat.python import cp_model


def solve_fjsp():
    # Instance data
    machines = ["M1", "M2", "M3"]
    jobs = [
        {
            "name": "J1",
            "release": 4,
            "due": 25,
            "tasks": [
                {"name": "J1-O1", "alternatives": [(0, 5, 2), (0, 3, 0)], "fixture": None},
                {"name": "J1-O2", "alternatives": [(3, 9, 0), (0, 5, 2)], "fixture": None},
                {"name": "J1-O3", "alternatives": [(0, 2, 2), (0, 8, 0)], "fixture": None},
                {"name": "J1-O4", "alternatives": [(2, 5, 0), (2, 9, 2), (1, 7, 1)], "fixture": None},
            ],
        },
        {
            "name": "J2",
            "release": 4,
            "due": 14,
            "tasks": [
                {"name": "J2-O1", "alternatives": [(3, 9, 2), (1, 8, 0), (2, 9, 1)], "fixture": None},
                {"name": "J2-O2", "alternatives": [(0, 1, 2), (3, 2, 1)], "fixture": None},
            ],
        },
        {
            "name": "J3",
            "release": 4,
            "due": 27,
            "tasks": [
                {"name": "J3-O1", "alternatives": [(1, 9, 1)], "fixture": None},
                {"name": "J3-O2", "alternatives": [(1, 3, 0), (2, 3, 1)], "fixture": None},
                {"name": "J3-O3", "alternatives": [(2, 5, 1), (0, 2, 2), (2, 6, 0)], "fixture": None},
                {"name": "J3-O4", "alternatives": [(0, 3, 1), (3, 4, 0), (1, 5, 2)], "fixture": None},
            ],
        },
        {
            "name": "J4",
            "release": 3,
            "due": 13,
            "tasks": [
                {"name": "J4-O1", "alternatives": [(1, 9, 2), (3, 9, 0), (0, 2, 1)], "fixture": None},
                {"name": "J4-O2", "alternatives": [(2, 9, 2), (3, 3, 0), (1, 4, 1)], "fixture": None},
            ],
        },
        {
            "name": "J5",
            "release": 3,
            "due": 18,
            "tasks": [
                {"name": "J5-O1", "alternatives": [(1, 1, 0), (0, 4, 1)], "fixture": None},
                {"name": "J5-O2", "alternatives": [(1, 4, 2)], "fixture": None},
                {"name": "J5-O3", "alternatives": [(2, 3, 2)], "fixture": None},
            ],
        },
    ]
    fixtures = []
    fixture_capacities = {}
    downtimes = {}
    shift_calendar = [[41, 43], [84, 86]]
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

For operation J5-O3 on M3, the original setup time is 2, but the candidate uses 1.

### Repair Method

Restore the setup time of J5-O3 on M3 to 2; the alternative duration must again equal setup plus processing. After restoring the data, rebuild the CP-SAT model, solve it, and verify `Status: OPTIMAL` and the expected objective.

---

## 检查信息（非训练内容）

- **instance_id**: `fjsp_cpsat_0025`
- **fault_type**: `change_setup_time`
- **fault_summary**: `Changed one setup time`
- **candidate_program_status**: `OPTIMAL`
- **candidate_objective_value**: `9`
- **correct_objective_value**: `10`
- **source_record_id**: `fjsp_cpsat_en_0025`

**fault_details：**

```json
{
  "fault_type": "change_setup_time",
  "job": "J5",
  "operation": "J5-O3",
  "machine": "M3",
  "original_setup": 2,
  "mutated_setup": 1
}
```
