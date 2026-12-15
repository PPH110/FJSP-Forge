# fjsp_correction_zh_0173

> zh | drop_fixture_from_operation | candidate=OPTIMAL | objective=total_tardiness:29 | instance=fjsp_cpsat_0087

**Input - Natural Language Problem:**

某机加工车间需要对5个工件进行加工排程，车间共有4台机器M1、M2、M3、M4，以及一种共用夹具F1，F1只有1件可用。每个工件由若干道按顺序执行的工序组成，每道工序必须选择一台可选机器进行加工，加工时间包括准备时间和加工时间两部分。工件在释放时间之前不能开始第一道工序，各工序须按工件内的顺序依次进行，同一台机器在同一时刻只能加工一道工序，使用同一夹具的工序在任意时刻同时进行的数量不能超过夹具的可用数量（F1只有1件，因此使用F1的工序之间不能重叠）。目标是合理安排每道工序的机器选择和开始时间，使所有工件的总拖期最小，其中每个工件的拖期等于其最后一道工序的完工时间超过其到期时间的部分（若未超过则为0），总拖期为各工件拖期之和。

各工件的具体数据如下：

J1的释放时间为2，到期时间为17。J1-O1可选机器M4（准备时间3，加工时间2）或M3（准备时间3，加工时间9），不需要夹具；J1-O2可选机器M4（准备时间1，加工时间8）或M1（准备时间1，加工时间6），不需要夹具。

J2的可开始时间为4，到期时间为33。J2-O1候选机器M3（准备时间1，加工时间5）、M2（准备时间1，加工时间5）或M1（准备时间0，加工时间8），不需要夹具；J2-O2只能在机器M3上加工（准备时间3，加工时间9），需要夹具F1；J2-O3可选机器M4（准备时间3，加工时间2）、M3（准备时间2，加工时间7）或M2（准备时间1，加工时间7），不需要夹具；J2-O4可选机器M3（准备时间0，加工时间5）或M2（准备时间1，加工时间7），不需要夹具。

J3的释放时间为0，到期时间为22。J3-O1可选机器M2（准备时间3，加工时间9）或M4（准备时间1，加工时间2），不需要夹具；J3-O2可选机器M4（准备时间2，加工时间2）、M3（准备时间1，加工时间7）或M2（准备时间3，加工时间3），需要夹具F1；J3-O3只能在机器M1上加工（准备时间1，加工时间1），需要夹具F1；J3-O4只能在机器M2上加工（准备时间3，加工时间9），不需要夹具。

J4的释放时间为1，到期时间为15。J4-O1可选机器M2（准备时间3，加工时间5）、M4（准备时间1，加工时间2）或M1（准备时间3，加工时间2），不需要夹具；J4-O2可选机器M3（准备时间1，加工时间3）或M2（准备时间1，加工时间9），不需要夹具；J4-O3可选机器M4（准备时间2，加工时间4）或M1（准备时间0，加工时间9），不需要夹具。

J5的释放时间为1，到期时间为17。J5-O1只能在机器M3上加工（准备时间2，加工时间9），需要夹具F1；J5-O2可选机器M3（准备时间1，加工时间4）或M1（准备时间0，加工时间9），不需要夹具。

班次日历方面，所有机器均没有不可用的时段。设备可用时间窗方面，机器M2在时间段[8, 9)内不可用，即该时间段内不能安排M2上的加工。

需要特别注意的是，夹具F1被J2-O2、J3-O2、J3-O3和J5-O1这几道工序使用，由于F1只有1件，这些工序在时间上不能相互重叠。所有工序的加工时长为其准备时间与加工时间之和，工序的完工时间等于其开始时间加上所选机器对应的准备时间与加工时间之和。目标是最小化总拖期，即所有工件各自最后一道工序完工时间超过其到期时间的部分之和。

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

**修复建议与方法:**

### 错误诊断

工序 J2-O2 需要使用共享夹具 F1（容量 1），但候选漏掉了这个需求。

### 修复方法

为工序 J2-O2 恢复 `fixture="F1"`，并保留该夹具的容量约束。 恢复数据后，重新构建 CP-SAT 模型并求解，确认 `Status: OPTIMAL` 且目标值符合原问题。

---

## 检查信息（非训练内容）

- **instance_id**: `fjsp_cpsat_0087`
- **fault_type**: `drop_fixture_from_operation`
- **fault_summary**: `Omitted the fixture requirement of one operation`
- **candidate_program_status**: `OPTIMAL`
- **candidate_objective_value**: `29`
- **correct_objective_value**: `29`
- **source_record_id**: `fjsp_cpsat_zh_0087`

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
