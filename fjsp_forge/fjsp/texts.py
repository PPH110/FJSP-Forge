"""Bilingual FJSP inputs and mathematical models, independent of the task suffix."""

from __future__ import annotations

import json

from .schema import pause_policy


CONTEXTS = (
    ("A flexible job shop", "某柔性作业车间"),
    ("A machining workshop", "某机加工车间"),
    ("A manufacturing cell", "某制造单元"),
    ("A production department", "某生产部门"),
    ("An automotive parts plant", "某汽车零部件工厂"),
    ("An electronics assembly plant", "某电子装配工厂"),
    ("An injection molding workshop", "某注塑车间"),
    ("A precision machining plant", "某精密加工工厂"),
    ("A pump assembly workshop", "某水泵装配车间"),
    ("A tooling workshop", "某工装制造车间"),
    ("A motor factory", "某电机工厂"),
    ("A sheet metal workshop", "某钣金车间"),
)
STYLE_COUNT = 6
_UNITS = {"second": ("seconds", "秒"), "minute": ("minutes", "分钟"), "hour": ("hours", "小时")}


def _settings(instance: dict, language: str) -> tuple[bool, str, bool]:
    if language not in ("en", "zh"):
        raise ValueError(f"Unsupported language: {language}")
    unit = instance.get("time_unit", "minute")
    if unit not in _UNITS:
        raise ValueError(f"Unsupported time unit: {unit}")
    objective = instance.get("objective", "makespan")
    if objective not in ("makespan", "total_tardiness"):
        raise ValueError(f"Unsupported objective: {objective}")
    if objective == "total_tardiness" and any(j.get("due") is None for j in instance["jobs"]):
        raise ValueError("Total tardiness requires a due date for every job")
    zh = language == "zh"
    return zh, _UNITS[unit][int(zh)], objective == "total_tardiness"


def question_style(instance: dict, language: str) -> int:
    """Select a stable style without changing the caller's instance or RNG."""
    styles = instance.get("question_style", 0)
    style = styles.get(language, 0) if isinstance(styles, dict) else styles
    if type(style) is not int or not 0 <= style < STYLE_COUNT:
        raise ValueError(f"Expected a question style from 0 to {STYLE_COUNT - 1}")
    return style


def build_scenario(instance: dict, language: str) -> str:
    if language not in ("en", "zh"):
        raise ValueError(f"Unsupported language: {language}")
    return instance.get(f"context_{language}") or CONTEXTS[0][int(language == "zh")]


def _intro(scene: str, count: int, zh: bool, style: int) -> str:
    if zh:
        return (
            f"{scene}有 {count} 个工件待加工。",
            f"{scene}的生产看板列出了 {count} 个工件，工时见下表。",
            f"{scene}这批有 {count} 个工件，车间刚把工艺路线核对完。",
            f"排班交接记录：{scene}，待排工件共 {count} 个。",
            f"{scene}正在安排下一批生产。计划员已核对物料清单，本批共 {count} 个工件。",
            f"{scene}要为 {count} 个工件排产，工艺部门已整理各道工序的备选方案。",
        )[style]
    jobs = f"{count} job" + ("s" if count != 1 else "")
    return (
        f"{scene} has {jobs} awaiting processing.",
        f"{scene} lists {jobs} on its production board. The table gives the operation times.",
        f"{scene} just checked its routing sheets. We have {jobs} in this batch.",
        f"Shift handover: {scene} has {jobs} to schedule.",
        f"{scene} is planning the next batch. The planner checked the bill of materials for {jobs}.",
        f"{scene} needs a production plan for {jobs}. Engineering has listed the alternatives for each operation.",
    )[style]


def _windows(values: list, zh: bool) -> str:
    return ("、" if zh else ", ").join(f"[{start}, {end})" for start, end in values)


def question_facts(instance: dict, language: str, style: int) -> dict[str, str]:
    """Render one self-contained line per keyed fact, in presentation order.

    Each route is explicit, so sorting the operation lines cannot silently change
    precedence. Keys are internal to the verifier and never appear in the prompt.
    """
    zh, unit, tardiness = _settings(instance, language)
    jobs = instance["jobs"]
    scene = build_scenario(instance, language)
    machines = ("、" if zh else ", ").join(instance["machines"])
    setup = {"scene": _intro(scene, len(jobs), zh, style)}
    setup["resources"] = (
        f"机器：{machines}。时间单位为{unit}，从 0 起按整数计时。" if zh else
        f"Machines: {machines}. Time is measured in integer {unit} starting at 0."
    )
    policy = pause_policy(instance)
    if policy != "non_interruptible":
        setup["rules"] = (
            "工件到释放时间后才能开工。按路线逐道执行，前一道完工后才能开始下一道。每道工序只选一台机器，先准备再加工。准备与加工时长均为净工时。" if zh else
            "Each job must wait for release. Follow its route in order, finishing each operation before starting the next. Select one machine per operation, with setup before processing. Both durations are net working times."
        )
        setup["pauses"] = (
            "全车间休息与本机停机时段取并集，重叠部分只算一次。准备或加工遇到停工须暂停，保留已完成的进度；恢复时仍使用原机器，无需重复准备。" if zh else
            "Combine shop-wide breaks and this machine's outages, counting overlaps only once. Suspend setup or processing during closures, preserve completed work and resume on the same machine without repeating setup."
        )
        if policy == "calendar_only":
            setup["policy"] = (
                "只允许因上述时段暂停。机器恢复可用后立即继续，工序结束前不得插入其他工序。" if zh else
                "Only these closures may interrupt work. Resume immediately when the machine becomes available. No other operation may intervene."
            )
        else:
            setup["policy"] = (
                "还允许主动暂停，其间其他工序可使用机器，但同一时刻只能做一道工序。排程用 segments 列出每道工序实际准备和加工的工作片段，含起点、不含终点。" if zh else
                "Voluntary pauses are also allowed. Other operations may use the machine in a gap, but only one can work at a time. In the schedule, list each operation's actual setup and processing periods in segments as half-open intervals."
            )
    elif style == 2:
        setup["rules"] = (
            "工件没到释放时间就不能开工。按路线逐道做，上一道做完才能开始下一道。每道工序只选一台可选机器，先准备再加工，中间不能停，也不能让别的工序占用这台机器。" if zh else
            "A job has to wait for its release time. Follow its route, finishing each operation before starting the next. Pick exactly one eligible machine per operation. Setup and processing run back to back, without interruption or sharing the machine with another operation."
        )
    else:
        setup["rules"] = (
            "工件不得早于释放时间开工，须按路线依次执行，前一道工序完成后才能开始下一道。每道工序只选一台可选机器，先准备再加工，全程不可中断且独占该机器。" if zh else
            "A job cannot start before its release time. Follow each route in sequence; the next operation can start only after the previous one finishes. Each operation uses exactly one eligible machine exclusively throughout setup followed by processing, without interruption."
        )
    if tardiness:
        objective = (
            "目标：最小化总拖期。每个工件的拖期是其最后一道工序完工时间超过交期的部分，提前完工按 0 计。" if zh else
            "Objective: minimize total tardiness. Each job contributes the excess of its last completion time over its due date, or 0 if it finishes early."
        )
    else:
        objective = (
            "目标：最小化全部工件的最大完工时间。" if zh else
            "Objective: minimize the makespan, the latest completion time among all jobs."
        )
    timing, operations, calendar = {}, {}, {}
    if style == 1:
        operations["table:head"] = (
            "| 工件 | 工序 | 可选机器（准备时间 / 加工时间） | 所需夹具 |" if zh else
            "| Job | Operation | Eligible machines (setup time / processing time) | Required fixture |"
        )
        operations["table:rule"] = "| --- | --- | --- | --- |"
    for job in jobs:
        name = job["name"]
        route = " → ".join(op["name"] for op in job["operations"])
        times = [f"释放时间 {job['release']}" if zh else f"release time {job['release']}"]
        if job.get("due") is not None:
            times.append(f"交期 {job['due']}（允许超期）" if zh else f"due date {job['due']} (soft)")
        if job.get("deadline") is not None:
            times.append(f"硬截止时间 {job['deadline']}（必须在此时或之前完工）" if zh else
                         f"hard deadline {job['deadline']} (must finish by this time)")
        details = ("，" if zh else ", ").join(times)
        timing[f"job:{name}"] = (f"工件 {name}：{details}；路线 {route}。" if zh else
                                 f"Job {name}: {details}; route {route}.")
        for op in job["operations"]:
            key = f"operation:{op['name']}"
            choices = [(m, op.get("setup", {}).get(m, 0), p) for m, p in op["eligible"].items()]
            fixture = op.get("fixture")
            if style == 1:
                options = "; ".join(f"{m}: {q} / {p}" for m, q, p in choices)
                operations[key] = f"| {name} | {op['name']} | {options} | {fixture or ('无' if zh else 'none')} |"
            elif zh:
                options = "、".join(f"{m}（准备 {q}，加工 {p}）" for m, q, p in choices)
                extra = f"；需要夹具 {fixture}" if fixture else ""
                operations[key] = f"- 工序 {op['name']} 的可选机器：{options}{extra}。"
            else:
                options = ", ".join(f"{m} (setup {q}, processing {p})" for m, q, p in choices)
                extra = f"; requires fixture {fixture}" if fixture else ""
                operations[key] = f"- Operation {op['name']}: eligible machines: {options}{extra}."
    if instance.get("fixtures"):
        calendar["fixtures"] = (
            "标明夹具的工序从准备开始到加工结束一直占用相应夹具一份；没有标明的不占用夹具。" if zh else
            "An operation with a listed fixture holds one copy from the start of setup through the end of processing. Other operations need no fixture."
        )
        if policy != "non_interruptible":
            calendar["fixtures"] += ("暂停时仍占用夹具。" if zh else " A held fixture remains reserved during pauses.")
        for fixture in instance["fixtures"]:
            capacity = instance.get("fixture_capacities", {}).get(fixture, 1)
            calendar[f"fixture:{fixture}"] = (f"夹具 {fixture} 的容量为 {capacity} 份。" if zh else
                                             f"Fixture {fixture} has capacity {capacity}.")
    if any(instance.get("downtimes", {}).values()) or instance.get("shift_calendar"):
        calendar["unavailable"] = (
            "不可用时段含起点、不含终点；停机或休息期间禁止准备和加工。" if zh else
            "Unavailable intervals include the start but exclude the end. Neither setup nor processing is allowed during downtime or breaks."
        )
    for machine, values in sorted(instance.get("downtimes", {}).items()):
        if values:
            windows = _windows(values, zh)
            calendar[f"downtime:{machine}"] = (f"机器 {machine} 的停机时间：{windows}。" if zh else
                                                f"Machine {machine} is unavailable during {windows}.")
    if instance.get("shift_calendar"):
        windows = _windows(instance["shift_calendar"], zh)
        calendar["breaks"] = (f"全车间休息，所有机器不可用：{windows}。" if zh else
                              f"Shop-wide breaks: all machines are unavailable during {windows}.")
    goal = {"objective": objective}
    groups = (
        (setup, timing, operations, calendar, goal),
        (setup, timing, calendar, operations, goal),
        (setup, goal, timing, operations, calendar),
        (setup, calendar, timing, operations, goal),
        (setup, timing, calendar, goal, operations),
        (goal, setup, operations, timing, calendar),
    )[style]
    return {key: line for group in groups for key, line in group.items()}


def build_question_body(instance: dict, language: str) -> str:
    """Return the facts and objective only; the caller selects the response task."""
    facts = question_facts(instance, language, question_style(instance, language))
    lines = []
    previous = None
    for key, line in facts.items():
        section = key.split(":")[0]
        if section == "table":
            section = "operation"
        if previous is not None and previous != section:
            lines.append("")
        lines.append(line)
        previous = section
    return "\n".join(lines)


def build_instance_data_text(instance: dict, language: str = "en") -> str:
    """Provide only the authoritative scheduling inputs to the optional editor."""
    from .schema import physical_ir

    payload = {"scenario": build_scenario(instance, language), "problem": physical_ir(instance)}
    return json.dumps(payload, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def build_mathematical_model(instance: dict, language: str = "en") -> str:
    """Describe exactly the active constraints on the nonnegative integer grid."""
    zh, unit, tardiness = _settings(instance, language)
    deadline = any(j.get("deadline") is not None for j in instance["jobs"])
    calendar = bool(any(instance.get("downtimes", {}).values()) or instance.get("shift_calendar"))
    policy = pause_policy(instance)
    if policy == "non_interruptible":
        timing = (r"$x_{om}\in\{0,1\}$ 表示是否将 $o$ 分配给 $m\in A_o$。$s_o,e_o\in\mathbb{Z}_{\ge 0}$ 分别为准备开始和加工结束时刻。工序在整个区间 $I_o=[s_o,e_o)$ 内连续执行。" if zh else
                  r"$x_{om}\in\{0,1\}$ selects machine $m\in A_o$ for $o$. The start of setup $s_o$ and end of processing $e_o$ are nonnegative integers. Each operation runs without interruption on $I_o=[s_o,e_o)$.")
    else:
        timing = (r"$x_{om}\in\{0,1\}$ 表示是否将工序 $o$ 分配给 $m\in A_o$。$W_o$ 为工序实际工作的非负整数时刻集合，每个时刻代表一个单位时间槽。$s_o,e_o$ 是首个工作槽的起点和末个工作槽的结束边界，$I_o=[s_o,e_o)$。机器 $m$ 的停机时间槽与全车间休息时间槽取并集 $D_m$（无停工则为空）。" if zh else
                  r"$x_{om}\in\{0,1\}$ selects machine $m\in A_o$ for operation $o$. Let $W_o$ be its set of actual unit work slots indexed by nonnegative integers. $s_o,e_o$ bound the first and last work slots, with $I_o=[s_o,e_o)$. Let $D_m$ be the union of machine outages and shop-wide break slots, empty if none.")
    lines = [
        "### 集合、参数与决策变量" if zh else "### Sets, parameters and decision variables",
        "",
        (f"时间以{unit}为单位。$J$ 为工件集合，$M$ 为机器集合。工件 $j$ 的释放时间为 $r_j$，最后一道工序记为 $l(j)$。" if zh else
         f"Time is in {unit}. Let $J$ be the jobs and $M$ the machines. Job $j$ has release time $r_j$ and last operation $l(j)$."),
        "",
        (r"$O$ 为所有工序的集合。工序 $o$ 的可选机器集合为 $A_o \subseteq M$，在机器 $m$ 上的准备时间、加工时间分别为 $q_{om}$、$p_{om}$。" if zh else
         r"Let $O$ be the operations. Operation $o$ has eligible machines $A_o \subseteq M$, with setup time $q_{om}$ and processing time $p_{om}$ on machine $m$."),
        "",
        timing,
        "",
        "### 约束" if zh else "### Constraints",
    ]

    def block(label: str, equation: str) -> None:
        lines.extend(["", label, "", "$$", equation, "$$"])

    if policy == "non_interruptible":
        block("每道工序只选一台机器，准备和加工连续占用该机器：" if zh else
              "Choose exactly one machine per operation, including setup and processing:",
              r"\sum_{m\in A_o}x_{om}=1,\qquad e_o=s_o+\sum_{m\in A_o}(q_{om}+p_{om})x_{om}\quad(o\in O).")
    else:
        block("每道工序只选一台机器，前 $q_{om}$ 个实际工作槽用于准备，其余用于加工。暂停不消耗净工时，不重复准备：" if zh else
              "Select one machine. The first $q_{om}$ actual work slots perform setup; the rest perform processing. Pauses consume no net work and do not repeat setup:",
              r"\sum_{m\in A_o}x_{om}=1,\quad |W_o|=\sum_{m\in A_o}(q_{om}+p_{om})x_{om},\quad s_o=\min W_o,\quad e_o=1+\max W_o.")
        if policy == "calendar_only":
            block("仅在停工时暂停，恢复可用后立即继续，重叠停工只扣一次：" if zh else
                  "Pause only during closures and resume immediately, subtracting overlapping closures once:",
                  r"x_{om}=1\quad\Rightarrow\quad W_o=(I_o\cap\mathbb{Z})\setminus D_m.")
        else:
            block("允许主动暂停，所有工作片段仍在同一台机器上完成，暂停时可以插入别的工序：" if zh else
                  "Voluntary pauses are allowed. Keep all work on the selected machine, allowing other operations in gaps:",
                  r"x_{om}=1\quad\Rightarrow\quad W_o\subseteq (I_o\cap\mathbb{Z})\setminus D_m.")
    block("首道工序 $a(j)$ 不得早于工件释放时间。路线中若 $v$ 紧随 $u$，二者必须依次进行：" if zh else
          "The first operation $a(j)$ respects the release time. For consecutive operations $u,v$ on each route:",
          r"s_{a(j)}\ge r_j,\qquad s_v\ge e_u.")
    if policy == "flexible":
        block("同一台机器的实际工作槽不得重叠：" if zh else "Actual work slots must not overlap on the same machine:",
              r"u\ne v,\quad x_{um}=x_{vm}=1\quad\Rightarrow\quad W_u\cap W_v=\varnothing.")
    else:
        block("同一台机器上任意两道不同工序不得重叠：" if zh else
              "Two distinct operations assigned to the same machine cannot overlap:",
              r"u\ne v,\quad x_{um}=x_{vm}=1\quad\Rightarrow\quad I_u\cap I_v=\varnothing.")
    if calendar and policy == "non_interruptible":
        block("$D_m$ 为机器 $m$ 的停机时段与全车间休息时段的并集。准备和加工均须避开该集合：" if zh else
              "Let $D_m$ be the union of machine downtime and shop-wide breaks. Both setup and processing must avoid it:",
              r"x_{om}=1\quad\Rightarrow\quad I_o\cap D_m=\varnothing.")
    if instance.get("fixtures"):
        if policy != "non_interruptible":
            lines.extend(["", "暂停期间夹具继续保留。" if zh else "Fixtures remain reserved during pauses."])
        block("对每种夹具 $f$，$O_f$ 为需要该夹具的工序集合，$Q_f$ 为其容量。在每个整数时刻 $t$，准备和加工期间的总占用不得超限：" if zh else
              "For each fixture $f$, let $O_f$ contain the operations requiring it and $Q_f$ be its capacity. At each integer time $t$, including setup and processing:",
              r"\sum_{o\in O_f}\mathbf{1}\{s_o\le t<e_o\}\le Q_f.")
    if deadline:
        block("对设有硬截止时间 $h_j$ 的工件，完工不得晚于该时刻：" if zh else
              "For each job with a hard deadline $h_j$, completion cannot exceed it:", r"e_{l(j)}\le h_j.")
    lines.extend(["", "### 目标函数" if zh else "### Objective"])
    if tardiness:
        block("$d_j$ 为允许超期的交期。只计迟交部分，最小化全部工件的总拖期：" if zh else
              "With soft due date $d_j$, minimize total tardiness, counting only late completion:",
              r"T_j=\max\{0,e_{l(j)}-d_j\},\qquad \min \sum_{j\in J}T_j.")
    else:
        block("最小化最后一个工件的完工时间：" if zh else "Minimize the last job completion time:",
              r"\min C_{\max},\qquad C_{\max}=\max_{j\in J} e_{l(j)}.")
    return "\n".join(lines)
