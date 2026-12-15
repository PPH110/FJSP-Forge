"""Bilingual problem statements and target text for FJSP records."""

from __future__ import annotations

from .modeling import build_python_code


INPUT_HEADER = "Input - Natural Language Problem:"
TARGET_HEADER = "Target - Mathematical Model and Program:"

CONTEXTS = [
    ("A flexible job shop", "某柔性作业车间"),
    ("A machining workshop", "某机加工车间"),
    ("A manufacturing cell", "某个制造单元"),
    ("A production department", "某个生产部门"),
    ("An automotive parts plant", "某汽车零部件工厂"),
    ("An electronics assembly plant", "某电子装配工厂"),
    ("An injection molding workshop", "某注塑车间"),
    ("A precision machining plant", "某精密加工工厂"),
]

OBJECTIVE_MAKESPAN = "makespan"
OBJECTIVE_TOTAL_TARDINESS = "total_tardiness"


def _objective(instance: dict) -> str:
    return instance.get("objective", OBJECTIVE_MAKESPAN)


def _is_tardiness(instance: dict) -> bool:
    return _objective(instance) == OBJECTIVE_TOTAL_TARDINESS


def _fixture_capacities(instance: dict) -> dict[str, int]:
    capacities = instance.get("fixture_capacities", {})
    return {
        fixture: int(capacities.get(fixture, 1))
        for fixture in instance.get("fixtures", [])
    }


def _setup_time(operation: dict, machine: str) -> int:
    return int(operation.get("setup", {}).get(machine, 0))


def _fixture_groups(instance: dict) -> dict[str, list[str]]:
    groups: dict[str, list[str]] = {}
    for job in instance["jobs"]:
        for operation in job["operations"]:
            if operation["fixture"] is not None:
                groups.setdefault(operation["fixture"], []).append(
                    operation["name"]
                )
    return groups


def build_question_body(instance: dict, language: str) -> str:
    if language == "en":
        return _build_question_en(instance)
    if language == "zh":
        return _build_question_zh(instance)
    raise ValueError(f"Unsupported language: {language}")


def _build_question_en(instance: dict) -> str:
    machines = instance["machines"]
    jobs = instance["jobs"]
    fixtures = instance.get("fixtures", [])
    fixtures_capacity = _fixture_capacities(instance)
    downtimes = instance.get("downtimes", {})
    shift_calendar = instance.get("shift_calendar", [])
    tardiness = _is_tardiness(instance)
    style = int(instance.get("question_style", {}).get("en", 0)) % 3

    context_lower = instance["context_en"]
    if context_lower:
        context_lower = context_lower[0].lower() + context_lower[1:]

    if style == 1:
        opening = (
            f"In {context_lower}, {len(jobs)} jobs must be scheduled on "
            f"{len(machines)} machines. Every job has a fixed sequence of "
            "operations. Each operation is assigned to one of its eligible "
            "machines; it requires a machine-dependent setup time followed by "
            "a machine-dependent processing time, and the machine is occupied "
            "during both. Each machine processes at most one operation at a "
            "time, operations cannot be paused, and each job cannot begin "
            "before its release time."
        )
    elif style == 2:
        opening = (
            f"Consider {context_lower} with {len(jobs)} jobs and "
            f"{len(machines)} machines. Each job has an ordered sequence of "
            "operations; each operation may be assigned to one of its eligible "
            "machines, where it requires a machine-dependent setup time "
            "followed by a machine-dependent processing time. Each machine can "
            "process at most one operation at a time, including setup and "
            "processing; operations cannot be interrupted, and no job can "
            "start before its release time."
        )
    else:
        opening = (
            f"{instance['context_en']} must schedule {len(jobs)} jobs on "
            f"{len(machines)} machines. Each job consists of a sequence of "
            "operations that must be processed in the given order. Each "
            "operation can be assigned to one of its eligible machines. On the "
            "selected machine, the operation first requires a machine-dependent "
            "setup time and then a machine-dependent processing time; the "
            "machine is occupied during both. A machine can process at most one "
            "operation at a time, operations cannot be interrupted, and a job "
            "cannot start before its release time."
        )

    lines = [opening]
    lines.append("")
    for job in jobs:
        due_text = f", due date {job['due']}" if tardiness else ""
        lines.append(
            f"- Job {job['name']} (release time {job['release']}{due_text}):"
        )
        for operation in job["operations"]:
            options = ", ".join(
                f"{machine} (setup {_setup_time(operation, machine)}, "
                f"processing {processing_time})"
                for machine, processing_time in operation["eligible"].items()
            )
            fixture_text = (
                f"; requires shared fixture {operation['fixture']}"
                if operation["fixture"] is not None
                else ""
            )
            lines.append(
                f"  - {operation['name']}: eligible machines "
                f"{options}{fixture_text}"
            )

    fixture_groups = _fixture_groups(instance)
    if fixture_groups:
        lines.append("")
        for fixture in fixtures:
            operation_names = ", ".join(fixture_groups.get(fixture, []))
            capacity = fixtures_capacity.get(fixture, 1)
            if capacity <= 1:
                capacity_text = (
                    f"which has capacity 1; only one operation requiring "
                    f"{fixture} can be processed at a time"
                )
            else:
                capacity_text = (
                    f"which has capacity {capacity} (i.e., {capacity} copies); "
                    f"at most {capacity} operations requiring {fixture} can be "
                    "processed at the same time"
                )
            lines.append(
                f"Shared fixture constraint: operations {operation_names} "
                f"require shared fixture {fixture}, {capacity_text}."
            )

    if downtimes:
        lines.append("")
        for machine in sorted(downtimes):
            windows = downtimes[machine]
            window_text = " and ".join(
                f"from time {start} to time {end}"
                for start, end in windows
            )
            lines.append(
                f"Machine availability calendar: machine {machine} is "
                f"unavailable {window_text}. No operation can be processed on "
                f"{machine} during these intervals."
            )

    if shift_calendar:
        lines.append("")
        window_text = " and ".join(
            f"from time {start} to time {end}"
            for start, end in shift_calendar
        )
        lines.append(
            "Shift calendar: all machines are unavailable "
            f"{window_text}. No operation can be processed during these shift "
            "breaks."
        )

    if tardiness:
        if style == 1:
            closing = (
                "Choose one eligible machine and a start time for every "
                "operation to minimize the total tardiness, where each job's "
                "tardiness is the amount by which its completion time exceeds "
                "its due date (or zero if it is on time). Report one optimal "
                "schedule and its total tardiness."
            )
        elif style == 2:
            closing = (
                "Find a machine assignment and start times for all operations "
                "that satisfy the constraints and minimize the sum of job "
                "tardiness values, where a job's tardiness is max(0, its "
                "completion time minus its due date). Report one optimal "
                "schedule and its total tardiness."
            )
        else:
            closing = (
                "Determine the machine assignment, the start time of every "
                "operation, and the tardiness of every job so that all "
                "constraints are satisfied and the total tardiness, defined as "
                "the sum over jobs of the positive part of (completion time - "
                "due date), is minimized. Provide one optimal schedule and its "
                "total tardiness."
            )
    else:
        if style == 1:
            closing = (
                "Choose one eligible machine and a start time for every "
                "operation to minimize the makespan (the completion time of "
                "the last operation). Report one optimal schedule and its "
                "makespan."
            )
        elif style == 2:
            closing = (
                "Find a machine assignment and a start time for every operation "
                "that satisfy all constraints and minimize the overall "
                "makespan. Report one optimal schedule and its makespan."
            )
        else:
            closing = (
                "Determine the machine assignment and the start time of every "
                "operation so that all constraints are satisfied and the "
                "makespan (the completion time of the last operation) is "
                "minimized. Provide one optimal schedule and its makespan."
            )
    lines.extend(["", closing])
    return "\n".join(lines)


def _build_question_zh(instance: dict) -> str:
    machines = instance["machines"]
    jobs = instance["jobs"]
    fixtures = instance.get("fixtures", [])
    fixtures_capacity = _fixture_capacities(instance)
    downtimes = instance.get("downtimes", {})
    shift_calendar = instance.get("shift_calendar", [])
    tardiness = _is_tardiness(instance)
    style = int(instance.get("question_style", {}).get("zh", 0)) % 3

    if style == 1:
        opening = (
            f"现有 {len(jobs)} 个工件需要安排在{instance['context_zh']}的 "
            f"{len(machines)} 台机器上加工。每个工件由若干道必须按给定顺序"
            "执行的工序组成；每道工序可以分配到它的可选机器之一，所选机器上"
            "的准备时间和加工时间均取决于机器，工序一旦开始不能被中断。"
            "每台机器同一时间最多加工一道工序，准备和加工期间均占用机器；"
            "并且工件不能早于其释放时间开始。"
        )
    elif style == 2:
        opening = (
            f"考虑{instance['context_zh']}的排程问题：需要安排 {len(jobs)} 个"
            f"工件在 {len(machines)} 台机器上加工。每个工件包含按给定顺序"
            "执行的工序，每道工序可在其可选机器中任选一台加工；所选机器上的"
            "准备时间和加工时间都由机器决定，工序执行期间不能被中断。每台"
            "机器同一时间最多加工一道工序，且准备和加工期间均占用机器；"
            "工件也不能早于其释放时间开始。"
        )
    else:
        opening = (
            f"{instance['context_zh']}需要安排 {len(jobs)} 个工件在 "
            f"{len(machines)} 台机器上加工。每个工件包含若干道必须按给定顺序"
            "执行的工序。每道工序可以分配到它的可选机器之一；在所选机器上，"
            "工序先占用机器完成与机器相关的准备时间，再进行与机器相关的加工"
            "时间。准备和加工期间机器均被占用，且工序不能被中断。每台机器"
            "同一时间最多加工一道工序，并且工件不能早于其释放时间开始。"
        )

    lines = [opening]
    lines.append("")
    for job in jobs:
        due_text = f"，到期时间 {job['due']}" if tardiness else ""
        lines.append(
            f"- 工件 {job['name']}（释放时间 {job['release']}{due_text}）："
        )
        for operation in job["operations"]:
            options = "、".join(
                f"{machine}（准备时间 {_setup_time(operation, machine)}，"
                f"加工时间 {processing_time}）"
                for machine, processing_time in operation["eligible"].items()
            )
            fixture_text = (
                f"；需要共享夹具 {operation['fixture']}"
                if operation["fixture"] is not None
                else ""
            )
            lines.append(
                f"  - {operation['name']}：可选机器 {options}{fixture_text}"
            )

    fixture_groups = _fixture_groups(instance)
    if fixture_groups:
        lines.append("")
        for fixture in fixtures:
            operation_names = "、".join(fixture_groups.get(fixture, []))
            capacity = fixtures_capacity.get(fixture, 1)
            lines.append(
                f"共享夹具约束：工序 {operation_names} 需要使用共享夹具 "
                f"{fixture}，该夹具有 {capacity} 份。同一时间最多可有 "
                f"{capacity} 道需要 {fixture} 的工序同时加工。"
            )

    if downtimes:
        lines.append("")
        for machine in sorted(downtimes):
            windows = downtimes[machine]
            window_text = "、".join(
                f"从时间 {start} 到时间 {end}" for start, end in windows
            )
            lines.append(
                f"设备可用日历：机器 {machine} 在以下时间段不可用："
                f"{window_text}。在这些时间段内，{machine} 不能加工任何工序。"
            )

    if shift_calendar:
        lines.append("")
        window_text = "、".join(
            f"从时间 {start} 到时间 {end}" for start, end in shift_calendar
        )
        lines.append(
            f"班次日历：所有机器在以下时间段不可用：{window_text}。"
            "在这些班次间隔内，任何机器都不能加工工序。"
        )

    if tardiness:
        if style == 1:
            closing = (
                "请为每道工序选择一台可选机器并确定其开始时间，使总拖期最小；"
                "每道工件的拖期等于其完工时间晚于到期时间的部分。请给出一个"
                "最优排程及其总拖期。"
            )
        elif style == 2:
            closing = (
                "请找出满足全部约束的机器分配方案及各工序的开始时间，使整体"
                "总拖期最小，其中每道工件的拖期按完工时间超过到期时间的部分"
                "计算。请报告一个最优排程和对应的总拖期。"
            )
        else:
            closing = (
                "请确定每道工序的机器分配和开始时间，在满足全部约束的前提下"
                "最小化总拖期，其中每道工件的拖期等于其最后一道工序的完工"
                "时间超过到期时间的部分（不小于 0）。请给出一个最优排程及其"
                "总拖期。"
            )
    else:
        if style == 1:
            closing = (
                "请为每道工序选择一台可选机器并确定其开始时间，使最大完工时间"
                "（makespan）最小，并给出一个最优排程及其 makespan。"
            )
        elif style == 2:
            closing = (
                "请找出满足全部约束的机器分配方案及各工序的开始时间，使整体"
                "最大完工时间最小，并报告一个最优排程和对应的 makespan。"
            )
        else:
            closing = (
                "请确定每道工序的机器分配和开始时间，在满足全部约束的前提下"
                "最小化最大完工时间（makespan），并给出一个最优排程及其 "
                "makespan。"
            )
    lines.extend(["", closing])
    return "\n".join(lines)


def build_instance_data_text(instance: dict, language: str) -> str:
    """Structured instance data used as the OptMATH prompt's lp_data block."""
    machines = instance["machines"]
    jobs = instance["jobs"]
    fixtures = instance.get("fixtures", [])
    fixtures_capacity = _fixture_capacities(instance)
    downtimes = instance.get("downtimes", {})
    shift_calendar = instance.get("shift_calendar", [])
    tardiness = _is_tardiness(instance)

    if language == "en":
        fixture_text = (
            ", ".join(
                f"{fixture} (capacity {fixtures_capacity.get(fixture, 1)})"
                for fixture in fixtures
            )
            if fixtures
            else "None"
        )
        lines = [
            "machines: " + ", ".join(machines),
            "shared fixtures: " + fixture_text,
            "jobs (release time, due date, and ordered operations):",
        ]
        for job in jobs:
            due_text = (
                f"due date={job['due']}" if tardiness else "due date=None"
            )
            lines.append(
                f"- {job['name']} (release time={job['release']}, {due_text}):"
            )
            for operation in job["operations"]:
                options = ", ".join(
                    f"{machine} (setup={_setup_time(operation, machine)}, "
                    f"processing={processing_time})"
                    for machine, processing_time in operation["eligible"].items()
                )
                fixture_value = operation["fixture"] or "None"
                lines.append(
                    f"  - {operation['name']}: eligible machines {options}; "
                    f"fixture={fixture_value}"
                )
        if shift_calendar:
            windows = ", ".join(
                f"[{start}, {end})" for start, end in shift_calendar
            )
            lines.append("shift calendar (global machine-unavailable intervals): " + windows)
        else:
            lines.append("shift calendar (global machine-unavailable intervals): None")
        if downtimes:
            windows = "; ".join(
                f"{machine}: "
                + ", ".join(f"[{start}, {end})" for start, end in windows_list)
                for machine, windows_list in downtimes.items()
            )
            lines.append("machine availability windows: " + windows)
        else:
            lines.append("machine availability windows: None")
        if tardiness:
            lines.append(
                "objective: minimize total tardiness, sum_j max(0, C_j - d_j), "
                "where C_j is the completion time of the last operation of job "
                "j and d_j is its due date"
            )
        else:
            lines.append("objective: minimize makespan (C_max)")
        return "\n".join(lines)

    if language == "zh":
        fixture_text = (
            "、".join(
                f"{fixture}（数量 {fixtures_capacity.get(fixture, 1)}）"
                for fixture in fixtures
            )
            if fixtures
            else "无"
        )
        lines = [
            "机器：" + "、".join(machines),
            "共享夹具：" + fixture_text,
            "工件（释放时间、到期时间及按顺序排列的工序）：",
        ]
        for job in jobs:
            due_text = (
                f"到期时间={job['due']}" if tardiness else "到期时间=无"
            )
            lines.append(
                f"- {job['name']}（释放时间={job['release']}，{due_text}）："
            )
            for operation in job["operations"]:
                options = "、".join(
                    f"{machine}（准备时间={_setup_time(operation, machine)}，"
                    f"加工时间={processing_time}）"
                    for machine, processing_time in operation["eligible"].items()
                )
                fixture_value = operation["fixture"] or "无"
                lines.append(
                    f"  - {operation['name']}：可选机器 {options}；"
                    f"夹具={fixture_value}"
                )
        if shift_calendar:
            windows = "、".join(
                f"[{start}, {end})" for start, end in shift_calendar
            )
            lines.append("班次日历（所有机器不可用的时间段）：" + windows)
        else:
            lines.append("班次日历（所有机器不可用的时间段）：无")
        if downtimes:
            windows = "；".join(
                f"{machine}: "
                + "、".join(f"[{start}, {end})" for start, end in windows_list)
                for machine, windows_list in downtimes.items()
            )
            lines.append("设备可用时间窗：" + windows)
        else:
            lines.append("设备可用时间窗：无")
        if tardiness:
            lines.append(
                "目标：最小化总拖期，即 sum_j max(0, C_j - d_j)，其中 C_j 是"
                "工件 j 最后一道工序的完工时间，d_j 是其到期时间"
            )
        else:
            lines.append("目标：最小化最大完工时间（makespan）")
        return "\n".join(lines)

    raise ValueError(f"Unsupported language: {language}")


def build_mathematical_model(instance: dict) -> str:
    fixtures = instance.get("fixtures", [])
    fixtures_capacity = _fixture_capacities(instance)
    downtimes = instance.get("downtimes", {})
    shift_calendar = instance.get("shift_calendar", [])
    tardiness = _is_tardiness(instance)

    lines = [
        "## Mathematical Model:",
        "",
        "### Sets and Parameters",
        r"- \(J\): set of jobs, indexed by \(j\).",
        r"- \(K_j\): ordered set of operations of job \(j\), indexed by \(k\).",
        r"- \(M\): set of machines, indexed by \(m\).",
        r"- \(M_{j,k}\subseteq M\): set of eligible machines for operation \((j,k)\).",
        r"- \(p_{j,k,m}\in\mathbb{Z}_{>0}\): processing time of operation \((j,k)\) on eligible machine \(m\).",
        r"- \(q_{j,k,m}\in\mathbb{Z}_{\ge 0}\): setup time of operation \((j,k)\) on eligible machine \(m\).",
        r"- \(r_j\in\mathbb{Z}_{\ge 0}\): release time of job \(j\).",
    ]
    if fixtures:
        lines.extend(
            [
                r"- \(F\): set of shared fixtures, indexed by \(f\).",
                r"- \(f_{j,k}\in F\cup\{\varnothing\}\): shared fixture required by operation \((j,k)\), or \(\varnothing\) if none.",
                r"- \(Q_f\in\mathbb{Z}_{>0}\): number of copies of fixture \(f\).",
            ]
        )
    if tardiness:
        lines.append(
            r"- \(d_j\in\mathbb{Z}_{\ge 0}\): due date of job \(j\)."
        )
    if downtimes:
        lines.append(
            r"- \(D_m\): set of machine-unavailable intervals \([a,b)\) for machine \(m\)."
        )
    if shift_calendar:
        lines.append(
            r"- \(C\): set of global shift-calendar intervals \([a,b)\) during which all machines are unavailable."
        )

    lines.extend(
        [
            "",
            "### Decision Variables",
            r"- \(x_{j,k,m}\in\{0,1\}\): 1 if operation \((j,k)\) is assigned to machine \(m\), 0 otherwise; defined for \(m\in M_{j,k}\).",
            r"- \(s_{j,k}\ge 0\): start time of operation \((j,k)\) (including its setup).",
            r"- \(e_{j,k}\ge 0\): completion time of operation \((j,k)\).",
        ]
    )
    if tardiness:
        lines.append(
            r"- \(T_j\ge 0\): tardiness of job \(j\)."
        )
    else:
        lines.append(
            r"- \(C_{\max}\ge 0\): makespan."
        )

    lines.extend(
        [
            "",
            "### Objective and Constraints",
            "",
            r"\[",
            r"\min \sum_{j\in J} T_j" if tardiness else r"\min C_{\max}",
            r"\]",
            "",
            "subject to:",
            "",
        ]
    )

    constraint_no = 1

    lines.extend(
        [
            f"{constraint_no}. **Assignment.** For every \\(j\\in J\\), \\(k\\in K_j\\):",
            r"\[",
            r"\sum_{m\in M_{j,k}} x_{j,k,m}=1.",
            r"\]",
            "",
        ]
    )
    constraint_no += 1

    lines.extend(
        [
            f"{constraint_no}. **Completion time.** For every \\(j\\in J\\), \\(k\\in K_j\\):",
            r"\[",
            r"e_{j,k}=s_{j,k}+\sum_{m\in M_{j,k}} (p_{j,k,m}+q_{j,k,m})x_{j,k,m}.",
            r"\]",
            "",
        ]
    )
    constraint_no += 1

    lines.extend(
        [
            f"{constraint_no}. **Operation precedence.** For every job \\(j\\) and consecutive operations \\(k,k+1\\in K_j\\):",
            r"\[",
            r"s_{j,k+1}\ge e_{j,k}.",
            r"\]",
            "",
        ]
    )
    constraint_no += 1

    lines.extend(
        [
            f"{constraint_no}. **Release time.** For every job \\(j\\):",
            r"\[",
            r"s_{j,1}\ge r_j.",
            r"\]",
            "",
        ]
    )
    constraint_no += 1

    machine_text = (
        r"For each machine \(m\), no two operations assigned to \(m\) may overlap in time."
    )
    if downtimes:
        machine_text += r" No operation assigned to \(m\) may overlap any interval in \(D_m\)."
    if shift_calendar:
        machine_text += r" No operation on any machine may overlap any interval in the global shift calendar \(C\)."
    lines.extend(
        [
            f"{constraint_no}. **Machine capacity and availability.** {machine_text}",
            "",
        ]
    )
    constraint_no += 1

    if fixtures:
        lines.extend(
            [
                f"{constraint_no}. **Shared fixture capacity.** For each fixture "
                r"\(f\in F\), at any point in time at most \(Q_f\) operations "
                r"with \(f_{j,k}=f\) may be in process at the same time. When "
                r"\(Q_f=1\), this reduces to a no-overlap constraint.",
                "",
            ]
        )
        constraint_no += 1

    if tardiness:
        lines.extend(
            [
                f"{constraint_no}. **Tardiness.** For every job \\(j\\):",
                r"\[",
                r"T_j\ge e_{j,|K_j|}-d_j,\qquad T_j\ge 0.",
                r"\]",
                "",
            ]
        )
        constraint_no += 1
    else:
        lines.extend(
            [
                f"{constraint_no}. **Makespan.** For every job \\(j\\):",
                r"\[",
                r"C_{\max}\ge e_{j,|K_j|}.",
                r"\]",
                "",
            ]
        )
        constraint_no += 1

    encoding_parts = [
        "The model is solved as a constraint programming problem with "
        "OR-Tools CP-SAT.",
        "Optional intervals represent machine alternatives, and "
        "`AddNoOverlap` enforces machine capacity.",
    ]
    if downtimes or shift_calendar:
        unavailable_features = []
        if downtimes:
            unavailable_features.append("machine-availability windows")
        if shift_calendar:
            unavailable_features.append("global shift-calendar breaks")
        encoding_parts.append(
            "Fixed intervals represent "
            + " and ".join(unavailable_features)
            + "."
        )
    if fixtures:
        encoding_parts.append(
            "`AddCumulative` enforces fixture capacities greater than one, "
            "while `AddNoOverlap` handles capacity one."
        )
    encoding_parts.append(
        "Operation precedence, setup-inclusive durations, release times, "
        "and the objective are encoded as linear constraints."
    )
    lines.extend([" ".join(encoding_parts)])
    return "\n".join(lines)


def build_target_completion(instance: dict) -> str:
    return (
        f"{TARGET_HEADER}\n\n"
        f"{build_mathematical_model(instance)}\n\n"
        "## Program using CP-SAT solver:\n"
        f"```python\n{build_python_code(instance)}\n```"
    )


def build_prompt(question: str) -> str:
    return f"{INPUT_HEADER}\n\n{question}"


def build_scenario(instance: dict, language: str) -> str:
    if language == "zh":
        return instance["context_zh"]
    return instance["context_en"]
