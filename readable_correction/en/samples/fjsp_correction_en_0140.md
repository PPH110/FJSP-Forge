# fjsp_correction_en_0140

> en | change_due_date | candidate=OPTIMAL | objective=total_tardiness:27 | instance=fjsp_cpsat_0070

**Input - Natural Language Problem:**

The production department must schedule five jobs, J1 through J5, across four machines, M1, M2, M3, and M4, while respecting operation sequences, machine eligibility, setup and processing times, release times, due dates, and a common fixture constraint. Each job consists of four ordered operations that must be completed in sequence, and each operation must be assigned to exactly one of its eligible machines. The duration of an operation on a chosen machine is the sum of that machine's setup time and processing time for the task. The objective is to minimize total tardiness, where the tardiness of a job is the amount by which the completion time of its last operation exceeds its due date, counted only when positive, and total tardiness is the sum of these values across all five jobs.

The available machines are M1, M2, M3, and M4. There is one shared fixture, F1, with a capacity of one copy, meaning that at any point in time at most one operation requiring F1 may be in process. No machine availability windows or global machine-unavailable intervals are specified, and there are no shift-calendar breaks.

Job J1 has release time 4 and due date 18. Its first operation, J1-O1, requires fixture F1 and can be performed on M3 with setup 0 and processing 6, on M1 with setup 0 and processing 1, or on M2 with setup 3 and processing 1. Its second operation, J1-O2, requires no fixture and can be performed on M1 with setup 0 and processing 9, on M3 with setup 3 and processing 2, or on M4 with setup 2 and processing 8. Its third operation, J1-O3, requires no fixture and can be performed on M1 with setup 0 and processing 4, or on M2 with setup 1 and processing 9. Its fourth operation, J1-O4, requires no fixture and can be performed on M3 with setup 0 and processing 2, or on M1 with setup 2 and processing 3.

Job J2 has release time 0 and due date 31. Its first operation, J2-O1, requires no fixture and can only be performed on M2 with setup 2 and processing 6. Its second operation, J2-O2, requires fixture F1 and can only be performed on M3 with setup 3 and processing 7. Its third operation, J2-O3, requires no fixture and can only be performed on M1 with setup 3 and processing 7. Its fourth operation, J2-O4, requires no fixture and can be performed on M3 with setup 1 and processing 8, on M1 with setup 0 and processing 5, or on M4 with setup 0 and processing 3.

Job J3 has release time 4 and due date 27. Its first operation, J3-O1, requires no fixture and can only be performed on M2 with setup 0 and processing 9. Its second operation, J3-O2, requires no fixture and can only be performed on M1 with setup 1 and processing 3. Its third operation, J3-O3, requires no fixture and can be performed on M3 with setup 3 and processing 9, on M2 with setup 3 and processing 5, or on M1 with setup 0 and processing 3. Its fourth operation, J3-O4, requires no fixture and can only be performed on M3 with setup 3 and processing 4.

Job J4 has release time 3 and due date 19. Its first operation, J4-O1, requires fixture F1 and can be performed on M4 with setup 3 and processing 4, on M1 with setup 2 and processing 6, or on M2 with setup 1 and processing 1. Its second operation, J4-O2, requires no fixture and can only be performed on M3 with setup 2 and processing 1. Its third operation, J4-O3, requires no fixture and can be performed on M3 with setup 3 and processing 1, or on M4 with setup 0 and processing 2. Its fourth operation, J4-O4, requires fixture F1 and can only be performed on M4 with setup 0 and processing 6.

Job J5 has release time 1 and due date 19. Its first operation, J5-O1, requires no fixture and can be performed on M4 with setup 1 and processing 9, on M1 with setup 1 and processing 2, or on M2 with setup 2 and processing 5. Its second operation, J5-O2, requires no fixture and can be performed on M3 with setup 0 and processing 2, on M2 with setup 0 and processing 5, or on M1 with setup 0 and processing 8. Its third operation, J5-O3, requires no fixture and can be performed on M3 with setup 2 and processing 8, or on M1 with setup 3 and processing 9.

For every job, the first operation cannot start before the job's release time. Each subsequent operation cannot start until the preceding operation of the same job has completed. No two operations assigned to the same machine may overlap in time. For fixture F1 with capacity one, no two tasks requiring F1 may overlap in time. The start time of each operation includes its setup, and the completion time equals the start time plus the setup and processing time of the chosen machine. The completion time of a job is the completion time of its last operation, and the tardiness of a job is the positive difference between that completion time and the job's due date, or zero if the job completes on or before its due date. The goal is to assign each operation to an eligible machine and determine start times so that all constraints are satisfied and the sum of the five job tardiness values is minimized.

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
- $F$: set of shared fixtures, indexed by $f$.
- $f_{j,k}\in F\cup\{\varnothing\}$: shared fixture required by operation $(j,k)$, or $\varnothing$ if none.
- $Q_f\in\mathbb{Z}_{>0}$: number of copies of fixture $f$.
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

6. **Shared fixture capacity.** For each fixture $f\in F$, at any point in time at most $Q_f$ operations with $f_{j,k}=f$ may be in process at the same time. When $Q_f=1$, this reduces to a no-overlap constraint.

7. **Tardiness.** For every job $j$:
$$
T_j\ge e_{j,|K_j|}-d_j,\qquad T_j\ge 0.
$$

The model is solved as a constraint programming problem with OR-Tools CP-SAT. Optional intervals represent machine alternatives, and `AddNoOverlap` enforces machine capacity. `AddCumulative` enforces fixture capacities greater than one, while `AddNoOverlap` handles capacity one. Operation precedence, setup-inclusive durations, release times, and the objective are encoded as linear constraints.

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
            "release": 4,
            "due": 18,
            "tasks": [
                {"name": "J1-O1", "alternatives": [(0, 6, 2), (0, 1, 0), (3, 1, 1)], "fixture": "F1"},
                {"name": "J1-O2", "alternatives": [(0, 9, 0), (3, 2, 2), (2, 8, 3)], "fixture": None},
                {"name": "J1-O3", "alternatives": [(0, 4, 0), (1, 9, 1)], "fixture": None},
                {"name": "J1-O4", "alternatives": [(0, 2, 2), (2, 3, 0)], "fixture": None},
            ],
        },
        {
            "name": "J2",
            "release": 0,
            "due": 31,
            "tasks": [
                {"name": "J2-O1", "alternatives": [(2, 6, 1)], "fixture": None},
                {"name": "J2-O2", "alternatives": [(3, 7, 2)], "fixture": "F1"},
                {"name": "J2-O3", "alternatives": [(3, 7, 0)], "fixture": None},
                {"name": "J2-O4", "alternatives": [(1, 8, 2), (0, 5, 0), (0, 3, 3)], "fixture": None},
            ],
        },
        {
            "name": "J3",
            "release": 4,
            "due": 28,
            "tasks": [
                {"name": "J3-O1", "alternatives": [(0, 9, 1)], "fixture": None},
                {"name": "J3-O2", "alternatives": [(1, 3, 0)], "fixture": None},
                {"name": "J3-O3", "alternatives": [(3, 9, 2), (3, 5, 1), (0, 3, 0)], "fixture": None},
                {"name": "J3-O4", "alternatives": [(3, 4, 2)], "fixture": None},
            ],
        },
        {
            "name": "J4",
            "release": 3,
            "due": 19,
            "tasks": [
                {"name": "J4-O1", "alternatives": [(3, 4, 3), (2, 6, 0), (1, 1, 1)], "fixture": "F1"},
                {"name": "J4-O2", "alternatives": [(2, 1, 2)], "fixture": None},
                {"name": "J4-O3", "alternatives": [(3, 1, 2), (0, 2, 3)], "fixture": None},
                {"name": "J4-O4", "alternatives": [(0, 6, 3)], "fixture": "F1"},
            ],
        },
        {
            "name": "J5",
            "release": 1,
            "due": 19,
            "tasks": [
                {"name": "J5-O1", "alternatives": [(1, 9, 3), (1, 2, 0), (2, 5, 1)], "fixture": None},
                {"name": "J5-O2", "alternatives": [(0, 2, 2), (0, 5, 1), (0, 8, 0)], "fixture": None},
                {"name": "J5-O3", "alternatives": [(2, 8, 2), (3, 9, 0)], "fixture": None},
            ],
        },
    ]
    fixtures = ["F1"]
    fixture_capacities = {"F1": 1}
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
- $F$: set of shared fixtures, indexed by $f$.
- $f_{j,k}\in F\cup\{\varnothing\}$: shared fixture required by operation $(j,k)$, or $\varnothing$ if none.
- $Q_f\in\mathbb{Z}_{>0}$: number of copies of fixture $f$.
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

6. **Shared fixture capacity.** For each fixture $f\in F$, at any point in time at most $Q_f$ operations with $f_{j,k}=f$ may be in process at the same time. When $Q_f=1$, this reduces to a no-overlap constraint.

7. **Tardiness.** For every job $j$:
$$
T_j\ge e_{j,|K_j|}-d_j,\qquad T_j\ge 0.
$$

The model is solved as a constraint programming problem with OR-Tools CP-SAT. Optional intervals represent machine alternatives, and `AddNoOverlap` enforces machine capacity. `AddCumulative` enforces fixture capacities greater than one, while `AddNoOverlap` handles capacity one. Operation precedence, setup-inclusive durations, release times, and the objective are encoded as linear constraints.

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
            "release": 4,
            "due": 18,
            "tasks": [
                {"name": "J1-O1", "alternatives": [(0, 6, 2), (0, 1, 0), (3, 1, 1)], "fixture": "F1"},
                {"name": "J1-O2", "alternatives": [(0, 9, 0), (3, 2, 2), (2, 8, 3)], "fixture": None},
                {"name": "J1-O3", "alternatives": [(0, 4, 0), (1, 9, 1)], "fixture": None},
                {"name": "J1-O4", "alternatives": [(0, 2, 2), (2, 3, 0)], "fixture": None},
            ],
        },
        {
            "name": "J2",
            "release": 0,
            "due": 31,
            "tasks": [
                {"name": "J2-O1", "alternatives": [(2, 6, 1)], "fixture": None},
                {"name": "J2-O2", "alternatives": [(3, 7, 2)], "fixture": "F1"},
                {"name": "J2-O3", "alternatives": [(3, 7, 0)], "fixture": None},
                {"name": "J2-O4", "alternatives": [(1, 8, 2), (0, 5, 0), (0, 3, 3)], "fixture": None},
            ],
        },
        {
            "name": "J3",
            "release": 4,
            "due": 27,
            "tasks": [
                {"name": "J3-O1", "alternatives": [(0, 9, 1)], "fixture": None},
                {"name": "J3-O2", "alternatives": [(1, 3, 0)], "fixture": None},
                {"name": "J3-O3", "alternatives": [(3, 9, 2), (3, 5, 1), (0, 3, 0)], "fixture": None},
                {"name": "J3-O4", "alternatives": [(3, 4, 2)], "fixture": None},
            ],
        },
        {
            "name": "J4",
            "release": 3,
            "due": 19,
            "tasks": [
                {"name": "J4-O1", "alternatives": [(3, 4, 3), (2, 6, 0), (1, 1, 1)], "fixture": "F1"},
                {"name": "J4-O2", "alternatives": [(2, 1, 2)], "fixture": None},
                {"name": "J4-O3", "alternatives": [(3, 1, 2), (0, 2, 3)], "fixture": None},
                {"name": "J4-O4", "alternatives": [(0, 6, 3)], "fixture": "F1"},
            ],
        },
        {
            "name": "J5",
            "release": 1,
            "due": 19,
            "tasks": [
                {"name": "J5-O1", "alternatives": [(1, 9, 3), (1, 2, 0), (2, 5, 1)], "fixture": None},
                {"name": "J5-O2", "alternatives": [(0, 2, 2), (0, 5, 1), (0, 8, 0)], "fixture": None},
                {"name": "J5-O3", "alternatives": [(2, 8, 2), (3, 9, 0)], "fixture": None},
            ],
        },
    ]
    fixtures = ["F1"]
    fixture_capacities = {"F1": 1}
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

Job J3 has due date 27, but the candidate uses 28.

### Repair Method

Restore the due date of J3 to 27 and re-solve the total-tardiness objective. After restoring the data, rebuild the CP-SAT model, solve it, and verify `Status: OPTIMAL` and the expected objective.

---

## 检查信息（非训练内容）

- **instance_id**: `fjsp_cpsat_0070`
- **fault_type**: `change_due_date`
- **fault_summary**: `Changed one due date`
- **candidate_program_status**: `OPTIMAL`
- **candidate_objective_value**: `26`
- **correct_objective_value**: `27`
- **source_record_id**: `fjsp_cpsat_en_0070`

**fault_details：**

```json
{
  "fault_type": "change_due_date",
  "job": "J3",
  "original_due": 27,
  "mutated_due": 28
}
```
