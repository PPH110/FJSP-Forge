# fjsp_correction_en_0188

> en | ignore_setup | candidate=OPTIMAL | objective=total_tardiness:42 | instance=fjsp_cpsat_0094

**Input - Natural Language Problem:**

This is a production scheduling problem for an electronics assembly plant. The plant operates three machines, labeled M1, M2, and M3, and must complete five jobs, labeled J1 through J5. Each job consists of a sequence of operations that must be performed in order, and each operation can be carried out on one of several eligible machines, with machine-dependent setup and processing times. No shared fixtures are involved in this problem. The plant must respect each workpiece's release time, meaning no operation of a job may begin before that job is released, and the plant must also respect a global shift-calendar break: all machine tools are unavailable during the interval from time 67 to time 68. There are no other machine availability windows. The goal is to assign each operation to an eligible machine and schedule all operations so that no machine processes two operations at the same time and no operation overlaps the global break, while minimizing the total tardiness across all jobs. A job's tardiness is the amount by which the completion time of its last operation exceeds its due date, counted only if positive; the total tardiness is the sum of these values over all five jobs.

The jobs and their operations are as follows.

Job J1 has release time 3 and due date 19. It has two operations. Operation J1-O1 can only be performed on machine M3, with a setup time of 2 and a processing time of 3. Operation J1-O2 can only be performed on machine M1, with a setup time of 1 and a processing time of 6. J1-O2 must start after J1-O1 is completed.

Job J2 has release time 2 and due date 24. It has four operations. Operation J2-O1 can be performed on machine M2 with a setup time of 2 and a processing time of 6, or on machine M1 with a setup time of 2 and a processing time of 7. Operation J2-O2 can be performed on machine M2 with a setup time of 2 and a processing time of 2, on machine M1 with a setup time of 0 and a processing time of 1, or on machine M3 with a setup time of 3 and a processing time of 6. Operation J2-O3 can be performed on machine M1 with a setup time of 0 and a processing time of 6, on machine M2 with a setup time of 2 and a processing time of 5, or on machine M3 with a setup time of 3 and a processing time of 4. Operation J2-O4 can only be performed on machine M3, with a setup time of 0 and a processing time of 6. The operations must be performed in the order J2-O1, then J2-O2, then J2-O3, then J2-O4.

Job J3 has release time 1 and due date 28. It has four operations. Operation J3-O1 can be performed on machine M1 with a setup time of 1 and a processing time of 6, on machine M3 with a setup time of 2 and a processing time of 9, or on machine M2 with a setup time of 2 and a processing time of 5. Operation J3-O2 can only be performed on machine M3, with a setup time of 1 and a processing time of 4. Operation J3-O3 can be performed on machine M2 with a setup time of 0 and a processing time of 4, or on machine M3 with a setup time of 3 and a processing time of 1. Operation J3-O4 can only be performed on machine M3, with a setup time of 1 and a processing time of 7. The operations must be performed in the order J3-O1, then J3-O2, then J3-O3, then J3-O4.

Job J4 has release time 1 and due date 22. It has three operations. Operation J4-O1 can be performed on machine M3 with a setup time of 3 and a processing time of 5, on machine M2 with a setup time of 0 and a processing time of 8, or on machine M1 with a setup time of 1 and a processing time of 6. Operation J4-O2 can be performed on machine M3 with a setup time of 0 and a processing time of 4, on machine M2 with a setup time of 1 and a processing time of 8, or on machine M1 with a setup time of 3 and a processing time of 5. Operation J4-O3 can only be performed on machine M3, with a setup time of 3 and a processing time of 6. The operations must be performed in the order J4-O1, then J4-O2, then J4-O3.

Job J5 has release time 2 and due date 32. It has four operations. Operation J5-O1 can only be performed on machine M1, with a setup time of 1 and a processing time of 5. Operation J5-O2 can only be performed on machine M3, with a setup time of 1 and a processing time of 9. Operation J5-O3 can be performed on machine M1 with a setup time of 1 and a processing time of 9, or on machine M2 with a setup time of 3 and a processing time of 3. Operation J5-O4 can be performed on machine M1 with a setup time of 0 and a processing time of 6, or on machine M3 with a setup time of 2 and a processing time of 7. The operations must be performed in the order J5-O1, then J5-O2, then J5-O3, then J5-O4.

For each operation, the setup time is included in the operation's duration along with its processing time, so an operation occupies its assigned machine for the sum of its setup and processing times. Each operation must be assigned to exactly one of its eligible machines. No two operations assigned to the same machine may overlap in time, and no operation on any machine may overlap the global shift-calendar break from time 67 to time 68. Every operation of a job must start no earlier than that job's release time, and each operation must start only after the preceding operation of the same job has completed. The objective is to minimize the total tardiness, which is the sum over all five workpieces of the positive part of each job's last operation completion time minus its due date.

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
            "release": 3,
            "due": 19,
            "tasks": [
                {"name": "J1-O1", "alternatives": [(0, 3, 2)], "fixture": None},
                {"name": "J1-O2", "alternatives": [(0, 6, 0)], "fixture": None},
            ],
        },
        {
            "name": "J2",
            "release": 2,
            "due": 24,
            "tasks": [
                {"name": "J2-O1", "alternatives": [(0, 6, 1), (0, 7, 0)], "fixture": None},
                {"name": "J2-O2", "alternatives": [(0, 2, 1), (0, 1, 0), (0, 6, 2)], "fixture": None},
                {"name": "J2-O3", "alternatives": [(0, 6, 0), (0, 5, 1), (0, 4, 2)], "fixture": None},
                {"name": "J2-O4", "alternatives": [(0, 6, 2)], "fixture": None},
            ],
        },
        {
            "name": "J3",
            "release": 1,
            "due": 28,
            "tasks": [
                {"name": "J3-O1", "alternatives": [(0, 6, 0), (0, 9, 2), (0, 5, 1)], "fixture": None},
                {"name": "J3-O2", "alternatives": [(0, 4, 2)], "fixture": None},
                {"name": "J3-O3", "alternatives": [(0, 4, 1), (0, 1, 2)], "fixture": None},
                {"name": "J3-O4", "alternatives": [(0, 7, 2)], "fixture": None},
            ],
        },
        {
            "name": "J4",
            "release": 1,
            "due": 22,
            "tasks": [
                {"name": "J4-O1", "alternatives": [(0, 5, 2), (0, 8, 1), (0, 6, 0)], "fixture": None},
                {"name": "J4-O2", "alternatives": [(0, 4, 2), (0, 8, 1), (0, 5, 0)], "fixture": None},
                {"name": "J4-O3", "alternatives": [(0, 6, 2)], "fixture": None},
            ],
        },
        {
            "name": "J5",
            "release": 2,
            "due": 32,
            "tasks": [
                {"name": "J5-O1", "alternatives": [(0, 5, 0)], "fixture": None},
                {"name": "J5-O2", "alternatives": [(0, 9, 2)], "fixture": None},
                {"name": "J5-O3", "alternatives": [(0, 9, 0), (0, 3, 1)], "fixture": None},
                {"name": "J5-O4", "alternatives": [(0, 6, 0), (0, 7, 2)], "fixture": None},
            ],
        },
    ]
    fixtures = []
    fixture_capacities = {}
    downtimes = {}
    shift_calendar = [[67, 68]]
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
            "release": 3,
            "due": 19,
            "tasks": [
                {"name": "J1-O1", "alternatives": [(2, 3, 2)], "fixture": None},
                {"name": "J1-O2", "alternatives": [(1, 6, 0)], "fixture": None},
            ],
        },
        {
            "name": "J2",
            "release": 2,
            "due": 24,
            "tasks": [
                {"name": "J2-O1", "alternatives": [(2, 6, 1), (2, 7, 0)], "fixture": None},
                {"name": "J2-O2", "alternatives": [(2, 2, 1), (0, 1, 0), (3, 6, 2)], "fixture": None},
                {"name": "J2-O3", "alternatives": [(0, 6, 0), (2, 5, 1), (3, 4, 2)], "fixture": None},
                {"name": "J2-O4", "alternatives": [(0, 6, 2)], "fixture": None},
            ],
        },
        {
            "name": "J3",
            "release": 1,
            "due": 28,
            "tasks": [
                {"name": "J3-O1", "alternatives": [(1, 6, 0), (2, 9, 2), (2, 5, 1)], "fixture": None},
                {"name": "J3-O2", "alternatives": [(1, 4, 2)], "fixture": None},
                {"name": "J3-O3", "alternatives": [(0, 4, 1), (3, 1, 2)], "fixture": None},
                {"name": "J3-O4", "alternatives": [(1, 7, 2)], "fixture": None},
            ],
        },
        {
            "name": "J4",
            "release": 1,
            "due": 22,
            "tasks": [
                {"name": "J4-O1", "alternatives": [(3, 5, 2), (0, 8, 1), (1, 6, 0)], "fixture": None},
                {"name": "J4-O2", "alternatives": [(0, 4, 2), (1, 8, 1), (3, 5, 0)], "fixture": None},
                {"name": "J4-O3", "alternatives": [(3, 6, 2)], "fixture": None},
            ],
        },
        {
            "name": "J5",
            "release": 2,
            "due": 32,
            "tasks": [
                {"name": "J5-O1", "alternatives": [(1, 5, 0)], "fixture": None},
                {"name": "J5-O2", "alternatives": [(1, 9, 2)], "fixture": None},
                {"name": "J5-O3", "alternatives": [(1, 9, 0), (3, 3, 1)], "fixture": None},
                {"name": "J5-O4", "alternatives": [(0, 6, 0), (2, 7, 2)], "fixture": None},
            ],
        },
    ]
    fixtures = []
    fixture_capacities = {}
    downtimes = {}
    shift_calendar = [[67, 68]]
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

The candidate sets all setup times to zero. The original problem has 24 positive setup values (for example: J1-O1 on M3 has setup 2; J1-O2 on M1 has setup 1; J2-O1 on M2 has setup 2; J2-O1 on M1 has setup 2; J2-O2 on M2 has setup 2).

### Repair Method

Restore `operation['setup'][machine]` for every operation and eligible machine. An alternative's duration is setup plus processing; rebuild machine alternatives as `(setup, processing, machine_id)` and enforce precedence and machine capacity on those setup-inclusive durations. After restoring the data, rebuild the CP-SAT model, solve it, and verify `Status: OPTIMAL` and the expected objective.

---

## 检查信息（非训练内容）

- **instance_id**: `fjsp_cpsat_0094`
- **fault_type**: `ignore_setup`
- **fault_summary**: `Set all setup times to zero`
- **candidate_program_status**: `OPTIMAL`
- **candidate_objective_value**: `17`
- **correct_objective_value**: `42`
- **source_record_id**: `fjsp_cpsat_en_0094`

**fault_details：**

```json
{
  "fault_type": "ignore_setup",
  "positive_setup_examples": [
    {
      "operation": "J1-O1",
      "machine": "M3",
      "setup": 2
    },
    {
      "operation": "J1-O2",
      "machine": "M1",
      "setup": 1
    },
    {
      "operation": "J2-O1",
      "machine": "M2",
      "setup": 2
    },
    {
      "operation": "J2-O1",
      "machine": "M1",
      "setup": 2
    },
    {
      "operation": "J2-O2",
      "machine": "M2",
      "setup": 2
    }
  ],
  "positive_setup_count": 24
}
```
