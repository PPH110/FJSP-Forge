# fjsp_correction_zh_0092

> zh | ignore_release | candidate=OPTIMAL | objective=makespan:23 | instance=fjsp_cpsat_0046

**Input - Natural Language Problem:**

某汽车零部件工厂需要安排一批生产任务在四台设备上的加工顺序与时间，以尽可能缩短全部任务完成的时间。工厂共有四台设备，分别记为 M1、M2、M3、M4，本次生产中不涉及共享夹具。待加工的工件共有五个，分别记为 J1、J2、J3、J4、J5，每个工件由若干道按先后顺序执行的工序组成，各工件的释放时间、工序顺序以及每道工序在可选设备上的准备时间和加工时间如下。

加工对象 J1 的释放时间为 4，无到期时间要求。它包含两道工序：工序 J1-O1 只能在设备 M4 上加工，准备时间为 2、加工时间为 1；工序 J1-O2 也只能在设备 M4 上加工，准备时间为 0、加工时间为 4。

工件 J2 的释放时间为 3，无到期时间要求。它包含两道工序：工序 J2-O1 可在设备 M1 上加工（准备时间 1、加工时间 2），也可在设备 M2 上加工（准备时间 0、加工时间 7）；工序 J2-O2 可在设备 M3 上加工（准备时间 1、加工时间 2），可在设备 M4 上加工（准备时间 2、加工时间 4），也可在设备 M1 上加工（准备时间 1、加工时间 4）。

工件 J3 的释放时间为 1，无到期时间要求。它包含三道工序：工序 J3-O1 可在设备 M4 上加工（准备时间 1、加工时间 6），可在设备 M1 上加工（准备时间 1、加工时间 3），也可在设备 M3 上加工（准备时间 1、加工时间 6）；工序 J3-O2 可在设备 M1 上加工（准备时间 1、加工时间 5），也可在设备 M3 上加工（准备时间 3、加工时间 9）；工序 J3-O3 只能在设备 M3 上加工，准备时间为 0、加工时间为 1。

工件 J4 的释放时间为 4，无到期时间要求。它包含四道工序：工序 J4-O1 可在设备 M1 上加工（准备时间 1、加工时间 2），可在设备 M4 上加工（准备时间 3、加工时间 4），也可在设备 M3 上加工（准备时间 0、加工时间 4）；工序 J4-O2 可在设备 M3 上加工（准备时间 1、加工时间 2），可在设备 M4 上加工（准备时间 3、加工时间 7），也可在设备 M2 上加工（准备时间 1、加工时间 2）；工序 J4-O3 可在设备 M2 上加工（准备时间 1、加工时间 9），也可在设备 M4 上加工（准备时间 1、加工时间 3）；工序 J4-O4 只能在设备 M4 上加工，准备时间为 0、加工时间为 6。

工件 J5 的释放时间为 4，无到期时间要求。它包含三道工序：工序 J5-O1 可在设备 M3 上加工（准备时间 3、加工时间 6），可在设备 M2 上加工（准备时间 3、加工时间 9），也可在设备 M4 上加工（准备时间 2、加工时间 7）；工序 J5-O2 可在设备 M3 上加工（准备时间 0、加工时间 2），可在设备 M2 上加工（准备时间 3、加工时间 3），也可在设备 M4 上加工（准备时间 3、加工时间 5）；工序 J5-O3 可在设备 M2 上加工（准备时间 1、加工时间 4），也可在设备 M3 上加工（准备时间 2、加工时间 8）。

每道工序必须且只能被分配到其可选设备中的一台设备上加工，其占用设备的时间为该工序在该设备上的准备时间与加工时间之和。同一工件的各道工序必须按给定顺序依次执行，即后一道工序只能在前一道工序完成后才能开始，且每道工序的开始时间不得早于其所属工件的释放时间。

在设备能力方面，同一台设备在同一时刻只能加工一道工序，任意两道被分配到同一台设备的工序在时间上不得重叠。此外，设备 M4 存在一个设备可用时间窗约束，即 M4 在时间段 [8, 9) 内不可用于加工，任何分配给 M4 的工序都不得与该时间段重叠。工厂还设有统一的班次日历，所有设备在时间段 [36, 38) 和 [74, 76) 内均不可用，任何设备上的任何工序都不得与这两个时间段重叠。

优化的目标是最小化最长完工时间，即所有工件最后一道工序完成时刻的最大值。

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
- $D_m$: set of machine-unavailable intervals $[a,b)$ for machine $m$.
- $C$: set of global shift-calendar intervals $[a,b)$ during which all machines are unavailable.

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

5. **Machine capacity and availability.** For each machine $m$, no two operations assigned to $m$ may overlap in time. No operation assigned to $m$ may overlap any interval in $D_m$. No operation on any machine may overlap any interval in the global shift calendar $C$.

6. **Makespan.** For every job $j$:
$$
C_{\max}\ge e_{j,|K_j|}.
$$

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
            "release": 0,
            "due": None,
            "tasks": [
                {"name": "J1-O1", "alternatives": [(2, 1, 3)], "fixture": None},
                {"name": "J1-O2", "alternatives": [(0, 4, 3)], "fixture": None},
            ],
        },
        {
            "name": "J2",
            "release": 0,
            "due": None,
            "tasks": [
                {"name": "J2-O1", "alternatives": [(1, 2, 0), (0, 7, 1)], "fixture": None},
                {"name": "J2-O2", "alternatives": [(1, 2, 2), (2, 4, 3), (1, 4, 0)], "fixture": None},
            ],
        },
        {
            "name": "J3",
            "release": 0,
            "due": None,
            "tasks": [
                {"name": "J3-O1", "alternatives": [(1, 6, 3), (1, 3, 0), (1, 6, 2)], "fixture": None},
                {"name": "J3-O2", "alternatives": [(1, 5, 0), (3, 9, 2)], "fixture": None},
                {"name": "J3-O3", "alternatives": [(0, 1, 2)], "fixture": None},
            ],
        },
        {
            "name": "J4",
            "release": 0,
            "due": None,
            "tasks": [
                {"name": "J4-O1", "alternatives": [(1, 2, 0), (3, 4, 3), (0, 4, 2)], "fixture": None},
                {"name": "J4-O2", "alternatives": [(1, 2, 2), (3, 7, 3), (1, 2, 1)], "fixture": None},
                {"name": "J4-O3", "alternatives": [(1, 9, 1), (1, 3, 3)], "fixture": None},
                {"name": "J4-O4", "alternatives": [(0, 6, 3)], "fixture": None},
            ],
        },
        {
            "name": "J5",
            "release": 0,
            "due": None,
            "tasks": [
                {"name": "J5-O1", "alternatives": [(3, 6, 2), (3, 9, 1), (2, 7, 3)], "fixture": None},
                {"name": "J5-O2", "alternatives": [(0, 2, 2), (3, 3, 1), (3, 5, 3)], "fixture": None},
                {"name": "J5-O3", "alternatives": [(1, 4, 1), (2, 8, 2)], "fixture": None},
            ],
        },
    ]
    fixtures = []
    fixture_capacities = {}
    downtimes = {3: [(8, 9)]}
    shift_calendar = [[36, 38], [74, 76]]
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
- $D_m$: set of machine-unavailable intervals $[a,b)$ for machine $m$.
- $C$: set of global shift-calendar intervals $[a,b)$ during which all machines are unavailable.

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

5. **Machine capacity and availability.** For each machine $m$, no two operations assigned to $m$ may overlap in time. No operation assigned to $m$ may overlap any interval in $D_m$. No operation on any machine may overlap any interval in the global shift calendar $C$.

6. **Makespan.** For every job $j$:
$$
C_{\max}\ge e_{j,|K_j|}.
$$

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
            "release": 4,
            "due": None,
            "tasks": [
                {"name": "J1-O1", "alternatives": [(2, 1, 3)], "fixture": None},
                {"name": "J1-O2", "alternatives": [(0, 4, 3)], "fixture": None},
            ],
        },
        {
            "name": "J2",
            "release": 3,
            "due": None,
            "tasks": [
                {"name": "J2-O1", "alternatives": [(1, 2, 0), (0, 7, 1)], "fixture": None},
                {"name": "J2-O2", "alternatives": [(1, 2, 2), (2, 4, 3), (1, 4, 0)], "fixture": None},
            ],
        },
        {
            "name": "J3",
            "release": 1,
            "due": None,
            "tasks": [
                {"name": "J3-O1", "alternatives": [(1, 6, 3), (1, 3, 0), (1, 6, 2)], "fixture": None},
                {"name": "J3-O2", "alternatives": [(1, 5, 0), (3, 9, 2)], "fixture": None},
                {"name": "J3-O3", "alternatives": [(0, 1, 2)], "fixture": None},
            ],
        },
        {
            "name": "J4",
            "release": 4,
            "due": None,
            "tasks": [
                {"name": "J4-O1", "alternatives": [(1, 2, 0), (3, 4, 3), (0, 4, 2)], "fixture": None},
                {"name": "J4-O2", "alternatives": [(1, 2, 2), (3, 7, 3), (1, 2, 1)], "fixture": None},
                {"name": "J4-O3", "alternatives": [(1, 9, 1), (1, 3, 3)], "fixture": None},
                {"name": "J4-O4", "alternatives": [(0, 6, 3)], "fixture": None},
            ],
        },
        {
            "name": "J5",
            "release": 4,
            "due": None,
            "tasks": [
                {"name": "J5-O1", "alternatives": [(3, 6, 2), (3, 9, 1), (2, 7, 3)], "fixture": None},
                {"name": "J5-O2", "alternatives": [(0, 2, 2), (3, 3, 1), (3, 5, 3)], "fixture": None},
                {"name": "J5-O3", "alternatives": [(1, 4, 1), (2, 8, 2)], "fixture": None},
            ],
        },
    ]
    fixtures = []
    fixture_capacities = {}
    downtimes = {3: [(8, 9)]}
    shift_calendar = [[36, 38], [74, 76]]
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

候选把所有工件的释放时间都设成了 0，但原问题中存在正的释放时间：J1（释放时间 4）；J2（释放时间 3）；J3（释放时间 1）；J4（释放时间 4）；J5（释放时间 4）。

### 修复方法

恢复每个工件的释放时间，并对该工件的第一道工序添加 `start >= release` 约束。 恢复数据后，重新构建 CP-SAT 模型并求解，确认 `Status: OPTIMAL` 且目标值符合原问题。

---

## 检查信息（非训练内容）

- **instance_id**: `fjsp_cpsat_0046`
- **fault_type**: `ignore_release`
- **fault_summary**: `Set all release times to zero`
- **candidate_program_status**: `OPTIMAL`
- **candidate_objective_value**: `19`
- **correct_objective_value**: `23`
- **source_record_id**: `fjsp_cpsat_zh_0046`

**fault_details：**

```json
{
  "fault_type": "ignore_release",
  "releases": {
    "J1": 4,
    "J2": 3,
    "J3": 1,
    "J4": 4,
    "J5": 4
  }
}
```
