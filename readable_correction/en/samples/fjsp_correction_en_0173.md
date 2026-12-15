# fjsp_correction_en_0173

> en | drop_fixture_from_operation | candidate=OPTIMAL | objective=total_tardiness:29 | instance=fjsp_cpsat_0087

**Input - Natural Language Problem:**

This is a scheduling problem for a machining workshop with four machines, M1, M2, M3, and M4, and a single shared fixture type, F1, of which only one copy is available (capacity 1). The workshop must process five workpieces, J1 through J5. Each job consists of an ordered sequence of operations that must be carried out one after another, and each operation must be assigned to exactly one of its eligible machines. An operation's duration on a given machine is the sum of its setup time and its processing time on that machine. Each job has a release time before which its first operation cannot start, and a due date. The goal is to minimize total tardiness, where a job's tardiness is the amount by which the completion time of its last operation exceeds its due date (or zero if it finishes on time), and total tardiness is the sum of these values over all five jobs.

The workpiece data are as follows.

- J1 has release time 2 and due date 17. Its first operation, J1-O1, can run on M4 with setup time 3 and processing time 2, or on M3 with setup time 3 and processing time 9; it requires no fixture. Its second operation, J1-O2, can run on M4 with setup time 1 and processing time 8, or on M1 with setup time 1 and processing time 6; it requires no fixture.
- J2 has release time 4 and due date 33. Its first operation, J2-O1, can run on M3 with setup time 1 and processing time 5, on M2 with setup time 1 and processing time 5, or on M1 with setup time 0 and processing time 8; it requires no fixture. Its second operation, J2-O2, can run only on M3 with setup time 3 and processing time 9, and it requires fixture F1. Its third operation, J2-O3, can run on M4 with setup time 3 and processing time 2, on M3 with setup time 2 and processing time 7, or on M2 with setup time 1 and processing time 7; it requires no fixture. Its fourth operation, J2-O4, can run on M3 with setup time 0 and processing time 5, or on M2 with setup time 1 and processing time 7; it requires no fixture.
- J3 has release time 0 and due date 22. Its first operation, J3-O1, can run on M2 with setup time 3 and processing time 9, or on M4 with setup time 1 and processing time 2; it requires no fixture. Its second operation, J3-O2, can run on M4 with setup time 2 and processing time 2, on M3 with setup time 1 and processing time 7, or on M2 with setup time 3 and processing time 3, and it requires fixture F1. Its third operation, J3-O3, can run only on M1 with setup time 1 and processing time 1, and it requires fixture F1. Its fourth operation, J3-O4, can run only on M2 with setup time 3 and processing time 9; it requires no fixture.
- J4 has release time 1 and due date 15. Its first operation, J4-O1, can run on M2 with setup time 3 and processing time 5, on M4 with setup time 1 and processing time 2, or on M1 with setup time 3 and processing time 2; it requires no fixture. Its second operation, J4-O2, can run on M3 with setup time 1 and processing time 3, or on M2 with setup time 1 and processing time 9; it requires no fixture. Its third operation, J4-O3, can run on M4 with setup time 2 and processing time 4, or on M1 with setup time 0 and processing time 9; it requires no fixture.
- J5 has release time 1 and due date 17. Its first operation, J5-O1, can run only on M3 with setup time 2 and processing time 9, and it requires fixture F1. Its second operation, J5-O2, can run on M3 with setup time 1 and processing time 4, or on M1 with setup time 0 and processing time 9; it requires no fixture.

The timing rules are as follows. Each operation's start time includes its setup, and its completion time equals its start time plus the setup and processing time of the machine to which it is assigned. For each job, the next operation cannot start until the previous operation has completed. The first operation of each job cannot start before that job's release time. On each machine, no two operations assigned to that machine may overlap in time, and no operation may overlap any period during which the machine is unavailable. The only machine availability restriction is that M2 is unavailable during the interval from time 8 to time 9; there are no other machine downtime windows and no global shift-calendar breaks. For the shared fixture F1, since only one copy exists, at most one operation requiring F1 may be in process at any point in time, so operations requiring F1 cannot overlap one another. Finally, each job's tardiness is measured against its due date as described above, and the goal is to find a feasible assignment and schedule of all tasks to the eligible machines that minimizes the total tardiness across all five jobs.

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
- $D_m$: set of machine-unavailable intervals $[a,b)$ for machine $m$.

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

5. **Machine capacity and availability.** For each machine $m$, no two operations assigned to $m$ may overlap in time. No operation assigned to $m$ may overlap any interval in $D_m$.

6. **Shared fixture capacity.** For each fixture $f\in F$, at any point in time at most $Q_f$ operations with $f_{j,k}=f$ may be in process at the same time. When $Q_f=1$, this reduces to a no-overlap constraint.

7. **Tardiness.** For every job $j$:
$$
T_j\ge e_{j,|K_j|}-d_j,\qquad T_j\ge 0.
$$

The model is solved as a constraint programming problem with OR-Tools CP-SAT. Optional intervals represent machine alternatives, and `AddNoOverlap` enforces machine capacity. Fixed intervals represent machine-availability windows. `AddCumulative` enforces fixture capacities greater than one, while `AddNoOverlap` handles capacity one. Operation precedence, setup-inclusive durations, release times, and the objective are encoded as linear constraints.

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
            "release": 2,
            "due": 17,
            "tasks": [
                {"name": "J1-O1", "alternatives": [(3, 2, 3), (3, 9, 2)], "fixture": None},
                {"name": "J1-O2", "alternatives": [(1, 8, 3), (1, 6, 0)], "fixture": None},
            ],
        },
        {
            "name": "J2",
            "release": 4,
            "due": 33,
            "tasks": [
                {"name": "J2-O1", "alternatives": [(1, 5, 2), (1, 5, 1), (0, 8, 0)], "fixture": None},
                {"name": "J2-O2", "alternatives": [(3, 9, 2)], "fixture": None},
                {"name": "J2-O3", "alternatives": [(3, 2, 3), (2, 7, 2), (1, 7, 1)], "fixture": None},
                {"name": "J2-O4", "alternatives": [(0, 5, 2), (1, 7, 1)], "fixture": None},
            ],
        },
        {
            "name": "J3",
            "release": 0,
            "due": 22,
            "tasks": [
                {"name": "J3-O1", "alternatives": [(3, 9, 1), (1, 2, 3)], "fixture": None},
                {"name": "J3-O2", "alternatives": [(2, 2, 3), (1, 7, 2), (3, 3, 1)], "fixture": "F1"},
                {"name": "J3-O3", "alternatives": [(1, 1, 0)], "fixture": "F1"},
                {"name": "J3-O4", "alternatives": [(3, 9, 1)], "fixture": None},
            ],
        },
        {
            "name": "J4",
            "release": 1,
            "due": 15,
            "tasks": [
                {"name": "J4-O1", "alternatives": [(3, 5, 1), (1, 2, 3), (3, 2, 0)], "fixture": None},
                {"name": "J4-O2", "alternatives": [(1, 3, 2), (1, 9, 1)], "fixture": None},
                {"name": "J4-O3", "alternatives": [(2, 4, 3), (0, 9, 0)], "fixture": None},
            ],
        },
        {
            "name": "J5",
            "release": 1,
            "due": 17,
            "tasks": [
                {"name": "J5-O1", "alternatives": [(2, 9, 2)], "fixture": "F1"},
                {"name": "J5-O2", "alternatives": [(1, 4, 2), (0, 9, 0)], "fixture": None},
            ],
        },
    ]
    fixtures = ["F1"]
    fixture_capacities = {"F1": 1}
    downtimes = {1: [(8, 9)]}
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
- $D_m$: set of machine-unavailable intervals $[a,b)$ for machine $m$.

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

5. **Machine capacity and availability.** For each machine $m$, no two operations assigned to $m$ may overlap in time. No operation assigned to $m$ may overlap any interval in $D_m$.

6. **Shared fixture capacity.** For each fixture $f\in F$, at any point in time at most $Q_f$ operations with $f_{j,k}=f$ may be in process at the same time. When $Q_f=1$, this reduces to a no-overlap constraint.

7. **Tardiness.** For every job $j$:
$$
T_j\ge e_{j,|K_j|}-d_j,\qquad T_j\ge 0.
$$

The model is solved as a constraint programming problem with OR-Tools CP-SAT. Optional intervals represent machine alternatives, and `AddNoOverlap` enforces machine capacity. Fixed intervals represent machine-availability windows. `AddCumulative` enforces fixture capacities greater than one, while `AddNoOverlap` handles capacity one. Operation precedence, setup-inclusive durations, release times, and the objective are encoded as linear constraints.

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
            "release": 2,
            "due": 17,
            "tasks": [
                {"name": "J1-O1", "alternatives": [(3, 2, 3), (3, 9, 2)], "fixture": None},
                {"name": "J1-O2", "alternatives": [(1, 8, 3), (1, 6, 0)], "fixture": None},
            ],
        },
        {
            "name": "J2",
            "release": 4,
            "due": 33,
            "tasks": [
                {"name": "J2-O1", "alternatives": [(1, 5, 2), (1, 5, 1), (0, 8, 0)], "fixture": None},
                {"name": "J2-O2", "alternatives": [(3, 9, 2)], "fixture": "F1"},
                {"name": "J2-O3", "alternatives": [(3, 2, 3), (2, 7, 2), (1, 7, 1)], "fixture": None},
                {"name": "J2-O4", "alternatives": [(0, 5, 2), (1, 7, 1)], "fixture": None},
            ],
        },
        {
            "name": "J3",
            "release": 0,
            "due": 22,
            "tasks": [
                {"name": "J3-O1", "alternatives": [(3, 9, 1), (1, 2, 3)], "fixture": None},
                {"name": "J3-O2", "alternatives": [(2, 2, 3), (1, 7, 2), (3, 3, 1)], "fixture": "F1"},
                {"name": "J3-O3", "alternatives": [(1, 1, 0)], "fixture": "F1"},
                {"name": "J3-O4", "alternatives": [(3, 9, 1)], "fixture": None},
            ],
        },
        {
            "name": "J4",
            "release": 1,
            "due": 15,
            "tasks": [
                {"name": "J4-O1", "alternatives": [(3, 5, 1), (1, 2, 3), (3, 2, 0)], "fixture": None},
                {"name": "J4-O2", "alternatives": [(1, 3, 2), (1, 9, 1)], "fixture": None},
                {"name": "J4-O3", "alternatives": [(2, 4, 3), (0, 9, 0)], "fixture": None},
            ],
        },
        {
            "name": "J5",
            "release": 1,
            "due": 17,
            "tasks": [
                {"name": "J5-O1", "alternatives": [(2, 9, 2)], "fixture": "F1"},
                {"name": "J5-O2", "alternatives": [(1, 4, 2), (0, 9, 0)], "fixture": None},
            ],
        },
    ]
    fixtures = ["F1"]
    fixture_capacities = {"F1": 1}
    downtimes = {1: [(8, 9)]}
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

Operation J2-O2 requires shared fixture F1 (capacity 1), but the candidate omits that requirement.

### Repair Method

Restore `fixture="F1"` for J2-O2 and keep the fixture capacity constraint for that fixture. After restoring the data, rebuild the CP-SAT model, solve it, and verify `Status: OPTIMAL` and the expected objective.

---

## 检查信息（非训练内容）

- **instance_id**: `fjsp_cpsat_0087`
- **fault_type**: `drop_fixture_from_operation`
- **fault_summary**: `Omitted the fixture requirement of one operation`
- **candidate_program_status**: `OPTIMAL`
- **candidate_objective_value**: `29`
- **correct_objective_value**: `29`
- **source_record_id**: `fjsp_cpsat_en_0087`

**fault_details：**

```json
{
  "fault_type": "drop_fixture_from_operation",
  "job": "J2",
  "operation": "J2-O2",
  "fixture": "F1",
  "capacity": 1,
  "remaining_fixture_operations": [
    "J3-O2",
    "J3-O3",
    "J5-O1"
  ]
}
```
