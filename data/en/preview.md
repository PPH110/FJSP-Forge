# FJSP CP-SAT Training Example Preview (en)

The dataset files are JSONL. This preview renders the first records as Markdown.

## fjsp_cpsat_en_0001

### Prompt

```text
Input - Natural Language Problem:

This is a production scheduling problem for a precision machining plant, where a set of jobs must be processed through a series of operations on a set of machines, with the goal of minimizing the makespan, which is the completion time of the last operation across all jobs.

The plant has four machines: M1, M2, M3, and M4. There are no shared fixtures in this problem. Five jobs must be scheduled: J1, J2, J3, J4, and J5. Each job has a release time, no due date, and an ordered sequence of operations that must be completed in order. Each operation can be performed on one of several candidate machines, and the setup time and processing time depend on which machine is chosen. The duration of an operation on a machine includes both its setup time and its processing time.

The jobs and their operations are as follows:

- J1 has release time 1 and three operations. J1-O1 can run on M2 with setup 0 and processing 1, or on M4 with setup 3 and processing 1. J1-O2 can run on M3 with setup 1 and processing 5, or on M4 with setup 0 and processing 8. J1-O3 can run on M2 with setup 2 and processing 7, on M4 with setup 2 and processing 3, or on M1 with setup 2 and processing 4.

- J2 has release time 3 and two operations. J2-O1 can run on M4 with setup 2 and processing 4, on M3 with setup 1 and processing 9, or on M1 with setup 2 and processing 8. J2-O2 can only run on M3 with setup 3 and processing 3.

- J3 has release time 2 and four operations. J3-O1 can run on M1 with setup 3 and processing 6, on M4 with setup 0 and processing 1, or on M3 with setup 0 and processing 8. J3-O2 can only run on M2 with setup 3 and processing 5. J3-O3 can run on M4 with setup 0 and processing 4, on M3 with setup 2 and processing 1, or on M2 with setup 1 and processing 8. J3-O4 can only run on M3 with setup 2 and processing 2.

- J4 has release time 2 and four operations. J4-O1 can only run on M3 with setup 0 and processing 9. J4-O2 can only run on M2 with setup 0 and processing 1. J4-O3 can run on M4 with setup 2 and processing 1, on M1 with setup 1 and processing 5, or on M2 with setup 3 and processing 4. J4-O4 can only run on M2 with setup 3 and processing 2.

- J5 has release time 3 and four operations. J5-O1 can run on M2 with setup 0 and processing 1, on M3 with setup 1 and processing 8, or on M1 with setup 0 and processing 7. J5-O2 can only run on M2 with setup 2 and processing 8. J5-O3 can run on M3 with setup 2 and processing 6, on M1 with setup 1 and processing 6, or on M2 with setup 0 and processing 3. J5-O4 can only run on M3 with setup 3 and processing 3.

The scheduling must respect several constraints. Each operation must be assigned to exactly one of its eligible machines. Once assigned, the operation's completion time equals its start time plus the setup time and processing time for that machine. Within each job, operations must follow their specified order, so each operation cannot start until the previous operation in the same job has completed. No operation of a job may start before that job's release time.

On each machine, no two operations assigned to that machine may overlap in time, reflecting the machine's capacity to process only one operation at a time. Additionally, there are machine availability windows and downtime intervals that operations must avoid. Machine M2 is unavailable during the interval from time 6 to time 7. There is also a global shift calendar with breaks during which all machines are unavailable: the interval from time 42 to time 43, and the interval from time 85 to time 86. No operation on any machine may overlap these global shift-calendar breaks, and no operation assigned to M2 may overlap its availability window downtime.

The objective is to minimize the makespan, which is the time at which the final operation of the last workpiece to finish is completed. In other words, the plant seeks to schedule all operations across all jobs and machines as early as possible, respecting all precedence, release-time, capacity, and availability constraints, so that the overall completion time of the entire set of jobs is minimized.
```

### Completion

~~~~markdown
Target - Mathematical Model and Program:

## Mathematical Model:

### Sets and Parameters
- \(J\): set of jobs, indexed by \(j\).
- \(K_j\): ordered set of operations of job \(j\), indexed by \(k\).
- \(M\): set of machines, indexed by \(m\).
- \(M_{j,k}\subseteq M\): set of eligible machines for operation \((j,k)\).
- \(p_{j,k,m}\in\mathbb{Z}_{>0}\): processing time of operation \((j,k)\) on eligible machine \(m\).
- \(q_{j,k,m}\in\mathbb{Z}_{\ge 0}\): setup time of operation \((j,k)\) on eligible machine \(m\).
- \(r_j\in\mathbb{Z}_{\ge 0}\): release time of job \(j\).
- \(D_m\): set of machine-unavailable intervals \([a,b)\) for machine \(m\).
- \(C\): set of global shift-calendar intervals \([a,b)\) during which all machines are unavailable.

### Decision Variables
- \(x_{j,k,m}\in\{0,1\}\): 1 if operation \((j,k)\) is assigned to machine \(m\), 0 otherwise; defined for \(m\in M_{j,k}\).
- \(s_{j,k}\ge 0\): start time of operation \((j,k)\) (including its setup).
- \(e_{j,k}\ge 0\): completion time of operation \((j,k)\).
- \(C_{\max}\ge 0\): makespan.

### Objective and Constraints

\[
\min C_{\max}
\]

subject to:

1. **Assignment.** For every \(j\in J\), \(k\in K_j\):
\[
\sum_{m\in M_{j,k}} x_{j,k,m}=1.
\]

2. **Completion time.** For every \(j\in J\), \(k\in K_j\):
\[
e_{j,k}=s_{j,k}+\sum_{m\in M_{j,k}} (p_{j,k,m}+q_{j,k,m})x_{j,k,m}.
\]

3. **Operation precedence.** For every job \(j\) and consecutive operations \(k,k+1\in K_j\):
\[
s_{j,k+1}\ge e_{j,k}.
\]

4. **Release time.** For every job \(j\):
\[
s_{j,1}\ge r_j.
\]

5. **Machine capacity and availability.** For each machine \(m\), no two operations assigned to \(m\) may overlap in time. No operation assigned to \(m\) may overlap any interval in \(D_m\). No operation on any machine may overlap any interval in the global shift calendar \(C\).

6. **Makespan.** For every job \(j\):
\[
C_{\max}\ge e_{j,|K_j|}.
\]

The model is solved as a constraint programming problem with OR-Tools CP-SAT. Optional intervals represent machine alternatives, and `AddNoOverlap` enforces machine capacity. Fixed intervals represent machine-availability windows and global shift-calendar breaks. Operation precedence, setup-inclusive durations, release times, and the objective are encoded as linear constraints.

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
            "release": 1,
            "due": None,
            "tasks": [
                {"name": "J1-O1", "alternatives": [(0, 1, 1), (3, 1, 3)], "fixture": None},
                {"name": "J1-O2", "alternatives": [(1, 5, 2), (0, 8, 3)], "fixture": None},
                {"name": "J1-O3", "alternatives": [(2, 7, 1), (2, 3, 3), (2, 4, 0)], "fixture": None},
            ],
        },
        {
            "name": "J2",
            "release": 3,
            "due": None,
            "tasks": [
                {"name": "J2-O1", "alternatives": [(2, 4, 3), (1, 9, 2), (2, 8, 0)], "fixture": None},
                {"name": "J2-O2", "alternatives": [(3, 3, 2)], "fixture": None},
            ],
        },
        {
            "name": "J3",
            "release": 2,
            "due": None,
            "tasks": [
                {"name": "J3-O1", "alternatives": [(3, 6, 0), (0, 1, 3), (0, 8, 2)], "fixture": None},
                {"name": "J3-O2", "alternatives": [(3, 5, 1)], "fixture": None},
                {"name": "J3-O3", "alternatives": [(0, 4, 3), (2, 1, 2), (1, 8, 1)], "fixture": None},
                {"name": "J3-O4", "alternatives": [(2, 2, 2)], "fixture": None},
            ],
        },
        {
            "name": "J4",
            "release": 2,
            "due": None,
            "tasks": [
                {"name": "J4-O1", "alternatives": [(0, 9, 2)], "fixture": None},
                {"name": "J4-O2", "alternatives": [(0, 1, 1)], "fixture": None},
                {"name": "J4-O3", "alternatives": [(2, 1, 3), (1, 5, 0), (3, 4, 1)], "fixture": None},
                {"name": "J4-O4", "alternatives": [(3, 2, 1)], "fixture": None},
            ],
        },
        {
            "name": "J5",
            "release": 3,
            "due": None,
            "tasks": [
                {"name": "J5-O1", "alternatives": [(0, 1, 1), (1, 8, 2), (0, 7, 0)], "fixture": None},
                {"name": "J5-O2", "alternatives": [(2, 8, 1)], "fixture": None},
                {"name": "J5-O3", "alternatives": [(2, 6, 2), (1, 6, 0), (0, 3, 1)], "fixture": None},
                {"name": "J5-O4", "alternatives": [(3, 3, 2)], "fixture": None},
            ],
        },
    ]
    fixtures = []
    fixture_capacities = {}
    downtimes = {1: [(6, 7)]}
    shift_calendar = [[42, 43], [85, 86]]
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
~~~~

## fjsp_cpsat_en_0002

### Prompt

```text
Input - Natural Language Problem:

This electronics assembly plant scheduling problem involves three machines, M1, M2, and M3, and one shared fixture type, F1, which has a capacity of 2 copies. The plant must process four jobs, J1 through J4, each consisting of a sequence of operations that must be completed in order. Each operation requires one allowed machine, and some tasks require the shared fixture F1. The goal is to schedule all operations to minimize the total tardiness across all jobs, where a job's tardiness is the amount by which the completion time of its final operation exceeds its due date, or zero if it finishes on time. There are no machine availability windows, no shift-calendar breaks, and no global machine-unavailable intervals, so all machines are continuously available.

Job J1 has a release time of 2 and a due date of 33. It consists of four operations. J1-O1 can be assigned to M1 with a setup time of 2 and processing time of 3, to M2 with a setup time of 2 and processing time of 7, or to M3 with a setup time of 1 and processing time of 6; it requires no fixture. J1-O2 must be assigned to M1 with a setup time of 3 and processing time of 9, and requires no fixture. J1-O3 must be assigned to M2 with a setup time of 2 and processing time of 2, and requires no fixture. J1-O4 can be assigned to M1 with a setup time of 2 and processing time of 6, or to M2 with a setup time of 3 and processing time of 8; it requires no fixture.

Job J2 has a release time of 4 and a due date of 17. It consists of three operations. J2-O1 can be assigned to M2 with a setup time of 2 and processing time of 6, or to M3 with a setup time of 3 and processing time of 1; it requires fixture F1. J2-O2 can be assigned to M1 with a setup time of 0 and processing time of 3, or to M3 with a setup time of 2 and processing time of 2; it requires no fixture. J2-O3 can be assigned to M1 with a setup time of 0 and processing time of 6, to M2 with a setup time of 3 and processing time of 8, or to M3 with a setup time of 1 and processing time of 6; it requires no fixture.

Job J3 has a release time of 0 and a due date of 16. It consists of four operations. J3-O1 can be assigned to M3 with a setup time of 2 and processing time of 5, to M2 with a setup time of 3 and processing time of 5, or to M1 with a setup time of 1 and processing time of 1; it requires fixture F1. J3-O2 can be assigned to M2 with a setup time of 1 and processing time of 9, or to M1 with a setup time of 1 and processing time of 2; it requires no fixture. J3-O3 can be assigned to M3 with a setup time of 0 and processing time of 5, to M1 with a setup time of 3 and processing time of 4, or to M2 with a setup time of 2 and processing time of 7; it requires no fixture. J3-O4 can be assigned to M3 with a setup time of 3 and processing time of 6, to M2 with a setup time of 3 and processing time of 4, or to M1 with a setup time of 2 and processing time of 1; it requires no fixture.

Job J4 has a release time of 1 and a due date of 17. It consists of four operations. J4-O1 can be assigned to M2 with a setup time of 0 and processing time of 9, or to M1 with a setup time of 1 and processing time of 8; it requires no fixture. J4-O2 can be assigned to M2 with a setup time of 2 and processing time of 6, or to M3 with a setup time of 0 and processing time of 2; it requires no fixture. J4-O3 can be assigned to M3 with a setup time of 1 and processing time of 8, to M1 with a setup time of 0 and processing time of 7, or to M2 with a setup time of 0 and processing time of 2; it requires no fixture. J4-O4 must be assigned to M1 with a setup time of 0 and processing time of 2, and requires no fixture.

Each operation must be assigned to exactly one of its eligible machines. The start time of an operation includes its setup time, and the completion time equals the start time plus the sum of the setup time and processing time on the chosen machine. For each work item, the first operation cannot start before the job's release time, and each subsequent operation cannot start until the previous operation in that job has completed. On each machine, no two operations assigned to that machine may overlap in time. For the shared fixture F1, at any point in time at most 2 operations requiring F1 may be in process simultaneously; operations requiring F1 are J2-O1 and J3-O1. The tardiness of each job is the positive difference between the completion time of its last operation and its due date, and the objective is to minimize the sum of tardiness over all four jobs.
```

### Completion

~~~~markdown
Target - Mathematical Model and Program:

## Mathematical Model:

### Sets and Parameters
- \(J\): set of jobs, indexed by \(j\).
- \(K_j\): ordered set of operations of job \(j\), indexed by \(k\).
- \(M\): set of machines, indexed by \(m\).
- \(M_{j,k}\subseteq M\): set of eligible machines for operation \((j,k)\).
- \(p_{j,k,m}\in\mathbb{Z}_{>0}\): processing time of operation \((j,k)\) on eligible machine \(m\).
- \(q_{j,k,m}\in\mathbb{Z}_{\ge 0}\): setup time of operation \((j,k)\) on eligible machine \(m\).
- \(r_j\in\mathbb{Z}_{\ge 0}\): release time of job \(j\).
- \(F\): set of shared fixtures, indexed by \(f\).
- \(f_{j,k}\in F\cup\{\varnothing\}\): shared fixture required by operation \((j,k)\), or \(\varnothing\) if none.
- \(Q_f\in\mathbb{Z}_{>0}\): number of copies of fixture \(f\).
- \(d_j\in\mathbb{Z}_{\ge 0}\): due date of job \(j\).

### Decision Variables
- \(x_{j,k,m}\in\{0,1\}\): 1 if operation \((j,k)\) is assigned to machine \(m\), 0 otherwise; defined for \(m\in M_{j,k}\).
- \(s_{j,k}\ge 0\): start time of operation \((j,k)\) (including its setup).
- \(e_{j,k}\ge 0\): completion time of operation \((j,k)\).
- \(T_j\ge 0\): tardiness of job \(j\).

### Objective and Constraints

\[
\min \sum_{j\in J} T_j
\]

subject to:

1. **Assignment.** For every \(j\in J\), \(k\in K_j\):
\[
\sum_{m\in M_{j,k}} x_{j,k,m}=1.
\]

2. **Completion time.** For every \(j\in J\), \(k\in K_j\):
\[
e_{j,k}=s_{j,k}+\sum_{m\in M_{j,k}} (p_{j,k,m}+q_{j,k,m})x_{j,k,m}.
\]

3. **Operation precedence.** For every job \(j\) and consecutive operations \(k,k+1\in K_j\):
\[
s_{j,k+1}\ge e_{j,k}.
\]

4. **Release time.** For every job \(j\):
\[
s_{j,1}\ge r_j.
\]

5. **Machine capacity and availability.** For each machine \(m\), no two operations assigned to \(m\) may overlap in time.

6. **Shared fixture capacity.** For each fixture \(f\in F\), at any point in time at most \(Q_f\) operations with \(f_{j,k}=f\) may be in process at the same time. When \(Q_f=1\), this reduces to a no-overlap constraint.

7. **Tardiness.** For every job \(j\):
\[
T_j\ge e_{j,|K_j|}-d_j,\qquad T_j\ge 0.
\]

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
            "release": 2,
            "due": 33,
            "tasks": [
                {"name": "J1-O1", "alternatives": [(2, 3, 0), (2, 7, 1), (1, 6, 2)], "fixture": None},
                {"name": "J1-O2", "alternatives": [(3, 9, 0)], "fixture": None},
                {"name": "J1-O3", "alternatives": [(2, 2, 1)], "fixture": None},
                {"name": "J1-O4", "alternatives": [(2, 6, 0), (3, 8, 1)], "fixture": None},
            ],
        },
        {
            "name": "J2",
            "release": 4,
            "due": 17,
            "tasks": [
                {"name": "J2-O1", "alternatives": [(2, 6, 1), (3, 1, 2)], "fixture": "F1"},
                {"name": "J2-O2", "alternatives": [(0, 3, 0), (2, 2, 2)], "fixture": None},
                {"name": "J2-O3", "alternatives": [(0, 6, 0), (3, 8, 1), (1, 6, 2)], "fixture": None},
            ],
        },
        {
            "name": "J3",
            "release": 0,
            "due": 16,
            "tasks": [
                {"name": "J3-O1", "alternatives": [(2, 5, 2), (3, 5, 1), (1, 1, 0)], "fixture": "F1"},
                {"name": "J3-O2", "alternatives": [(1, 9, 1), (1, 2, 0)], "fixture": None},
                {"name": "J3-O3", "alternatives": [(0, 5, 2), (3, 4, 0), (2, 7, 1)], "fixture": None},
                {"name": "J3-O4", "alternatives": [(3, 6, 2), (3, 4, 1), (2, 1, 0)], "fixture": None},
            ],
        },
        {
            "name": "J4",
            "release": 1,
            "due": 17,
            "tasks": [
                {"name": "J4-O1", "alternatives": [(0, 9, 1), (1, 8, 0)], "fixture": None},
                {"name": "J4-O2", "alternatives": [(2, 6, 1), (0, 2, 2)], "fixture": None},
                {"name": "J4-O3", "alternatives": [(1, 8, 2), (0, 7, 0), (0, 2, 1)], "fixture": None},
                {"name": "J4-O4", "alternatives": [(0, 2, 0)], "fixture": None},
            ],
        },
    ]
    fixtures = ["F1"]
    fixture_capacities = {"F1": 2}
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
~~~~
