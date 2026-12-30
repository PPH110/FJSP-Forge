"""Bilingual factual descriptions and mathematical formulations for yarn flow."""
from __future__ import annotations

import copy
from typing import Any

from .calendar import explicit_horizon, policy
from .schema import EDGES, LANGUAGES, STAGES, STAGE_LABELS, _edge_map, validate_flow_instance


_IR_KEYS = (
    "schema_version", "time_unit", "slot_minutes", "mass_unit", "mass_quantum_kg", "lot",
    "stages", "edges", "iti", "split", "merge", "assumptions", "objective", "horizon_slots",
)
_PRODUCTION_KEYS = (
    "shift_calendar", "downtimes", "pause_policy", "release_time_minutes", "machine_available_from",
    "setup_times", "restart_times", "allow_anticipatory_setup", "dispatch_during_downtime", "shared_resources",
    "due_date_minutes", "deadline_minutes", "secondary_objective",
)
_FIELD_NAMES = {
    "stage": {"rate_kg_per_hour", "input_buffer_capacity_kg", "output_buffer_capacity_kg"},
    "edge": {"source", "target", "transfer_delay_minutes", "transit_capacity_kg", "transport_rate_kg_per_hour"},
    "iti": {"from_stage", "to_stage", "min_start_lag_minutes", "mode"},
    "split": {"mode", "branch_a_min_percent", "branch_a_max_percent", "branch_a_fixed_percent"},
    "merge": {"startup_threshold_kg", "input_buffer_capacity_kg", "minimum_branch_startup_kg", "blend_ratio"},
    "assumptions": {"lossless", "fifo", "material_divisible_at_mass_quantum",
                    "machine_rates_are_maximum_throughput_kg_per_hour", "machines_can_pause_between_slots",
                    "require_pipeline_overlap", "require_parallel_branches", "setup_times", "batch_processing"},
}


def physical_ir(instance: dict) -> dict:
    """Return an independent, solver-ready problem with no source IDs, seed or answer."""
    validate_flow_instance(instance)
    data = {key: copy.deepcopy(instance[key]) for key in _IR_KEYS}
    data.update({k: copy.deepcopy(instance[k]) for k in _PRODUCTION_KEYS if k in instance})
    data["horizon_slots"] = explicit_horizon(instance)
    if "pause_policy" in data:
        data["pause_policy"] = policy(instance)
    data["lot"] = {"quantity_kg": instance["lot"]["quantity_kg"]}

    def select(section: str, source: dict) -> dict:
        return {k: v for k, v in source.items() if k in _FIELD_NAMES[section]}

    data["stages"] = {stage: select("stage", data["stages"][stage]) for stage in STAGES}
    edges = _edge_map(data)
    data["edges"] = [select("edge", edges[key]) for key in EDGES]
    for section in ("iti", "merge", "split", "assumptions"):
        data[section] = select(section, data[section])
    for key in ("minimum_branch_startup_kg", "input_buffer_capacity_kg", "blend_ratio"):
        if data["merge"].get(key) is not None:
            fields = ("branch_a_parts", "branch_b_parts") if key == "blend_ratio" else ("branch_a", "branch_b")
            data["merge"][key] = {k: v for k, v in data["merge"][key].items() if k in fields}
    if data["split"]["mode"] == "bounded":
        data["split"].pop("branch_a_fixed_percent", None)
    return data


def from_physical_ir(ir: dict) -> dict:
    """Reject nonphysical metadata and recover the solver input without guessing defaults."""
    if not isinstance(ir, dict) or not set(_IR_KEYS) <= ir.keys() <= set(_IR_KEYS + _PRODUCTION_KEYS):
        raise ValueError("yarn-flow IR requires exactly the physical input fields")
    restored = physical_ir(ir)
    if restored != ir:
        raise ValueError("noncanonical or nonphysical yarn-flow IR fields")
    return restored


def _production_lines(x, language):
    zh = language == "zh"
    lines = []

    def add(cn, en):
        lines.append(cn if zh else en)

    def display(windows):
        return ", ".join(f"[{a},{b})" for a, b in windows)

    if (h := explicit_horizon(x)) is not None:
        add(f"指定硬性规划期为 {h} 个时间槽，最晚须在第 {h} 分钟结束。",
            f"The hard planning horizon is {h} slots. Finish by minute {h}.")
    if (deadline := x.get("deadline_minutes")) is not None:
        add(f"设备5的硬截止时刻为第 {deadline} 分钟，不允许逾期。",
            f"Machine 5 must finish no later than minute {deadline} (hard deadline).")
    if (due := x.get("due_date_minutes")) is not None:
        add(f"软交期为第 {due} 分钟，允许逾期；报告拖期分钟数，不改变优化目标。",
            f"The soft due date is minute {due}. Report tardiness; it is not a hard limit or objective.")
    release = x.get("release_time_minutes", 0)
    add(f"原料从第 {release} 分钟起可用。", f"The raw lot becomes available at minute {release}.")
    if x.get("shift_calendar") or x.get("downtimes"):
        add("停机与休息均按分钟区间 [开始,结束) 取并集。停用设备不得加工、准备或重启，在途物料仍按原时延到达。",
            "Unavailability is the union of half-open [start,end) intervals in minutes. No processing, setup or restart is allowed while closed. In-transit yarn still arrives on time.")
        if x.get("shift_calendar"):
            periods = display(x["shift_calendar"])
            add(f"全车间休息时段：{periods}。", f"Shop-wide breaks: {periods}.")
        for s, windows in sorted(x.get("downtimes", {}).items()):
            add(f"{STAGE_LABELS[s]['zh']}单机停机时段：{display(windows)}。",
                f"Maintenance on {STAGE_LABELS[s]['en']}: {display(windows)}.")
    for key, cn, en in (("machine_available_from", "最早可用时刻", "first available minute"),
                        ("setup_times", "首次准备时长", "initial setup duration"),
                        ("restart_times", "每次复工的重启时长", "restart duration after each interruption")):
        for s, value in sorted(x.get(key, {}).items()):
            add(f"{STAGE_LABELS[s]['zh']}的{cn}为 {value} 分钟。",
                f"{STAGE_LABELS[s]['en']}: {en} = {value} min.")
    if x.get("setup_times") or x.get("restart_times"):
        add("准备、重启均连续占机，不加工物料，紧接着开始或恢复加工；未列出的时长均为零。设备5的启动库存门槛不在重启时重复检查。",
            "Each setup or restart occupies the machine continuously without processing and immediately precedes production. Unlisted durations are zero. Machine 5 does not recheck startup thresholds on restart.")
    if not x.get("allow_anticipatory_setup", True):
        add("不可提前准备：准备开始时设备1须已取得原料，中间设备至少有一个量子的到料库存，设备5须已满足启动库存条件。",
            "No anticipatory setup: at setup start, machine 1 needs released raw material, intermediate machines need one input quantum and machine 5 needs its startup stock.")
    elif x.get("setup_times"):
        add("允许在物料可用前提前准备。", "Setup may commence before material is available.")
    if not x.get("dispatch_during_downtime", True):
        add("源设备停机或休息时禁止发料。", "A closed source machine cannot dispatch material.")
    elif x.get("shift_calendar") or x.get("downtimes"):
        add("独立运输系统可在源设备停机或休息时发出旧库存。",
            "Independent transport may dispatch existing stock even while the source machine is closed.")
    resources = x.get("shared_resources", {})
    if (n := resources.get("operators")) is not None:
        add(f"共有 {n} 名操作员，每台设备准备或重启时占用一人。",
            f"There are {n} shared operators. Each setup or restart needs one operator.")
    if (rate := resources.get("transport_rate_kg_per_hour")) is not None:
        add(f"全部连接共用运输资源，每槽总发料速率不得超过 {rate} kg/小时。",
            f"Shared transport limits combined dispatch across all connections to {rate} kg/hour in each slot.")
    if x.get("secondary_objective") == "restarts":
        add("在完工时间最优的方案中，最小化所有设备的复工总次数。",
            "Among minimum-completion plans, minimize the total number of restarts across machines.")
    if x.get("secondary_objective") == "inventory":
        add("在完工时间最优的方案中，最小化各槽末所有中间库存及在途量之和，不含原料和成品，单位为 0.1 kg·分钟。",
            "Among minimum-completion plans, minimize summed end-of-slot buffer and transit stock, excluding raw and finished goods, in 0.1 kg-minutes.")
    return lines


def flow_prompt(instance: dict[str, Any], language: str) -> str:
    """Describe only the problem; task-specific instructions are appended by the caller."""
    validate_flow_instance(instance)
    if language not in LANGUAGES:
        raise ValueError(f"unsupported language {language!r}")
    slot = instance["slot_minutes"]
    stages = instance["stages"]
    edges = _edge_map(instance)
    quantum = instance["mass_quantum_kg"]
    quantity = instance["lot"]["quantity_kg"]
    split = instance["split"]
    merge = instance["merge"]
    minima = merge.get('minimum_branch_startup_kg', {})
    startup = merge.get('startup_threshold_kg', 0)
    blend = merge.get("blend_ratio")
    recipe_en = (
        f"Its total consumption from route 1 and route 2 must have ratio {blend['branch_a_parts']}:{blend['branch_b_parts']}. This is a cumulative lot ratio, with no per-slot recipe."
        if blend else "It has no fixed blend recipe."
    )
    recipe_zh = (
        f"其支线1与支线2的累计消费质量比例必须为 {blend['branch_a_parts']}:{blend['branch_b_parts']}。该配比按全批累计质量核算，不要求逐槽配比。"
        if blend else "设备5没有固定混料配方。"
    )
    pausable = policy(instance) == "flexible"
    continuity_en = (
        "Machines may pause between slots."
        if pausable else
        "After its first positive-processing slot, each machine must process positive mass in every slot until its assigned mass is complete. Its throughput can vary below its maximum."
    )
    continuity_zh = (
        "设备可以在不同时间槽之间暂停。"
        if pausable else
        "每台设备首个正加工量时间槽开始后，直到其分配物料加工完成之前，每个时间槽都必须有正加工量，不允许中途空槽；吞吐量可以在额定上限以内调节。"
    )
    if policy(instance) == "calendar_only":
        continuity_zh = "设备启动后不得主动暂停；遇休息或停机就暂停，保留加工进度，可用后立即恢复（若规定重启时长则先重启）。其余加工槽的加工量必须为正，可在上限内调节。"
        continuity_en = "Machines may pause only for breaks or maintenance. Preserve progress and resume immediately when available, first restarting if required. Otherwise process positive mass every minute until done, at up to the maximum rate."
    if language == "en":
        lines = [
            f"A lot of {quantity} kg of yarn must be processed as one continuous, divisible material stream. The process topology is machine 1 -> machine 2 -> a split into two parallel routes (machine 3-1 -> machine 4-1 and machine 3-2 -> machine 4-2) -> machine 5, where both route outputs are combined into the finished product.",
            "",
            f"Time is measured in minutes and mass in kilograms. Scheduling uses {slot}-minute slots and {quantum} kg mass quanta. A stage's stated kg/hour value is a maximum throughput. {continuity_en} Processing completed within a slot becomes available for dispatch at the next slot boundary. All initial intermediate inventories are zero. Arrivals enter the input buffer at a slot boundary before consumption, so the input capacity must accommodate that boundary inventory.",
            "",
        ]
        for stage in STAGES:
            lines.append(f"- {STAGE_LABELS[stage]['en']} has a maximum throughput of {stages[stage]['rate_kg_per_hour']} kg/hour.")
        lines.extend(
            [
                "",
                f"ITI is a minimum {instance['iti'].get('min_start_lag_minutes', 0)}-minute lag between the first positive-processing slots of machine 1 and machine 2. This is a start-lag condition; it is separate from material transfer time. A downstream stage can process only material already present in its input inventory.",
                "",
            ]
        )
        for (source, target), edge in edges.items():
            lines.append(
                f"Material transfer from {STAGE_LABELS[source]['en']} to {STAGE_LABELS[target]['en']} takes {edge['transfer_delay_minutes']} minutes and is rounded up to whole slots. The maximum material in transit on this edge is {edge['transit_capacity_kg']} kg."
            )
            if edge.get("transport_rate_kg_per_hour") is not None:
                lines[-1] += f" The transfer throughput on this connection is limited to {edge['transport_rate_kg_per_hour']} kg/hour."
        if split["mode"] == "fixed":
            split_text = (f"Exactly {split['branch_a_fixed_percent']}% goes to route 1 "
                          f"(permitted range: {split['branch_a_min_percent']}–{split['branch_a_max_percent']}%); "
                          "the remainder goes to route 2")
        else:
            split_text = f"route 1 receives between {split['branch_a_min_percent']}% and {split['branch_a_max_percent']}% of the lot, and route 2 receives the remainder"
        lines.extend(
            [
                "",
                f"At machine 2, all material must be divided between the two routes. {split_text}. Each route's material must pass through its paired machine 3 and machine 4, so cross-route transfers are forbidden. Before machine 5 starts, its inventories must contain at least {minima.get('branch_a', 0)} kg from route 1 and {minima.get('branch_b', 0)} kg from route 2, and their combined mass must reach {startup} kg. {recipe_en} Both routes together must deliver all material to machine 5, which must process the full lot.",
                "",
                f"Machine 1 draws from the raw lot. Its output buffer holds {stages['stage1']['output_buffer_capacity_kg']} kg.",
                *[
                    f"- {STAGE_LABELS[stage]['en']}: output buffer {stages[stage]['output_buffer_capacity_kg']} kg, input buffer {stages[stage]['input_buffer_capacity_kg']} kg."
                    for stage in STAGES[1:-1]
                ],
                f"- Machine 5 input buffers: route 1 {merge['input_buffer_capacity_kg']['branch_a']} kg and route 2 {merge['input_buffer_capacity_kg']['branch_b']} kg.",
                "",
                "Processing is lossless. Transfers are FIFO. All material must be accounted for. Buffers and in-transit stock must remain within capacity and end empty. The objective is to minimize the completion time at machine 5.",
            ]
        )
    else:
        lines = [
            f"一批 {quantity} kg 的纱线需要作为一股连续、可分割的物料流进行加工。工艺路线为：设备1 → 设备2 → 分成两条并行支线（设备3-1 → 设备4-1，以及设备3-2 → 设备4-2）→ 两条支线的产物流在设备5汇合并加工成成品。",
            "",
            f"时间单位为分钟，物料单位为千克。排程按 {slot} 分钟的时间槽离散，质量量子为 {quantum} kg。设备给出的 kg/小时是最大吞吐率。{continuity_zh}一个时间槽内加工完成的物料，在下一时间槽边界才可发出。所有中间库存初始为零。到料在时间槽边界先进入输入缓冲区，再供设备消费，因此输入缓冲容量需要容纳该边界上的全部到料和原有库存。",
            "",
        ]
        for stage in STAGES:
            lines.append(f"- {STAGE_LABELS[stage]['zh']} 的最大吞吐率为 {stages[stage]['rate_kg_per_hour']} kg/小时。")
        lines.extend(
            [
                "",
                f"设备1与设备2之间的 ITI 为 {instance['iti'].get('min_start_lag_minutes', 0)} 分钟。设备2的首个正加工槽起点必须比设备1的首个正加工槽起点至少晚一个 ITI。启动时差和转运时延分别约束；下游设备只能使用已到料的库存。",
                "",
            ]
        )
        for (source, target), edge in edges.items():
            lines.append(
                f"从{STAGE_LABELS[source]['zh']}到{STAGE_LABELS[target]['zh']}的物料转运时间为 {edge['transfer_delay_minutes']} 分钟，按整时间槽向上取整。该连接的最大在途物料量为 {edge['transit_capacity_kg']} kg。"
            )
            if edge.get("transport_rate_kg_per_hour") is not None:
                lines[-1] += f"该连接的转运吞吐率不得超过 {edge['transport_rate_kg_per_hour']} kg/小时。"
        if split["mode"] == "fixed":
            split_text = (f"支线1的允许比例为 {split['branch_a_min_percent']}% 至 {split['branch_a_max_percent']}%，"
                          f"本批固定为 {split['branch_a_fixed_percent']}%，其余进入支线2")
        else:
            split_text = f"其中 {split['branch_a_min_percent']}% 至 {split['branch_a_max_percent']}% 进入支线1，其余进入支线2"
        lines.extend(
            [
                "",
                f"物料在设备2处分流，必须全部进入两条支线。{split_text}。支线1的物料只能经过设备3-1和设备4-1，支线2的物料只能经过设备3-2和设备4-2，不允许跨支线流转。设备5启动前，支线1输入库存至少为 {minima.get('branch_a', 0)} kg，支线2输入库存至少为 {minima.get('branch_b', 0)} kg，两支线库存合计还必须达到 {startup} kg 的总启动门槛。{recipe_zh}两条支线最终必须合计向设备5交付全部物料，并由设备5加工完整批次。",
                "",
                f"设备1直接从原料批次取料，输出缓冲容量为 {stages['stage1']['output_buffer_capacity_kg']} kg。其余设备的缓冲容量如下：",
                *[
                    f"- {STAGE_LABELS[stage]['zh']} 输出缓冲 {stages[stage]['output_buffer_capacity_kg']} kg，输入缓冲 {stages[stage]['input_buffer_capacity_kg']} kg。"
                    for stage in STAGES[1:-1]
                ],
                f"- 设备5支线1输入缓冲 {merge['input_buffer_capacity_kg']['branch_a']} kg，支线2输入缓冲 {merge['input_buffer_capacity_kg']['branch_b']} kg。",
                "",
                "加工无损、物料按先进先出方式转运。物料总量守恒；全部缓冲库存和在途量均须非负、不超容量并在期末清零。目标是最小化设备5完成整批物料的时间。",
            ]
        )
    overlap_rules = []
    if instance["assumptions"]["require_pipeline_overlap"]:
        overlap_rules.append("Machine 1 must process positive mass in the first processing slot of machine 2."
                             if language == "en" else "设备2首个加工槽内，设备1也必须有正加工量。")
    else:
        overlap_rules.append("Machine 2 need not start while machine 1 is still processing."
                             if language == "en" else "设备2启动时不要求设备1仍在加工。")
    if instance["assumptions"]["require_parallel_branches"]:
        overlap_rules.append("Machines 3-1 and 3-2 must process together in at least one slot. The same applies independently to 4-1 and 4-2."
                             if language == "en" else "设备3-1与3-2必须至少有一个同时加工的时间槽，设备4-1与4-2也必须至少有一个同时加工的时间槽。")
    else:
        overlap_rules.append("The two routes need not process in overlapping slots."
                             if language == "en" else "两路支线不要求同时加工。")
    if overlap_rules:
        lines[4:4] = [(" " if language == "en" else "").join(overlap_rules), ""]
    lines.extend(_production_lines(instance, language))
    return "\n".join(lines)


def flow_mathematical_model(instance: dict, language: str = "en") -> str:
    """Render equations and only the assumptions that apply to this instance."""
    validate_flow_instance(instance)
    if language not in LANGUAGES:
        raise ValueError(f"unsupported language {language!r}")
    zh = language == "zh"
    assumptions = instance["assumptions"]
    quantity = round(instance["lot"]["quantity_kg"] * 10)
    horizon = explicit_horizon(instance)
    horizon_symbol = "H" if horizon is None else f"H={horizon}"
    lag = instance["iti"].get("min_start_lag_minutes", 0)
    split, merge = instance["split"], instance["merge"]
    # The shared training renderer supplies the section heading.
    lines: list[str] = []

    def paragraph(chinese: str, english: str) -> None:
        lines.append(chinese if zh else english)

    def equation(value: str) -> None:
        lines.append("$$\n" + value + "\n$$")

    paragraph(
        f"每槽 1 分钟，设规划期为 ${horizon_symbol}$，时间槽从 0 编号到 $H-1$。以 0.1 kg 为一个质量单位，整批物料量为 $Q={quantity}$。"
        "设备集合为 $S=\\{1,2,3a,4a,3b,4b,5\\}$，有向边按题中工艺路线连接。",
        f"Use ${horizon_symbol}$ one-minute slots indexed from 0 to $H-1$. The lot has $Q={quantity}$ quanta of 0.1 kg. "
        "The machines are $S=\\{1,2,3a,4a,3b,4b,5\\}$, with directed edges as given in the routing.",
    )
    paragraph(
        "**加工与转运。** 令 $q_{s,t}$ 为设备加工量，$d_{e,t}$ 为发料量，$a_{e,t}$ 为到料量。所有流量和库存非负且为整数。"
        "速率上限 $r_s$ 和 $v_e$ 以 kg/小时计，未指定单边速率时不另加该边限速。转运分钟数向上取整为 $L_e$，负下标的发料量为零。",
        "**Processing and transfer.** Let $q_{s,t}$ denote processed mass, $d_{e,t}$ dispatch and $a_{e,t}$ arrival. All flows and stocks are nonnegative integers. "
        "Machine and optional transport rates $r_s,v_e$ are in kg/hour. Omit individual edge rate limits where unspecified. "
        "Round each transfer time up to $L_e$ slots and take dispatch with negative indices as zero.",
    )
    equation(r"q_{s,t}\le r_s/6,\qquad d_{e,t}\le v_e/6\ \text{(if specified)},\qquad a_{e,t}=d_{e,t-L_e}."
             if not zh else r"q_{s,t}\le r_s/6,\qquad d_{e,t}\le v_e/6\ \text{（给定限速时）},\qquad a_{e,t}=d_{e,t-L_e}.")
    paragraph(
        "**库存平衡。** 设 $I,O,W$ 分别为输入、输出和在途库存。对中间设备，$A$ 汇总到料，$D$ 汇总发料。"
        "先到料再消费，发料只能使用槽初的已完工库存。库存不得超过相应容量；除设备1初始原料为 $Q$ 外，库存初值与期末值均为零。",
        "**Inventory balance.** Let $I,O,W$ be input, output and transit stocks. At an intermediate machine, $A$ sums arrivals and $D$ sums dispatches. "
        "Arrivals precede consumption. Dispatch can only use already completed stock. Respect each capacity. All stocks start and end empty except for $Q$ initial raw quanta at machine 1.",
    )
    equation(r"\begin{aligned} I_{s,t+1}&=I_{s,t}+A_{s,t}-q_{s,t},& q_{s,t}&\le I_{s,t}+A_{s,t}\le B_s^{in},\\ "
             r"O_{s,t+1}&=O_{s,t}+q_{s,t}-D_{s,t},& D_{s,t}&\le O_{s,t}\le B_s^{out},\\ "
             r"W_{e,t+1}&=W_{e,t}+d_{e,t}-a_{e,t},& W_{e,t+1}&\le B_e^{tr}.\end{aligned}")
    paragraph(
        "**连续性与启动。** $F_s$ 为设备首个正加工槽，$C_s$ 为末个正加工槽的结束边界。ITI 与转运时间分别生效。",
        "**Continuity and starts.** $F_s$ is the first positive slot, $C_s$ the boundary following the last one. ITI and transfer time apply separately.",
    )
    conditions = [rf"F_2\ge F_1+\lceil {lag}\rceil"]
    mode = policy(instance)
    calendar = bool(instance.get("shift_calendar") or instance.get("downtimes"))
    if mode == "non_interruptible" or mode == "calendar_only" and not calendar:
        conditions.append(r"q_{s,t}\ge 1\quad(F_s\le t<C_s)")
    if assumptions["require_pipeline_overlap"]:
        conditions.append(r"q_{1,F_2}\ge 1")
    equation(r",\qquad ".join(conditions) + ".")
    if mode == "flexible":
        paragraph("允许设备在两个正加工槽之间暂停。", "Pauses between positive slots are allowed.")
    if calendar or instance.get("machine_available_from"):
        paragraph("**日历。** $U_s$ 为设备最早可用时刻以前的槽、全车间休息及该机停机槽的并集，窗口左闭右开。在途物料按原计划到达。",
                  "**Calendar.** Let $U_s$ combine slots before availability, shop breaks and machine outages, with half-open intervals. In-transit stock arrives on time.")
        equation(r"t\in U_s\implies q_{s,t}=0.")
        if not instance.get("dispatch_during_downtime", True):
            paragraph("休息或源设备停机时，其出边的 $d_{e,t}=0$。",
                      "During a break or source outage, each outgoing edge has $d_{e,t}=0$.")
        else:
            paragraph("停机时允许从旧库存发料。", "Dispatch of existing stock is allowed during closures.")
    if mode == "calendar_only" and calendar:
        paragraph("令 $Z_s$ 为该机复工所需重启槽。运行中的设备只因日历停用而暂停，保留进度；一恢复可用就重启并继续加工。",
                  "Let $Z_s$ denote restart slots. Interrupt a run only for calendar closures; retain progress, restart and resume as soon as available.")
        equation(r"F_s\le t<C_s,\quad t\notin U_s\cup Z_s\implies q_{s,t}\ge1.")
    if instance.get("release_time_minutes"):
        equation(rf"F_1\ge {instance['release_time_minutes']}.")
    if instance.get("setup_times") or instance.get("restart_times"):
        paragraph("首次准备时长为 $p_s$，每次重启时长为 $b_s$。首槽前的 $[F_s-p_s,F_s)$ 及中断后每次恢复加工时刻 $t$ 前的 $[t-b_s,t)$ 均须连续可用，且不加工。准备或重启占机记为 $z_{s,t}=1$，其余为零。",
                  "With initial setup $p_s$ and restart time $b_s$, reserve $[F_s-p_s,F_s)$ and $[t-b_s,t)$ before each resumption at $t$. Require consecutive available, nonprocessing slots. Let $z_{s,t}$ indicate setup or restart occupancy.")
        if not instance.get("allow_anticipatory_setup", True):
            paragraph("准备开始时亦需满足原料释放或中间设备至少一个量子的到料条件；设备5准备开始时亦需满足首次启动门槛。",
                      "At setup start require raw release, at least one input quantum on intermediate machines, and the startup minima on machine 5, respectively.")
        if operators := instance.get("shared_resources", {}).get("operators"):
            equation(rf"\sum_s z_{{s,t}}\le {operators}\quad(\forall t).")
    if transport := instance.get("shared_resources", {}).get("transport_rate_kg_per_hour"):
        equation(rf"\sum_e d_{{e,t}}\le {transport}/6\quad(\forall t).")
    if assumptions["require_parallel_branches"]:
        paragraph("第3、4阶段各自至少有一个两路同时加工的槽，两个阶段可以选不同的槽。",
                  "Each of stages 3 and 4 needs at least one slot with simultaneous processing on both routes; the two slots may differ.")
        equation(r"\forall k\in\{3,4\},\quad \exists t:\ \min(q_{ka,t},q_{kb,t})\ge 1.")
    paragraph(
        "**分流与汇流。** $Q_a,Q_b$ 是设备2发往两路的累计量。各路独立守恒，不允许跨支路流转。设备5从两路分别消费 $u_{a,t},u_{b,t}$，各路输入库存按实际消费量单独递推。",
        "**Split and merge.** $Q_a,Q_b$ are the cumulative dispatches from machine 2 to each route. Conserve each route independently without cross-routing. Machine 5 consumes $u_{a,t},u_{b,t}$ from separately balanced input buffers.",
    )
    if split["mode"] == "fixed":
        share = rf"100 Q_a={split['branch_a_fixed_percent']} Q"
    else:
        share = rf"{split['branch_a_min_percent']} Q\le 100 Q_a\le {split['branch_a_max_percent']} Q"
    equation(r"Q_a+Q_b=Q,\qquad " + share + ".")
    equation(r"\sum_t q_{3i,t}=\sum_t q_{4i,t}=\sum_t u_{i,t}=Q_i\quad (i\in\{a,b\}),\qquad q_{5,t}=u_{a,t}+u_{b,t}.")
    minima = merge.get("minimum_branch_startup_kg", {})
    start_a, start_b = (round(minima.get(f"branch_{i}", 0) * 10) for i in ("a", "b"))
    total = round(merge.get("startup_threshold_kg", 0) * 10)
    paragraph("设备5首次加工前，设两路含本槽到料的可用库存为 $V_a,V_b$，须同时满足：",
              "At the first processing slot of machine 5, let $V_a,V_b$ denote available stock including arrivals before consumption. Require:")
    equation(rf"V_a\ge {start_a},\qquad V_b\ge {start_b},\qquad V_a+V_b\ge {total}.")
    if blend := merge.get("blend_ratio"):
        paragraph("配比只约束全批累计消费量，不约束每一槽。",
                  "The recipe applies to cumulative consumption only, not to individual slots.")
        equation(rf"{blend['branch_b_parts']} Q_a={blend['branch_a_parts']} Q_b.")
    paragraph("**目标。** 设备1、2、5均加工完整批次，最小化设备5完工时间（分钟）。",
              "**Objective.** Machines 1, 2 and 5 each process the whole lot. Minimize the completion time at machine 5 in minutes.")
    equation(r"\min C_5,\qquad \sum_t q_{1,t}=\sum_t q_{2,t}=\sum_t q_{5,t}=Q.")
    if (deadline := instance.get("deadline_minutes")) is not None:
        equation(rf"C_5\le {deadline}.")
    if (due := instance.get("due_date_minutes")) is not None:
        paragraph("附报软交期的拖期，不作为硬约束。", "Report tardiness against the soft due date, without imposing it.")
        equation(rf"T=\max(0,C_5-{due}).")
    if instance.get("secondary_objective") == "restarts":
        paragraph("固定最优完工时间后，最小化各机从空槽转为正加工的总次数（不计首次启动）。",
                  "At minimum completion, minimize the number of transitions from zero to positive processing, excluding each first start.")
    if instance.get("secondary_objective") == "inventory":
        paragraph("固定最优完工时间后，最小化逐槽末全部中间库存和在途量之和。由物料守恒，可写为：",
                  "At minimum completion, minimize summed end-of-slot intermediate and transit stocks. By mass conservation:")
        equation(r"\min\sum_{t=0}^{H-1}(H-t)(q_{1,t}-q_{5,t}).")
    return "\n\n".join(lines)


def build_flow_completion(instance: dict, language: str = "en") -> str:
    """Combine the matching model and executable program for a code request."""
    from .program import build_standalone_flow_code

    heading = "## Python 排产程序（CP-SAT）" if language == "zh" else "## Python CP-SAT program"
    program = build_standalone_flow_code(instance, language)
    title = "## 数学模型" if language == "zh" else "## Mathematical model"
    return f"{title}\n\n{flow_mathematical_model(instance, language)}\n\n{heading}\n\n```python\n{program.rstrip()}\n```"
