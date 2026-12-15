# fjsp_correction_zh_0062

> zh | wrong_objective_tardiness | candidate=OPTIMAL | objective=makespan:40 | instance=fjsp_cpsat_0031

**Input - Natural Language Problem:**

某柔性作业车间需要安排五个工件在三台机器上的加工任务，目标是最小化所有工件的最长完工时间。车间共有三台机器，分别为M1、M2和M3，所有机器在整个计划期内均可用，没有班次日历中的不可用时段，也没有设备可用时间窗限制。车间没有共用夹具，所有工序均不需要夹具。每个工件由若干道工序组成，工序必须按照给定顺序依次加工，每道工序只能选择其可选机器集合中的一台机器进行加工，且一旦选定机器，该工序的准备时间和加工时间即由该机器决定。每台机器在同一时刻只能加工一道工序，不同工序在同一台机器上不得重叠。每个工件有其释放时间，工件的第一道工序不得在其释放时间之前开始。

工件J1的释放时间为2，无到期时间。J1包含三道工序。J1-O1只能选择机器M3，准备时间为1，加工时间为1。J1-O2可选择机器M3（准备时间3，加工时间9）或机器M2（准备时间3，加工时间4）。J1-O3可选择机器M3（准备时间0，加工时间9）、机器M2（准备时间3，加工时间8）或机器M1（准备时间1，加工时间6）。

工件J2的释放时间为1，无到期时间。J2包含四道工序。J2-O1可选择机器M2（准备时间0，加工时间5）或机器M3（准备时间0，加工时间4）。J2-O2可选择机器M1（准备时间2，加工时间9）、机器M2（准备时间2，加工时间9）或机器M3（准备时间3，加工时间3）。J2-O3可选择机器M1（准备时间0，加工时间4）或机器M2（准备时间0，加工时间4）。J2-O4可选择机器M1（准备时间2，加工时间8）或机器M2（准备时间3，加工时间5）。

工件J3的释放时间为0，无到期时间。J3包含四道工序。J3-O1可选择机器M1（准备时间1，加工时间1）或机器M2（准备时间3，加工时间6）。J3-O2可选择机器M2（准备时间0，加工时间6）或机器M3（准备时间3，加工时间7）。J3-O3只能选择机器M2，准备时间为3，加工时间为6。J3-O4只能选择机器M1，准备时间为1，加工时间为7。

工件J4的释放时间为2，无到期时间。J4包含四道工序。J4-O1只能选择机器M1，准备时间为1，加工时间为5。J4-O2可选择机器M1（准备时间1，加工时间8）或机器M2（准备时间2，加工时间9）。J4-O3可选择机器M1（准备时间0，加工时间4）或机器M3（准备时间3，加工时间3）。J4-O4可选择机器M1（准备时间1，加工时间1）或机器M2（准备时间2，加工时间3）。

工件J5的释放时间为0，无到期时间。J5包含四道工序。J5-O1可选择机器M1（准备时间1，加工时间4）或机器M2（准备时间2，加工时间6）。J5-O2可选择机器M1（准备时间0，加工时间3）或机器M2（准备时间0，加工时间3）。J5-O3可选择机器M3（准备时间1，加工时间5）、机器M2（准备时间3，加工时间3）或机器M1（准备时间3，加工时间3）。J5-O4只能选择机器M2，准备时间为3，加工时间为5。

每道工序的加工时长包括其准备时间和加工时间，工序的完成时间等于其开始时间加上所选机器对应的准备时间与加工时间之和。同一工件的相邻工序之间必须满足先后顺序，后一道工序的开始时间不得早于前一道工序的完成时间。所有工件的第一道工序的开始时间不得早于各自工件的释放时间。每台机器上分配的所有工序之间不得存在时间重叠，即同一台机器在同一时刻最多加工一道工序。需要为每道工序从候选机器中选定唯一一台机器，并确定各工序的开始时间，使得所有加工对象最后一道工序的完成时间的最大值尽可能小。目标为最小化最大完工时间。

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
    machines = ["M1", "M2", "M3"]
    jobs = [
        {
            "name": "J1",
            "release": 2,
            "due": 20,
            "tasks": [
                {"name": "J1-O1", "alternatives": [(1, 1, 2)], "fixture": None},
                {"name": "J1-O2", "alternatives": [(3, 9, 2), (3, 4, 1)], "fixture": None},
                {"name": "J1-O3", "alternatives": [(0, 9, 2), (3, 8, 1), (1, 6, 0)], "fixture": None},
            ],
        },
        {
            "name": "J2",
            "release": 1,
            "due": 23,
            "tasks": [
                {"name": "J2-O1", "alternatives": [(0, 5, 1), (0, 4, 2)], "fixture": None},
                {"name": "J2-O2", "alternatives": [(2, 9, 0), (2, 9, 1), (3, 3, 2)], "fixture": None},
                {"name": "J2-O3", "alternatives": [(0, 4, 0), (0, 4, 1)], "fixture": None},
                {"name": "J2-O4", "alternatives": [(2, 8, 0), (3, 5, 1)], "fixture": None},
            ],
        },
        {
            "name": "J3",
            "release": 0,
            "due": 25,
            "tasks": [
                {"name": "J3-O1", "alternatives": [(1, 1, 0), (3, 6, 1)], "fixture": None},
                {"name": "J3-O2", "alternatives": [(0, 6, 1), (3, 7, 2)], "fixture": None},
                {"name": "J3-O3", "alternatives": [(3, 6, 1)], "fixture": None},
                {"name": "J3-O4", "alternatives": [(1, 7, 0)], "fixture": None},
            ],
        },
        {
            "name": "J4",
            "release": 2,
            "due": 23,
            "tasks": [
                {"name": "J4-O1", "alternatives": [(1, 5, 0)], "fixture": None},
                {"name": "J4-O2", "alternatives": [(1, 8, 0), (2, 9, 1)], "fixture": None},
                {"name": "J4-O3", "alternatives": [(0, 4, 0), (3, 3, 2)], "fixture": None},
                {"name": "J4-O4", "alternatives": [(1, 1, 0), (2, 3, 1)], "fixture": None},
            ],
        },
        {
            "name": "J5",
            "release": 0,
            "due": 26,
            "tasks": [
                {"name": "J5-O1", "alternatives": [(1, 4, 0), (2, 6, 1)], "fixture": None},
                {"name": "J5-O2", "alternatives": [(0, 3, 0), (0, 3, 1)], "fixture": None},
                {"name": "J5-O3", "alternatives": [(1, 5, 2), (3, 3, 1), (3, 3, 0)], "fixture": None},
                {"name": "J5-O4", "alternatives": [(3, 5, 1)], "fixture": None},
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

6. **Makespan.** For every job $j$:
$$
C_{\max}\ge e_{j,|K_j|}.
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
    machines = ["M1", "M2", "M3"]
    jobs = [
        {
            "name": "J1",
            "release": 2,
            "due": None,
            "tasks": [
                {"name": "J1-O1", "alternatives": [(1, 1, 2)], "fixture": None},
                {"name": "J1-O2", "alternatives": [(3, 9, 2), (3, 4, 1)], "fixture": None},
                {"name": "J1-O3", "alternatives": [(0, 9, 2), (3, 8, 1), (1, 6, 0)], "fixture": None},
            ],
        },
        {
            "name": "J2",
            "release": 1,
            "due": None,
            "tasks": [
                {"name": "J2-O1", "alternatives": [(0, 5, 1), (0, 4, 2)], "fixture": None},
                {"name": "J2-O2", "alternatives": [(2, 9, 0), (2, 9, 1), (3, 3, 2)], "fixture": None},
                {"name": "J2-O3", "alternatives": [(0, 4, 0), (0, 4, 1)], "fixture": None},
                {"name": "J2-O4", "alternatives": [(2, 8, 0), (3, 5, 1)], "fixture": None},
            ],
        },
        {
            "name": "J3",
            "release": 0,
            "due": None,
            "tasks": [
                {"name": "J3-O1", "alternatives": [(1, 1, 0), (3, 6, 1)], "fixture": None},
                {"name": "J3-O2", "alternatives": [(0, 6, 1), (3, 7, 2)], "fixture": None},
                {"name": "J3-O3", "alternatives": [(3, 6, 1)], "fixture": None},
                {"name": "J3-O4", "alternatives": [(1, 7, 0)], "fixture": None},
            ],
        },
        {
            "name": "J4",
            "release": 2,
            "due": None,
            "tasks": [
                {"name": "J4-O1", "alternatives": [(1, 5, 0)], "fixture": None},
                {"name": "J4-O2", "alternatives": [(1, 8, 0), (2, 9, 1)], "fixture": None},
                {"name": "J4-O3", "alternatives": [(0, 4, 0), (3, 3, 2)], "fixture": None},
                {"name": "J4-O4", "alternatives": [(1, 1, 0), (2, 3, 1)], "fixture": None},
            ],
        },
        {
            "name": "J5",
            "release": 0,
            "due": None,
            "tasks": [
                {"name": "J5-O1", "alternatives": [(1, 4, 0), (2, 6, 1)], "fixture": None},
                {"name": "J5-O2", "alternatives": [(0, 3, 0), (0, 3, 1)], "fixture": None},
                {"name": "J5-O3", "alternatives": [(1, 5, 2), (3, 3, 1), (3, 3, 0)], "fixture": None},
                {"name": "J5-O4", "alternatives": [(3, 5, 1)], "fixture": None},
            ],
        },
    ]
    fixtures = []
    fixture_capacities = {}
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

**修复建议与方法:**

### 错误诊断

原问题没有到期时间，目标是最小化 makespan。候选自行构造了到期时间（J1（到期时间 20）；J2（到期时间 23）；J3（到期时间 25）；J4（到期时间 23）；J5（到期时间 26）），并把目标改成了最小化总拖期。

### 修复方法

删除所有到期时间字段和拖期变量，将目标恢复为 makespan；对每个工件定义 `C_max >= 最后一道工序完工时间`，并最小化 `C_max`。 恢复数据后，重新构建 CP-SAT 模型并求解，确认 `Status: OPTIMAL` 且目标值符合原问题。

---

## 检查信息（非训练内容）

- **instance_id**: `fjsp_cpsat_0031`
- **fault_type**: `wrong_objective_tardiness`
- **fault_summary**: `Added due dates and replaced makespan minimization with total tardiness`
- **candidate_program_status**: `OPTIMAL`
- **candidate_objective_value**: `46`
- **correct_objective_value**: `40`
- **source_record_id**: `fjsp_cpsat_zh_0031`

**fault_details：**

```json
{
  "fault_type": "wrong_objective_tardiness",
  "original_objective": "makespan",
  "invented_due_dates": {
    "J1": 20,
    "J2": 23,
    "J3": 25,
    "J4": 23,
    "J5": 26
  }
}
```
