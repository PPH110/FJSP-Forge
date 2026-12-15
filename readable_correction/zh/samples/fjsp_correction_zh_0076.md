# fjsp_correction_zh_0076

> zh | wrong_objective_tardiness | candidate=OPTIMAL | objective=makespan:30 | instance=fjsp_cpsat_0038

**Input - Natural Language Problem:**

某电子装配工厂需要安排一批工件的加工任务，目标是最小化所有工件全部完成时的最大完工时间（makespan），以便尽早完成整批订单的交付。工厂现有四台装配设备，分别记为 M1、M2、M3、M4。本次生产不涉及共用夹具，所有工序均不需要夹具。工厂实行连续生产，班次日历中没有任何不可用的时间段，各设备的可用时间窗也没有额外限制，即设备在计划期内均可正常使用。

共有五个工件需要加工，分别记为 J1、J2、J3、J4、J5。每个工件都有各自的释放时间，表示该工件最早可以开始第一道工序的时刻；所有工件均没有到期时间要求。每个工件包含若干道必须按给定顺序依次加工的工序，每道工序可以在若干台可选设备中选择一台进行加工，不同设备上的准备时间和加工时间可能不同。一道工序从开始到完成所占用的时间为该设备上的准备时间与加工时间之和。

工件 J1 的释放时间为 1。J1 共有三道工序。第一道工序 J1-O1 可在设备 M4 上加工，准备时间为 2、加工时间为 3；也可在设备 M1 上加工，准备时间为 0、加工时间为 3。第二道工序 J1-O2 只能在设备 M2 上加工，准备时间为 2、加工时长为 4。第三道工序 J1-O3 有三台可选设备：在 M2 上准备时间为 2、加工时间为 2；在 M4 上准备时间为 0、加工时间为 4；在 M1 上准备时间为 0、加工时间为 3。

工件 J2 的释放时间为 2。J2 共有四道工序。第一道工序 J2-O1 只能在设备 M1 上加工，准备时间为 1、加工时间为 5。第二道工序 J2-O2 可在设备 M1 上加工，准备时间为 3、加工时间为 2；也可在设备 M2 上加工，准备时间为 2、加工时间为 8。第三道工序 J2-O3 只能在设备 M1 上加工，准备时间为 3、加工时间为 2。第四道工序 J2-O4 只能在设备 M1 上加工，准备时间为 2、加工时间为 4。

工件 J3 的释放时间为 3。J3 共有两道工序。第一道工序 J3-O1 有三台可选设备：在 M1 上准备时间为 2、加工时间为 6；在 M4 上准备时间为 3、加工时间为 7；在 M3 上准备时间为 0、加工时间为 8。第二道工序 J3-O2 可在设备 M1 上加工，准备时间为 0、加工时间为 7；也可在设备 M2 上加工，准备时间为 1、加工时间为 7。

工件 J4 的释放时间为 0。J4 共有三道工序。第一道工序 J4-O1 只能在设备 M4 上加工，准备时间为 3、加工时间为 9。第二道工序 J4-O2 只能在设备 M2 上加工，准备时间为 3、加工时间为 5。第三道工序 J4-O3 可在设备 M2 上加工，准备时间为 2、加工时间为 4；也可在设备 M4 上加工，准备时间为 0、加工时间为 7。

工件 J5 的释放时间为 3。J5 共有两道工序。第一道工序 J5-O1 只能在设备 M4 上加工，准备时间为 3、加工时间为 4。第二道工序 J5-O2 只能在设备 M1 上加工，准备时间为 1、加工时间为 3。

在安排生产时需满足以下条件：每道工序必须且只能被分配到其可选设备中的一台设备上进行加工；每道工序的完成时刻等于其开始时刻加上所选设备上该工序的准备时间与加工时间之和；同一工件的各道工序必须严格按照给定顺序进行，后一道工序必须在前一道工序完成之后才能开始；每个工件的第一道加工步骤不得早于该工件的释放时间开始；同一台设备在同一时刻只能加工一道工序，即分配到同一设备上的任意两道工序在时间上不得重叠；最大完工时间必须不早于每个工件最后一道工序的完成时刻。工厂希望通过合理安排每道工序所选用的设备及其开始时间，使所有工件全部完成的最大完工时间尽可能小。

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
            "release": 1,
            "due": 15,
            "tasks": [
                {"name": "J1-O1", "alternatives": [(2, 3, 3), (0, 3, 0)], "fixture": None},
                {"name": "J1-O2", "alternatives": [(2, 4, 1)], "fixture": None},
                {"name": "J1-O3", "alternatives": [(2, 2, 1), (0, 4, 3), (0, 3, 0)], "fixture": None},
            ],
        },
        {
            "name": "J2",
            "release": 2,
            "due": 28,
            "tasks": [
                {"name": "J2-O1", "alternatives": [(1, 5, 0)], "fixture": None},
                {"name": "J2-O2", "alternatives": [(3, 2, 0), (2, 8, 1)], "fixture": None},
                {"name": "J2-O3", "alternatives": [(3, 2, 0)], "fixture": None},
                {"name": "J2-O4", "alternatives": [(2, 4, 0)], "fixture": None},
            ],
        },
        {
            "name": "J3",
            "release": 3,
            "due": 18,
            "tasks": [
                {"name": "J3-O1", "alternatives": [(2, 6, 0), (3, 7, 3), (0, 8, 2)], "fixture": None},
                {"name": "J3-O2", "alternatives": [(0, 7, 0), (1, 7, 1)], "fixture": None},
            ],
        },
        {
            "name": "J4",
            "release": 0,
            "due": 28,
            "tasks": [
                {"name": "J4-O1", "alternatives": [(3, 9, 3)], "fixture": None},
                {"name": "J4-O2", "alternatives": [(3, 5, 1)], "fixture": None},
                {"name": "J4-O3", "alternatives": [(2, 4, 1), (0, 7, 3)], "fixture": None},
            ],
        },
        {
            "name": "J5",
            "release": 3,
            "due": 14,
            "tasks": [
                {"name": "J5-O1", "alternatives": [(3, 4, 3)], "fixture": None},
                {"name": "J5-O2", "alternatives": [(1, 3, 0)], "fixture": None},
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
    machines = ["M1", "M2", "M3", "M4"]
    jobs = [
        {
            "name": "J1",
            "release": 1,
            "due": None,
            "tasks": [
                {"name": "J1-O1", "alternatives": [(2, 3, 3), (0, 3, 0)], "fixture": None},
                {"name": "J1-O2", "alternatives": [(2, 4, 1)], "fixture": None},
                {"name": "J1-O3", "alternatives": [(2, 2, 1), (0, 4, 3), (0, 3, 0)], "fixture": None},
            ],
        },
        {
            "name": "J2",
            "release": 2,
            "due": None,
            "tasks": [
                {"name": "J2-O1", "alternatives": [(1, 5, 0)], "fixture": None},
                {"name": "J2-O2", "alternatives": [(3, 2, 0), (2, 8, 1)], "fixture": None},
                {"name": "J2-O3", "alternatives": [(3, 2, 0)], "fixture": None},
                {"name": "J2-O4", "alternatives": [(2, 4, 0)], "fixture": None},
            ],
        },
        {
            "name": "J3",
            "release": 3,
            "due": None,
            "tasks": [
                {"name": "J3-O1", "alternatives": [(2, 6, 0), (3, 7, 3), (0, 8, 2)], "fixture": None},
                {"name": "J3-O2", "alternatives": [(0, 7, 0), (1, 7, 1)], "fixture": None},
            ],
        },
        {
            "name": "J4",
            "release": 0,
            "due": None,
            "tasks": [
                {"name": "J4-O1", "alternatives": [(3, 9, 3)], "fixture": None},
                {"name": "J4-O2", "alternatives": [(3, 5, 1)], "fixture": None},
                {"name": "J4-O3", "alternatives": [(2, 4, 1), (0, 7, 3)], "fixture": None},
            ],
        },
        {
            "name": "J5",
            "release": 3,
            "due": None,
            "tasks": [
                {"name": "J5-O1", "alternatives": [(3, 4, 3)], "fixture": None},
                {"name": "J5-O2", "alternatives": [(1, 3, 0)], "fixture": None},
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

原问题没有到期时间，目标是最小化 makespan。候选自行构造了到期时间（J1（到期时间 15）；J2（到期时间 28）；J3（到期时间 18）；J4（到期时间 28）；J5（到期时间 14）），并把目标改成了最小化总拖期。

### 修复方法

删除所有到期时间字段和拖期变量，将目标恢复为 makespan；对每个工件定义 `C_max >= 最后一道工序完工时间`，并最小化 `C_max`。 恢复数据后，重新构建 CP-SAT 模型并求解，确认 `Status: OPTIMAL` 且目标值符合原问题。

---

## 检查信息（非训练内容）

- **instance_id**: `fjsp_cpsat_0038`
- **fault_type**: `wrong_objective_tardiness`
- **fault_summary**: `Added due dates and replaced makespan minimization with total tardiness`
- **candidate_program_status**: `OPTIMAL`
- **candidate_objective_value**: `14`
- **correct_objective_value**: `30`
- **source_record_id**: `fjsp_cpsat_zh_0038`

**fault_details：**

```json
{
  "fault_type": "wrong_objective_tardiness",
  "original_objective": "makespan",
  "invented_due_dates": {
    "J1": 15,
    "J2": 28,
    "J3": 18,
    "J4": 28,
    "J5": 14
  }
}
```
