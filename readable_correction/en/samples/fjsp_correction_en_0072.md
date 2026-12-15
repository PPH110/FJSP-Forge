# fjsp_correction_en_0072

> en | drop_fixture_from_operation | candidate=OPTIMAL | objective=makespan:41 | instance=fjsp_cpsat_0036

**Input - Natural Language Problem:**

This automotive parts plant scheduling problem involves coordinating the production of four work items, labeled J1 through J4, across three machines, labeled M1, M2, and M3, while respecting a shared fixture constraint. The plant must schedule every operation of every job, choosing for each operation one of its eligible machines, and the goal is to minimize the makespan, that is, the completion time of the very last operation across all jobs. Each job consists of a fixed ordered sequence of operations that must be performed one after another, with each operation's start no earlier than the completion of the preceding operation in the same job. Setup times are included in the duration of each operation and depend on the machine chosen. Each job also has a release time before which its first operation cannot begin. Machines cannot process two operations at the same time, and there are no machine availability windows, shift calendars, or global downtime intervals specified, so all machines are available at all times subject only to the scheduling constraints. One shared fixture, F1, has a capacity of one copy, meaning that at most one operation requiring F1 may be in process at any given moment, so operations requiring F1 cannot overlap in time. None of the jobs have due dates.

The specific data are as follows.

Job J1 has a release time of 4 and no due date. Its first operation, J1-O1, requires no fixture and can be run on machine M2 with a setup time of 0 and a processing time of 6, on machine M1 with a setup time of 0 and a processing time of 9, or on machine M3 with a setup time of 2 and a processing time of 5. Its second operation, J1-O2, requires no fixture and can only be run on machine M2, with a setup time of 2 and a processing time of 6. Its third operation, J1-O3, requires fixture F1 and can be run on machine M1 with a setup time of 0 and a processing time of 9, or on machine M3 with a setup time of 3 and a processing time of 1. Its fourth operation, J1-O4, also requires fixture F1 and can be run on machine M2 with a setup time of 1 and a processing time of 3, or on machine M3 with a setup time of 2 and a processing time of 7.

Job J2 has a release time of 2 and no due date. Its first operation, J2-O1, requires no fixture and can be run on machine M3 with a setup time of 0 and a processing time of 7, on machine M1 with a setup time of 2 and a processing time of 3, or on machine M2 with a setup time of 2 and a processing time of 7. Its second operation, J2-O2, requires no fixture and can be run on machine M2 with a setup time of 3 and a processing time of 8, on machine M3 with a setup time of 1 and a processing time of 5, or on machine M1 with a setup time of 3 and a processing time of 5. Its third operation, J2-O3, requires no fixture and can be run on machine M1 with a setup time of 1 and a processing time of 4, on machine M2 with a setup time of 1 and a processing time of 7, or on machine M3 with a setup time of 0 and a processing time of 7. Its fourth operation, J2-O4, requires no fixture and can be run on machine M1 with a setup time of 3 and a processing time of 7, or on machine M2 with a setup time of 1 and a processing time of 9.

Job J3 has a release time of 1 and no due date. Its first operation, J3-O1, requires no fixture and can only be run on machine M2, with a setup time of 0 and a processing time of 6. Its second operation, J3-O2, requires no fixture and can be run on machine M3 with a setup time of 1 and a processing time of 8, or on machine M1 with a setup time of 2 and a processing time of 4. Its third operation, J3-O3, requires fixture F1 and can be run on machine M3 with a setup time of 3 and a processing time of 3, on machine M1 with a setup time of 2 and a processing time of 2, or on machine M2 with a setup time of 2 and a processing time of 4. Its fourth operation, J3-O4, requires no fixture and can be run on machine M3 with a setup time of 3 and a processing time of 6, on machine M2 with a setup time of 3 and a processing time of 2, or on machine M1 with a setup time of 2 and a operation duration of 9.

Job J4 has a release time of 3 and no due date. Its first operation, J4-O1, requires no fixture and can be run on machine M3 with a setup time of 0 and a processing time of 8, on machine M2 with a setup time of 1 and a processing time of 6, or on machine M1 with a setup time of 1 and a processing time of 7. Its second operation, J4-O2, requires fixture F1 and can only be run on machine M2, with a setup time of 2 and a processing time of 7. Its third operation, J4-O3, requires no fixture and can only be run on machine M2, with a setup time of 0 and a processing time of 9.

Every operation must be assigned to exactly one of its eligible machines. For each operation, the completion time equals its start time plus the setup time and processing time of the chosen machine. Consecutive operations within a job must respect precedence, so each operation starts no earlier than the completion of the previous operation in its job. Each job's first operation cannot start before that job's release time. No two operations assigned to the same machine may overlap in time. Because fixture F1 has a capacity of one, no two operations requiring F1 may overlap in time. The goal is to find a feasible assignment and schedule that minimizes the makespan, the time at which all operations of all jobs are complete.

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

### Decision Variables
- $x_{j,k,m}\in\{0,1\}$: 1 if operation $(j,k)$ is assigned to machine $m$, 0 otherwise; defined for $m\in M_{j,k}$.
- $s_{j,k}\ge 0$: start time of operation $(j,k)$ (including its setup).
- $e_{j,k}\ge 0$: completion time of operation $(j,k)$.
- $C_{\max}\ge 0$: makespan.

### Objective and Constraints

$$
\min C_{\max}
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

7. **Makespan.** For every job $j$:
$$
C_{\max}\ge e_{j,|K_j|}.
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
    machines = ["M1", "M2", "M3"]
    jobs = [
        {
            "name": "J1",
            "release": 4,
            "due": None,
            "tasks": [
                {"name": "J1-O1", "alternatives": [(0, 6, 1), (0, 9, 0), (2, 5, 2)], "fixture": None},
                {"name": "J1-O2", "alternatives": [(2, 6, 1)], "fixture": None},
                {"name": "J1-O3", "alternatives": [(0, 9, 0), (3, 1, 2)], "fixture": "F1"},
                {"name": "J1-O4", "alternatives": [(1, 3, 1), (2, 7, 2)], "fixture": None},
            ],
        },
        {
            "name": "J2",
            "release": 2,
            "due": None,
            "tasks": [
                {"name": "J2-O1", "alternatives": [(0, 7, 2), (2, 3, 0), (2, 7, 1)], "fixture": None},
                {"name": "J2-O2", "alternatives": [(3, 8, 1), (1, 5, 2), (3, 5, 0)], "fixture": None},
                {"name": "J2-O3", "alternatives": [(1, 4, 0), (1, 7, 1), (0, 7, 2)], "fixture": None},
                {"name": "J2-O4", "alternatives": [(3, 7, 0), (1, 9, 1)], "fixture": None},
            ],
        },
        {
            "name": "J3",
            "release": 1,
            "due": None,
            "tasks": [
                {"name": "J3-O1", "alternatives": [(0, 6, 1)], "fixture": None},
                {"name": "J3-O2", "alternatives": [(1, 8, 2), (2, 4, 0)], "fixture": None},
                {"name": "J3-O3", "alternatives": [(3, 3, 2), (2, 2, 0), (2, 4, 1)], "fixture": "F1"},
                {"name": "J3-O4", "alternatives": [(3, 6, 2), (3, 2, 1), (2, 9, 0)], "fixture": None},
            ],
        },
        {
            "name": "J4",
            "release": 3,
            "due": None,
            "tasks": [
                {"name": "J4-O1", "alternatives": [(0, 8, 2), (1, 6, 1), (1, 7, 0)], "fixture": None},
                {"name": "J4-O2", "alternatives": [(2, 7, 1)], "fixture": "F1"},
                {"name": "J4-O3", "alternatives": [(0, 9, 1)], "fixture": None},
            ],
        },
    ]
    fixtures = ["F1"]
    fixture_capacities = {"F1": 1}
    downtimes = {}
    shift_calendar = []
    objective = "makespan"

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

### Decision Variables
- $x_{j,k,m}\in\{0,1\}$: 1 if operation $(j,k)$ is assigned to machine $m$, 0 otherwise; defined for $m\in M_{j,k}$.
- $s_{j,k}\ge 0$: start time of operation $(j,k)$ (including its setup).
- $e_{j,k}\ge 0$: completion time of operation $(j,k)$.
- $C_{\max}\ge 0$: makespan.

### Objective and Constraints

$$
\min C_{\max}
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

7. **Makespan.** For every job $j$:
$$
C_{\max}\ge e_{j,|K_j|}.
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
    machines = ["M1", "M2", "M3"]
    jobs = [
        {
            "name": "J1",
            "release": 4,
            "due": None,
            "tasks": [
                {"name": "J1-O1", "alternatives": [(0, 6, 1), (0, 9, 0), (2, 5, 2)], "fixture": None},
                {"name": "J1-O2", "alternatives": [(2, 6, 1)], "fixture": None},
                {"name": "J1-O3", "alternatives": [(0, 9, 0), (3, 1, 2)], "fixture": "F1"},
                {"name": "J1-O4", "alternatives": [(1, 3, 1), (2, 7, 2)], "fixture": "F1"},
            ],
        },
        {
            "name": "J2",
            "release": 2,
            "due": None,
            "tasks": [
                {"name": "J2-O1", "alternatives": [(0, 7, 2), (2, 3, 0), (2, 7, 1)], "fixture": None},
                {"name": "J2-O2", "alternatives": [(3, 8, 1), (1, 5, 2), (3, 5, 0)], "fixture": None},
                {"name": "J2-O3", "alternatives": [(1, 4, 0), (1, 7, 1), (0, 7, 2)], "fixture": None},
                {"name": "J2-O4", "alternatives": [(3, 7, 0), (1, 9, 1)], "fixture": None},
            ],
        },
        {
            "name": "J3",
            "release": 1,
            "due": None,
            "tasks": [
                {"name": "J3-O1", "alternatives": [(0, 6, 1)], "fixture": None},
                {"name": "J3-O2", "alternatives": [(1, 8, 2), (2, 4, 0)], "fixture": None},
                {"name": "J3-O3", "alternatives": [(3, 3, 2), (2, 2, 0), (2, 4, 1)], "fixture": "F1"},
                {"name": "J3-O4", "alternatives": [(3, 6, 2), (3, 2, 1), (2, 9, 0)], "fixture": None},
            ],
        },
        {
            "name": "J4",
            "release": 3,
            "due": None,
            "tasks": [
                {"name": "J4-O1", "alternatives": [(0, 8, 2), (1, 6, 1), (1, 7, 0)], "fixture": None},
                {"name": "J4-O2", "alternatives": [(2, 7, 1)], "fixture": "F1"},
                {"name": "J4-O3", "alternatives": [(0, 9, 1)], "fixture": None},
            ],
        },
    ]
    fixtures = ["F1"]
    fixture_capacities = {"F1": 1}
    downtimes = {}
    shift_calendar = []
    objective = "makespan"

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

Operation J1-O4 requires shared fixture F1 (capacity 1), but the candidate omits that requirement.

### Repair Method

Restore `fixture="F1"` for J1-O4 and keep the fixture capacity constraint for that fixture. After restoring the data, rebuild the CP-SAT model, solve it, and verify `Status: OPTIMAL` and the expected objective.

---

## 检查信息（非训练内容）

- **instance_id**: `fjsp_cpsat_0036`
- **fault_type**: `drop_fixture_from_operation`
- **fault_summary**: `Omitted the fixture requirement of one operation`
- **candidate_program_status**: `OPTIMAL`
- **candidate_objective_value**: `41`
- **correct_objective_value**: `41`
- **source_record_id**: `fjsp_cpsat_en_0036`

**fault_details：**

```json
{
  "fault_type": "drop_fixture_from_operation",
  "job": "J1",
  "operation": "J1-O4",
  "fixture": "F1",
  "capacity": 1,
  "remaining_fixture_operations": [
    "J1-O3",
    "J3-O3",
    "J4-O2"
  ]
}
```
