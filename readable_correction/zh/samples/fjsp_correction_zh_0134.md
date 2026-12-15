# fjsp_correction_zh_0134

> zh | ignore_setup | candidate=OPTIMAL | objective=makespan:24 | instance=fjsp_cpsat_0067

**Input - Natural Language Problem:**

某注塑车间需要安排四个注塑工件（J1、J2、J3、J4）在多台注塑机（M1、M2、M3）上的生产加工，每个工件包含若干道按顺序执行的工序，每道工序只能选择指定的可选机器之一进行加工，并且加工前需要相应的准备时间。车间内还有一种共用夹具 F1，其可用数量为 1 套，某些工序在加工过程中需要占用该夹具，同一时刻最多只能有一套该夹具投入使用，即需要 F1 的工序之间不能同时进行。车间还设有一个所有机器均不可用的班次停机时段，时间为从第 49 时刻到第 50 时刻（不含第 50 时刻）。所有工件的释放时间均为 0，且均无到期时间要求。目标是最小化所有工件全部完成时的最大完工时间（makespan）。

各工件的具体工序及可选机器如下：

工件 J1（释放时间 0，无到期时间）：
- 工序 J1-O1：可选择机器 M3（准备时间 0，加工时间 6）或机器 M1（准备时间 2，加工时间 4）；不需要夹具。
- 工序 J1-O2：可选择机器 M2（准备时间 0，加工时间 8）、机器 M3（准备时间 1，加工时间 1）或机器 M1（准备时间 2，加工时间 6）；不需要夹具。

工件 J2（释放时间 0，无到期时间）：
- 工序 J2-O1：可选择机器 M3（准备时间 0，加工时间 7）或机器 M2（准备时间 2，加工时间 7）；不需要夹具。
- 工序 J2-O2：可选择机器 M3（准备时间 2，加工时间 6）、机器 M2（准备时间 2，加工时间 7）或机器 M1（准备时间 3，加工时间 1）；需要夹具 F1。
- 工序 J2-O3：可选择机器 M3（准备时间 2，加工时间 3）、机器 M1（准备时间 2，加工时间 1）或机器 M2（准备时间 1，加工时间 3）；需要夹具 F1。

工件 J3（释放时间 0，无到期时间）：
- 工序 J3-O1：可选择机器 M3（准备时间 3，加工时间 7）、机器 M2（准备时间 0，加工时间 5）或机器 M1（准备时间 3，加工时长 3）；不需要夹具。
- 工序 J3-O2：只能选择机器 M2（准备时间 3，加工时间 5）；需要夹具 F1。

工件 J4（释放时间 0，无到期时间）：
- 工序 J4-O1：可选择机器 M3（准备时间 3，加工时间 8）、机器 M1（准备时间 0，加工时间 1）或机器 M2（准备时间 0，加工时间 4）；不需要夹具。
- 工序 J4-O2：只能选择机器 M1（准备时间 1，加工时间 9）；不需要夹具。
- 工序 J4-O3：只能选择机器 M1（准备时间 3，加工时间 5）；不需要夹具。
- 工序 J4-O4：可选择机器 M3（准备时间 2，加工时间 1）、机器 M1（准备时间 2，加工时间 9）或机器 M2（准备时间 2，加工时间 2）；不需要夹具。

约束条件如下：每道工序必须且只能被分配到其候选机器中的一台；每道工序的完成时间等于其开始时间加上所选机器对应的准备时间与加工时间之和；同一工件的相邻工序之间必须满足先后顺序，即后一道工序的开始时间不得早于前一道工序的完成时间；每道工序的开始时间不得早于其所属工件的释放时间（本问题中所有释放时间均为 0）；同一台机器在同一时刻最多只能加工一道工序，任何工序的加工时段不得与班次停机时段 [49, 50) 重叠；对于共享夹具 F1，由于可用数量为 1，任意时刻最多只能有一道需要 F1 的工序处于加工过程中，即需要 F1 的工序之间不能有时间重叠；最大完工时间必须不小于每个工件最后一道工序的完成时间。需要在满足以上全部限制的前提下，确定各工序的机器分配与开始时间，使最大完工时间最小。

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

5. **Machine capacity and availability.** For each machine $m$, no two operations assigned to $m$ may overlap in time. No operation on any machine may overlap any interval in the global shift calendar $C$.

6. **Shared fixture capacity.** For each fixture $f\in F$, at any point in time at most $Q_f$ operations with $f_{j,k}=f$ may be in process at the same time. When $Q_f=1$, this reduces to a no-overlap constraint.

7. **Makespan.** For every job $j$:
$$
C_{\max}\ge e_{j,|K_j|}.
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
    machines = ["M1", "M2", "M3"]
    jobs = [
        {
            "name": "J1",
            "release": 0,
            "due": None,
            "tasks": [
                {"name": "J1-O1", "alternatives": [(0, 6, 2), (0, 4, 0)], "fixture": None},
                {"name": "J1-O2", "alternatives": [(0, 8, 1), (0, 1, 2), (0, 6, 0)], "fixture": None},
            ],
        },
        {
            "name": "J2",
            "release": 0,
            "due": None,
            "tasks": [
                {"name": "J2-O1", "alternatives": [(0, 7, 2), (0, 7, 1)], "fixture": None},
                {"name": "J2-O2", "alternatives": [(0, 6, 2), (0, 7, 1), (0, 1, 0)], "fixture": "F1"},
                {"name": "J2-O3", "alternatives": [(0, 3, 2), (0, 1, 0), (0, 3, 1)], "fixture": "F1"},
            ],
        },
        {
            "name": "J3",
            "release": 0,
            "due": None,
            "tasks": [
                {"name": "J3-O1", "alternatives": [(0, 7, 2), (0, 5, 1), (0, 3, 0)], "fixture": None},
                {"name": "J3-O2", "alternatives": [(0, 5, 1)], "fixture": "F1"},
            ],
        },
        {
            "name": "J4",
            "release": 0,
            "due": None,
            "tasks": [
                {"name": "J4-O1", "alternatives": [(0, 8, 2), (0, 1, 0), (0, 4, 1)], "fixture": None},
                {"name": "J4-O2", "alternatives": [(0, 9, 0)], "fixture": None},
                {"name": "J4-O3", "alternatives": [(0, 5, 0)], "fixture": None},
                {"name": "J4-O4", "alternatives": [(0, 1, 2), (0, 9, 0), (0, 2, 1)], "fixture": None},
            ],
        },
    ]
    fixtures = ["F1"]
    fixture_capacities = {"F1": 1}
    downtimes = {}
    shift_calendar = [[49, 50]]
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

5. **Machine capacity and availability.** For each machine $m$, no two operations assigned to $m$ may overlap in time. No operation on any machine may overlap any interval in the global shift calendar $C$.

6. **Shared fixture capacity.** For each fixture $f\in F$, at any point in time at most $Q_f$ operations with $f_{j,k}=f$ may be in process at the same time. When $Q_f=1$, this reduces to a no-overlap constraint.

7. **Makespan.** For every job $j$:
$$
C_{\max}\ge e_{j,|K_j|}.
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
    machines = ["M1", "M2", "M3"]
    jobs = [
        {
            "name": "J1",
            "release": 0,
            "due": None,
            "tasks": [
                {"name": "J1-O1", "alternatives": [(0, 6, 2), (2, 4, 0)], "fixture": None},
                {"name": "J1-O2", "alternatives": [(0, 8, 1), (1, 1, 2), (2, 6, 0)], "fixture": None},
            ],
        },
        {
            "name": "J2",
            "release": 0,
            "due": None,
            "tasks": [
                {"name": "J2-O1", "alternatives": [(0, 7, 2), (2, 7, 1)], "fixture": None},
                {"name": "J2-O2", "alternatives": [(2, 6, 2), (2, 7, 1), (3, 1, 0)], "fixture": "F1"},
                {"name": "J2-O3", "alternatives": [(2, 3, 2), (2, 1, 0), (1, 3, 1)], "fixture": "F1"},
            ],
        },
        {
            "name": "J3",
            "release": 0,
            "due": None,
            "tasks": [
                {"name": "J3-O1", "alternatives": [(3, 7, 2), (0, 5, 1), (3, 3, 0)], "fixture": None},
                {"name": "J3-O2", "alternatives": [(3, 5, 1)], "fixture": "F1"},
            ],
        },
        {
            "name": "J4",
            "release": 0,
            "due": None,
            "tasks": [
                {"name": "J4-O1", "alternatives": [(3, 8, 2), (0, 1, 0), (0, 4, 1)], "fixture": None},
                {"name": "J4-O2", "alternatives": [(1, 9, 0)], "fixture": None},
                {"name": "J4-O3", "alternatives": [(3, 5, 0)], "fixture": None},
                {"name": "J4-O4", "alternatives": [(2, 1, 2), (2, 9, 0), (2, 2, 1)], "fixture": None},
            ],
        },
    ]
    fixtures = ["F1"]
    fixture_capacities = {"F1": 1}
    downtimes = {}
    shift_calendar = [[49, 50]]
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

候选把所有准备时间都设成了 0。原问题中有 19 个正的准备时间（例如：J1-O1 在 M1 上的准备时间为 2；J1-O2 在 M3 上的准备时间为 1；J1-O2 在 M1 上的准备时间为 2；J2-O1 在 M2 上的准备时间为 2；J2-O2 在 M3 上的准备时间为 2）。

### 修复方法

恢复每道工序在每个可选机器上的 `setup` 值；工序占用机器的时长应为准备时间加加工时间，代码中的机器可选方案应写为 `(setup, processing, machine_id)`，并据此计算完工时间、工序先后关系和机器容量。 恢复数据后，重新构建 CP-SAT 模型并求解，确认 `Status: OPTIMAL` 且目标值符合原问题。

---

## 检查信息（非训练内容）

- **instance_id**: `fjsp_cpsat_0067`
- **fault_type**: `ignore_setup`
- **fault_summary**: `Set all setup times to zero`
- **candidate_program_status**: `OPTIMAL`
- **candidate_objective_value**: `17`
- **correct_objective_value**: `24`
- **source_record_id**: `fjsp_cpsat_zh_0067`

**fault_details：**

```json
{
  "fault_type": "ignore_setup",
  "positive_setup_examples": [
    {
      "operation": "J1-O1",
      "machine": "M1",
      "setup": 2
    },
    {
      "operation": "J1-O2",
      "machine": "M3",
      "setup": 1
    },
    {
      "operation": "J1-O2",
      "machine": "M1",
      "setup": 2
    },
    {
      "operation": "J2-O1",
      "machine": "M2",
      "setup": 2
    },
    {
      "operation": "J2-O2",
      "machine": "M3",
      "setup": 2
    }
  ],
  "positive_setup_count": 19
}
```
