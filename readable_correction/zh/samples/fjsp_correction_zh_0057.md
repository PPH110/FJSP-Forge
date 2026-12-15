# fjsp_correction_zh_0057

> zh | ignore_shift_calendar | candidate=OPTIMAL | objective=total_tardiness:30 | instance=fjsp_cpsat_0029

**Input - Natural Language Problem:**

某生产部门需要在给定的设备与资源条件下安排一批工件的加工任务，目标是最小化所有工件的总拖期。该部门共有四台机器，分别为 M1、M2、M3、M4；另有一种共享夹具 F1，其可用数量为 2 套。共有五个工件 J1 至 J5，每个工件都有各自的释放时间和到期时间，并且必须按照给定的工序顺序依次加工，每道工序只能在其可选机器集合中选择一台机器完成，加工时长由该工序在该机器上的准备时间与加工时间共同构成。同一台机器在同一时刻只能加工一道工序，任何工序都不得与全局班次日历中的不可用时段重叠。对于使用共享夹具 F1 的工序，在任意时刻同时处于加工状态的这类工序数量不得超过 2 道。每个加工对象的拖期等于其最后一道工序的完工时间超过该工件到期时间的部分（若未超过则为 0），总拖期是所有工件拖期之和，优化目标即为使该总拖期最小。

各工件的具体数据如下。

工件 J1 的释放时间为 4，到期时间为 20，包含四道按顺序加工的工序。工序 J1-O1 可在机器 M4 上加工（准备时间 3，加工时间 5），也可在机器 M3 上加工（准备时间 1，加工时间 4），不使用夹具。工序 J1-O2 可在机器 M4 上加工（准备时间 0，加工时间 3），可在机器 M1 上加工（准备时间 0，加工时间 9），也可在机器 M2 上加工（准备时间 3，加工时间 7），不使用夹具。工序 J1-O3 只能在机器 M2 上加工（准备时间 0，加工时间 1），需要使用夹具 F1。工序 J1-O4 只能在机器 M2 上加工（准备时间 2，加工时间 4），不使用夹具。

工件 J2 的释放时间为 1，到期时间为 14，包含两道按顺序加工的工序。工序 J2-O1 可在机器 M4 上加工（准备时间 1，加工时间 6），也可在机器 M3 上加工（准备时间 3，加工时间 3），不使用夹具。工序 J2-O2 可在机器 M4 上加工（准备时间 1，加工时间 6），也可在机器 M3 上加工（准备时间 0，加工时间 7），不使用夹具。

工件 J3 的释放时间为 3，到期时间为 26，包含三道按顺序加工的工序。工序 J3-O1 可在机器 M1 上加工（准备时间 3，加工时间 4），也可在机器 M3 上加工（准备时间 1，加工时间 6），不使用夹具。工序 J3-O2 可在机器 M4 上加工（准备时间 2，加工时间 4），也可在机器 M3 上加工（准备时间 0，加工时间 6），不使用夹具。工序 J3-O3 只能在机器 M2 上加工（准备时间 0，加工时间 9），不使用夹具。

工件 J4 的释放时间为 2，到期时间为 19，包含三道按顺序加工的工序。工序 J4-O1 可在机器 M4 上加工（准备时间 3，加工时间 1），也可在机器 M3 上加工（准备时间 3，加工时间 3），不使用夹具。工序 J4-O2 可在机器 M3 上加工（准备时间 0，加工时间 5），也可在机器 M4 上加工（准备时间 3，加工时间 6），需要使用夹具 F1。工序 J4-O3 只能在机器 M2 上加工（准备时间 2，加工时间 3），需要使用夹具 F1。

工件 J5 的释放时间为 4，到期时间为 18，包含两道按顺序加工的工序。工序 J5-O1 只能在设备 M4 上加工（准备时间 3，加工时间 6），需要使用夹具 F1。工序 J5-O2 可在机器 M1 上加工（准备时间 3，加工时间 2），可在机器 M4 上加工（准备时间 1，加工时间 3），也可在机器 M3 上加工（准备时间 1，加工时间 3），不使用夹具。

此外，所有机器在班次日历中的两个全局不可用时段内均不能进行加工，这两个时段分别为从时刻 33 到时刻 34，以及从时刻 67 到时刻 68。除班次日历外，没有额外的设备可用时间窗限制。需要为每道工序选择一台候选机器并确定其开始时间，使得各工件内部工序顺序得到满足、每道工序的开始时间不早于其所属工件的释放时间、同一机器上的工序不重叠、任何工序不与上述全局不可用时段重叠、使用夹具 F1 的工序同时加工数量不超过 2，并在此基础上使所有工件的总拖期最小。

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
            "due": 20,
            "tasks": [
                {"name": "J1-O1", "alternatives": [(3, 5, 3), (1, 4, 2)], "fixture": None},
                {"name": "J1-O2", "alternatives": [(0, 3, 3), (0, 9, 0), (3, 7, 1)], "fixture": None},
                {"name": "J1-O3", "alternatives": [(0, 1, 1)], "fixture": "F1"},
                {"name": "J1-O4", "alternatives": [(2, 4, 1)], "fixture": None},
            ],
        },
        {
            "name": "J2",
            "release": 1,
            "due": 14,
            "tasks": [
                {"name": "J2-O1", "alternatives": [(1, 6, 3), (3, 3, 2)], "fixture": None},
                {"name": "J2-O2", "alternatives": [(1, 6, 3), (0, 7, 2)], "fixture": None},
            ],
        },
        {
            "name": "J3",
            "release": 3,
            "due": 26,
            "tasks": [
                {"name": "J3-O1", "alternatives": [(3, 4, 0), (1, 6, 2)], "fixture": None},
                {"name": "J3-O2", "alternatives": [(2, 4, 3), (0, 6, 2)], "fixture": None},
                {"name": "J3-O3", "alternatives": [(0, 9, 1)], "fixture": None},
            ],
        },
        {
            "name": "J4",
            "release": 2,
            "due": 19,
            "tasks": [
                {"name": "J4-O1", "alternatives": [(3, 1, 3), (3, 3, 2)], "fixture": None},
                {"name": "J4-O2", "alternatives": [(0, 5, 2), (3, 6, 3)], "fixture": "F1"},
                {"name": "J4-O3", "alternatives": [(2, 3, 1)], "fixture": "F1"},
            ],
        },
        {
            "name": "J5",
            "release": 4,
            "due": 18,
            "tasks": [
                {"name": "J5-O1", "alternatives": [(3, 6, 3)], "fixture": "F1"},
                {"name": "J5-O2", "alternatives": [(3, 2, 0), (1, 3, 3), (1, 3, 2)], "fixture": None},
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

6. **Shared fixture capacity.** For each fixture $f\in F$, at any point in time at most $Q_f$ operations with $f_{j,k}=f$ may be in process at the same time. When $Q_f=1$, this reduces to a no-overlap constraint.

7. **Tardiness.** For every job $j$:
$$
T_j\ge e_{j,|K_j|}-d_j,\qquad T_j\ge 0.
$$

The model is solved as a constraint programming problem with OR-Tools CP-SAT. Optional intervals represent machine alternatives, and `AddNoOverlap` enforces machine capacity. Fixed intervals represent global shift-calendar breaks. `AddCumulative` enforces fixture capacities greater than one, while `AddNoOverlap` handles capacity one. Operation precedence, setup-inclusive durations, release times, and the objective are encoded as linear constraints.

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
            "due": 20,
            "tasks": [
                {"name": "J1-O1", "alternatives": [(3, 5, 3), (1, 4, 2)], "fixture": None},
                {"name": "J1-O2", "alternatives": [(0, 3, 3), (0, 9, 0), (3, 7, 1)], "fixture": None},
                {"name": "J1-O3", "alternatives": [(0, 1, 1)], "fixture": "F1"},
                {"name": "J1-O4", "alternatives": [(2, 4, 1)], "fixture": None},
            ],
        },
        {
            "name": "J2",
            "release": 1,
            "due": 14,
            "tasks": [
                {"name": "J2-O1", "alternatives": [(1, 6, 3), (3, 3, 2)], "fixture": None},
                {"name": "J2-O2", "alternatives": [(1, 6, 3), (0, 7, 2)], "fixture": None},
            ],
        },
        {
            "name": "J3",
            "release": 3,
            "due": 26,
            "tasks": [
                {"name": "J3-O1", "alternatives": [(3, 4, 0), (1, 6, 2)], "fixture": None},
                {"name": "J3-O2", "alternatives": [(2, 4, 3), (0, 6, 2)], "fixture": None},
                {"name": "J3-O3", "alternatives": [(0, 9, 1)], "fixture": None},
            ],
        },
        {
            "name": "J4",
            "release": 2,
            "due": 19,
            "tasks": [
                {"name": "J4-O1", "alternatives": [(3, 1, 3), (3, 3, 2)], "fixture": None},
                {"name": "J4-O2", "alternatives": [(0, 5, 2), (3, 6, 3)], "fixture": "F1"},
                {"name": "J4-O3", "alternatives": [(2, 3, 1)], "fixture": "F1"},
            ],
        },
        {
            "name": "J5",
            "release": 4,
            "due": 18,
            "tasks": [
                {"name": "J5-O1", "alternatives": [(3, 6, 3)], "fixture": "F1"},
                {"name": "J5-O2", "alternatives": [(3, 2, 0), (1, 3, 3), (1, 3, 2)], "fixture": None},
            ],
        },
    ]
    fixtures = ["F1"]
    fixture_capacities = {"F1": 2}
    downtimes = {}
    shift_calendar = [[33, 34], [67, 68]]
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

候选忽略了全局班次日历。原问题中所有机器共享的班次间隔为：[33, 34), [67, 68)。

### 修复方法

恢复班次日历数据，为每个班次间隔创建固定长度区间并加入每一台机器的区间列表，再进行机器不重叠约束。 恢复数据后，重新构建 CP-SAT 模型并求解，确认 `Status: OPTIMAL` 且目标值符合原问题。

---

## 检查信息（非训练内容）

- **instance_id**: `fjsp_cpsat_0029`
- **fault_type**: `ignore_shift_calendar`
- **fault_summary**: `Ignored the global shift calendar`
- **candidate_program_status**: `OPTIMAL`
- **candidate_objective_value**: `24`
- **correct_objective_value**: `30`
- **source_record_id**: `fjsp_cpsat_zh_0029`

**fault_details：**

```json
{
  "fault_type": "ignore_shift_calendar",
  "shift_calendar": [
    [
      33,
      34
    ],
    [
      67,
      68
    ]
  ]
}
```
