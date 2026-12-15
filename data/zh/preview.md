# FJSP CP-SAT Training Example Preview (zh)

The dataset files are JSONL. This preview renders the first records as Markdown.

## fjsp_cpsat_zh_0001

### Prompt

```text
Input - Natural Language Problem:

某精密加工工厂需要为一批工件安排加工计划。工厂共有四台机器，分别为 M1、M2、M3、M4，所有机器在任何时刻最多只能加工一道工序，且不存在共享夹具的限制。需要加工的工件共有五个，分别为 J1、J2、J3、J4、J5，每个工件都有各自的释放时间，且均没有到期时间限制。每个工件包含若干道按顺序加工的工序，同一工件的各道工序必须按指定顺序依次进行，后一道工序必须在前一道工序完成后才能开始。每道工序只能在其可选机器集合中选择一台机器进行加工，不同机器对应的准备时间和加工时间各不相同，工序的完成时间等于其开始时间加上所选机器上的准备时间与加工时间之和。工件的第一道工序不得早于该工件的释放时间开始。

各工件的具体数据如下。工件 J1 的释放时间为 1：工序 J1-O1 可在机器 M2 上加工（准备时间 0，加工时间 1），也可在机器 M4 上加工（准备时间 3，加工时间 1）；工序 J1-O2 可在机器 M3 上加工（准备时间 1，加工时间 5），也可在机器 M4 上加工（准备时间 0，加工时间 8）；工序 J1-O3 可在机器 M2 上加工（准备时间 2，加工时间 7），也可在机器 M4 上加工（准备时间 2，加工时间 3），还可在机器 M1 上加工（准备时间 2，加工时间 4）。工件 J2 的释放时间为 3：工序 J2-O1 可在机器 M4 上加工（准备时间 2，加工时间 4），也可在机器 M3 上加工（准备时间 1，加工时间 9），还可在机器 M1 上加工（准备时间 2，加工时间 8）；工序 J2-O2 只能在机器 M3 上加工（准备时间 3，加工时间 3）。工件 J3 的释放时间为 2：工序 J3-O1 可在机器 M1 上加工（准备时间 3，加工时间 6），也可在机器 M4 上加工（准备时间 0，加工时间 1），还可在机器 M3 上加工（准备时间 0，加工时间 8）；工序 J3-O2 只能在机器 M2 上加工（准备时间 3，加工时间 5）；工序 J3-O3 可在机器 M4 上加工（准备时间 0，加工时间 4），也可在机器 M3 上加工（准备时间 2，加工时间 1），还可在机器 M2 上加工（准备时间 1，加工时间 8）；工序 J3-O4 只能在机器 M3 上加工（准备时间 2，加工时间 2）。工件 J4 的释放时间为 2：工序 J4-O1 只能在机器 M3 上加工（准备时间 0，加工时间 9）；工序 J4-O2 只能在机器 M2 上加工（准备时间 0，加工时间 1）；工序 J4-O3 可在机器 M4 上加工（准备时间 2，加工时间 1），也可在机器 M1 上加工（准备时间 1，加工时间 5），还可在机器 M2 上加工（准备时间 3，加工时间 4）；工序 J4-O4 只能在机器 M2 上加工（准备时间 3，加工时间 2）。工件 J5 的释放时间为 3：工序 J5-O1 可在机器 M2 上加工（准备时间 0，加工时间 1），也可在机器 M3 上加工（准备时间 1，加工时间 8），还可在机器 M1 上加工（准备时间 0，加工时间 7）；工序 J5-O2 只能在机器 M2 上加工（准备时间 2，加工时间 8）；工序 J5-O3 可在机器 M3 上加工（准备时间 2，加工时间 6），也可在机器 M1 上加工（准备时间 1，加工时间 6），还可在机器 M2 上加工（准备时间 0，加工时间 3）；工序 J5-O4 只能在机器 M3 上加工（准备时间 3，加工时间 3）。

在设备可用性方面，班次日历规定了所有机器均不可用的时间段，分别为时间区间 [42, 43) 和 [85, 86)，任何机器上的任何工序都不得与这些时段重叠。此外，机器 M2 还有一段设备自身不可用的时间窗，为时间区间 [6, 7)，分配到机器 M2 上的工序不得与该时段重叠。除上述停机时段外，各机器可正常使用。

优化目标是安排所有工件各道工序的加工机器与开始时间，在满足工序顺序、释放时间、机器容量以及各类不可用时段限制的前提下，使所有工件的最长完工时间（makespan），即最后一道工序完成的时间，尽可能小。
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

## fjsp_cpsat_zh_0002

### Prompt

```text
Input - Natural Language Problem:

某电子装配工厂需要安排四个工件（J1、J2、J3、J4）的生产作业计划。工厂共有三台机器（M1、M2、M3）可用，以及一种共享夹具F1，其可用数量为2套。所有机器在整个计划期内均可用，没有班次日历中的不可用时段，也没有设备可用时间窗限制。

每个工件由若干道按顺序执行的工序组成，每道工序必须选择一台可选机器进行加工，且加工时长包括该机器上的准备时间和加工时间。同一工件的各道工序必须按顺序依次进行，后一道工序必须在前一道工序完成后才能开始。每个工件有其释放时间，即第一道工序不得早于该释放时间开始。每个工件还有到期时间，若工件最后一道工序的完工时间超过其到期时间，则产生拖期，拖期量为超出部分；若未超过，则拖期为零。目标是安排所有工件的工序顺序和机器分配，使得所有工件的总拖期最小。

各工件的具体数据如下：

工件J1的释放时间为2，到期时间为33。J1包含四道工序：J1-O1可选机器M1（准备时间2、加工时间3）、M2（准备时间2、加工时间7）或M3（准备时间1、加工时间6），不需要夹具；J1-O2只能在机器M1上加工（准备时间3、加工时间9），不需要夹具；J1-O3只能在机器M2上加工（准备时间2、加工时间2），不需要夹具；J1-O4可选机器M1（准备时间2、加工时间6）或M2（准备时间3、加工时间8），不需要夹具。

工件J2的释放时间为4，到期时间为17。J2包含三道工序：J2-O1可选机器M2（准备时间2、加工时间6）或M3（准备时间3、加工时间1），需要使用共享夹具F1；J2-O2可选机器M1（准备时间0、加工时间3）或M3（准备时间2、加工时间2），不需要夹具；J2-O3可选机器M1（准备时间0、加工时间6）、M2（准备时间3、加工时间8）或M3（准备时间1、加工时间6），不需要夹具。

工件J3的释放时间为0，到期时间为16。J3包含四道工序：J3-O1可选机器M3（准备时间2、加工时长5）、M2（准备时间3、加工时间5）或M1（准备时间1、加工时间1），需要使用共享夹具F1；J3-O2可选机器M2（准备时间1、加工时间9）或M1（准备时间1、加工时间2），不需要夹具；J3-O3可选机器M3（准备时间0、加工时间5）、M1（准备时间3、加工时间4）或M2（准备时间2、加工时间7），不需要夹具；J3-O4可选机器M3（准备时间3、加工时间6）、M2（准备时间3、加工时间4）或M1（准备时间2、加工时间1），不需要夹具。

工件J4的释放时间为1，到期时间为17。J4包含四道工序：J4-O1可选机器M2（准备时间0、加工时间9）或M1（准备时间1、加工时间8），不需要夹具；J4-O2可选机器M2（准备时间2、加工时间6）或M3（准备时间0、加工时间2），不需要夹具；J4-O3候选机器M3（准备时间1、加工时间8）、M1（准备时间0、加工时间7）或M2（准备时间0、加工时间2），不需要夹具；J4-O4只能在机器M1上加工（准备时间0、加工时间2），不需要夹具。

在资源约束方面，每台机器在同一时刻最多只能加工一道工序，即分配到同一台机器上的任意两道工序在时间上不得重叠。对于共享夹具F1，由于共有2套可用，因此在任意时刻最多允许两道需要使用F1的工序同时处于加工状态；需要使用F1的工序为J2-O1和J3-O1。所有工序的加工时长均为其准备时间与加工时间之和，且准备时间包含在工序的起止时间之内。

最终目标是确定每道工序的机器选择以及各工序的开始时间，在满足上述所有工序顺序、释放时间、设备不重叠和夹具容量约束的前提下，最小化所有工件的总拖期，其中每个工件的拖期等于其最后一道工序的完工时间超过该工件到期时间的部分（若未超过则为零），总拖期为四个工件拖期之和。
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
