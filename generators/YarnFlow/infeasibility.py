"""Create proved flow conflicts and matched feasible changes to the same requirements."""

from __future__ import annotations

import copy
from decimal import Decimal
from functools import lru_cache
import json
import math
import random

from fjsp_forge.yarn_flow.calendar import explicit_horizon, policy
from fjsp_forge.yarn_flow.modeling import solve_flow_instance, validate_flow_instance, validate_flow_solution
from fjsp_forge.yarn_flow.texts import physical_ir


def _earliest_finish(x):
    # Even unlimited buffers and immediate dispatch require three handoffs
    # after machine 2 starts. Machine 5 still has to process the whole lot.
    lag = math.ceil(x["iti"].get("min_start_lag_minutes", 0))
    delay = math.ceil(next(e["transfer_delay_minutes"] for e in x["edges"] if e["source"] == "stage1"))
    start2 = x.get("release_time_minutes", 0) + max(1 + delay, lag)
    per_slot = round(x["stages"]["stage5"]["rate_kg_per_hour"] / 6)
    work = (round(10 * x["lot"]["quantity_kg"]) + per_slot - 1) // per_slot
    return start2, work, start2 + 3 + work


@lru_cache(maxsize=32)
def _relaxed_finish(encoded: str):
    from fjsp_forge.yarn_flow.modeling import starter_feasible_schedule
    x = json.loads(encoded)
    relaxed = dict(x, horizon_slots=None, deadline_minutes=None, pause_policy=policy(x))
    try:
        witness = starter_feasible_schedule(relaxed)
    except ValueError:
        return None
    if validate_flow_solution(relaxed, witness)[0]:
        return witness["completion_time_minutes"]
    return None


def source_diagnosis(x: dict, facts: str, language: str) -> tuple[str, str]:
    """Describe a source already proven infeasible by both formulations."""
    zh = language == "zh"
    horizon, deadline = explicit_horizon(x), x.get("deadline_minutes")
    instruction = ("请判断这份生产计划在给定约束下是否可行，并说明依据。" if zh else
                   "Is this production plan feasible under all stated requirements? Explain the evidence.")
    explanation = ("无解。库存递推和累计流量模型均证明，无法同时满足这些生产条件。" if zh else
                   "Infeasible. Both inventory and cumulative-flow models rule out meeting all requirements.")
    if horizon is not None or deadline is not None:
        limit = min(v for v in (horizon, deadline) if v is not None)
        first, work, bound = _earliest_finish(x)
        if limit < bound:
            explanation += (f"设备2不能早于第 {first} 分钟启动，之后至少需三次交接，设备5至少工作 {work} 分钟，故完工下界 {bound} 超过期限 {limit}。"
                            if zh else f" Machine 2 starts no earlier than minute {first}; three handoffs and at least {work} minutes on machine 5 give a lower bound of {bound}, beyond the limit of {limit}.")
    merge = x["merge"]
    minima = merge.get("minimum_branch_startup_kg", {})
    for branch, minimum in minima.items():
        cap = merge["input_buffer_capacity_kg"][branch]
        if minimum > cap:
            explanation += (f"{branch} 的启动库存下限 {minimum:g} kg 已超过缓冲上限 {cap:g} kg。" if zh else
                            f" The {branch} startup minimum of {minimum:g} kg exceeds capacity {cap:g} kg.")
    units = round(10 * x["lot"]["quantity_kg"])
    capacity = min(units, sum(round(10 * c) for c in merge["input_buffer_capacity_kg"].values()))
    required = max(round(10 * merge.get("startup_threshold_kg", 0)), sum(round(10 * c) for c in minima.values()))
    if required > capacity:
        explanation += (f"设备5启动需要至少 {required / 10:g} kg，但受批量和缓冲限制最多只有 {capacity / 10:g} kg。" if zh else
                        f" Machine 5 requires at least {required / 10:g} kg to start, but the lot and buffers allow at most {capacity / 10:g} kg.")
    if blend := merge.get("blend_ratio"):
        a, b = blend["branch_a_parts"], blend["branch_b_parts"]
        share, extra = divmod(units * a, a + b)
        split = x["split"]
        if extra:
            explanation += (f"整批 {units} 个量子不能按 {a}:{b} 精确分配。" if zh else
                            f" The {units} quanta cannot be split exactly in the ratio {a}:{b}.")
        elif (not split["branch_a_min_percent"] * units <= 100 * share <= split["branch_a_max_percent"] * units
              or split["mode"] == "fixed" and 100 * share != split["branch_a_fixed_percent"] * units):
            explanation += (f"累计配比要求支线1分得 {share} 个量子，与设备2的分流规则冲突。" if zh else
                            f" The cumulative blend requires {share} quanta on route 1, contradicting the split at machine 2.")
    if horizon is not None or deadline is not None:
        finish = _relaxed_finish(json.dumps(physical_ir(x), sort_keys=True, allow_nan=False))
        if finish is not None and finish > limit:
            limits = [("规划期", "planning horizon", horizon), ("硬截止", "hard deadline", deadline)]
            names = [cn if zh else en for cn, en, value in limits if value is not None and value < finish]
            explanation += (f"将{'、'.join(names)}延长至 {finish} 分钟可得到已复核的可行排程；不保证这是最小改动。" if zh else
                            f" Extending {' and '.join(names)} to {finish} minutes admits a checked schedule, not necessarily the smallest relaxation.")
    return facts.rstrip() + "\n\n" + instruction, explanation


@lru_cache(maxsize=64)
def _prove_infeasible(encoded: str) -> None:
    """Cache only successful proofs for an exact physical problem, never failures."""
    conflict = json.loads(encoded)
    validate_flow_instance(conflict)
    status = solve_flow_instance(conflict, time_limit_seconds=10)["status"]
    if status != "INFEASIBLE":
        raise ValueError(f"No CP-SAT infeasibility proof for proposed conflict: {status}")


def _change(x: dict, rng: random.Random, zh: bool, no_error: bool,
            finish: int | None = None) -> tuple[dict, str, str, str]:
    """Perturb one bound; provide a numerical certificate independent of solver status."""
    updated = copy.deepcopy(x)
    merge = updated["merge"]
    unit = Decimal(str(x["mass_quantum_kg"]))
    lot = Decimal(str(x["lot"]["quantity_kg"]))
    minima = merge["minimum_branch_startup_kg"]
    capacities = merge["input_buffer_capacity_kg"]
    branch = rng.choice(("branch_a", "branch_b"))
    name = ("支路1" if branch == "branch_a" else "支路2") if zh else (
        "route 1" if branch == "branch_a" else "route 2")
    minimum = Decimal(str(minima[branch]))
    cap = Decimal(str(capacities[branch]))
    # Capacity cannot be zero. For a zero or one-quantum startup requirement,
    # use a different conflict instead of constructing an invalid input.
    kinds = ["startup", "threshold"]
    # Never present a solver's automatic search estimate as a shop deadline.
    if explicit_horizon(x) is not None:
        kinds.append("iti")
    if finish is not None:
        kinds.append("deadline")
    if minimum > unit:
        kinds.append("capacity")
    kind = rng.choice(kinds)
    if kind == "deadline":
        first, work, bound = _earliest_finish(x)
        dt = finish if no_error else bound - 1
        if no_error and dt == x.get("deadline_minutes"):
            dt += 1
        updated["deadline_minutes"] = dt
        change = f"设备5的硬截止设为第 {dt} 分钟" if zh else f"set the machine 5 hard deadline to minute {dt}"
        evidence = (f"设备2不能早于第 {first} 分钟启动，至少还需三次交接，设备5至少加工 {work} 分钟，所以 {first}+3+{work}={bound} 已超过硬截止。"
                    if zh else f"Machine 2 starts no earlier than minute {first}. At least three handoffs and {work} minutes on machine 5 give {first}+3+{work}={bound}, beyond the hard deadline. ")
        fix = (f"恢复原有交付条件，或将本次硬截止调整为第 {finish} 分钟。" if zh else
               f"Restore the original delivery conditions, or set the new deadline to minute {finish}. ")
        return updated, change, evidence, fix
    if kind == "capacity":
        old = cap
        new = cap + unit if no_error else minimum - unit
        capacities[branch] = float(new)
        field = f"设备5的{name}输入缓冲容量" if zh else f"machine 5 input capacity for {name}"
        evidence = (f"启动时该支路至少需要 {minimum:g} kg，但上限仅为 {new:g} kg。" if zh else
                    f"Startup needs at least {minimum:g} kg on this feeder, but it can hold only {new:g} kg. ")
    elif kind == "startup":
        old = minimum
        new = max(Decimal(0), minimum - unit) if no_error else cap + unit
        minima[branch] = float(new)
        field = f"设备5启动前{name}的最低库存" if zh else f"machine 5 startup minimum for {name}"
        evidence = (f"启动时该支路要求 {new:g} kg，超过缓冲上限 {cap:g} kg。" if zh else
                    f"The {new:g} kg startup minimum exceeds this feeder's {cap:g} kg capacity. ")
    elif kind == "threshold":
        old = Decimal(str(merge["startup_threshold_kg"]))
        limit = min(lot, sum(Decimal(str(v)) for v in capacities.values()))
        new = max(Decimal(0), old - unit) if no_error else limit + unit
        merge["startup_threshold_kg"] = float(new)
        field = "设备5的总启动库存门槛" if zh else "combined machine 5 startup stock threshold"
        evidence = (f"受批量和两路缓冲总容量限制，启动库存至多 {limit:g} kg，低于要求的 {new:g} kg。" if zh else
                    f"The lot and combined buffers allow at most {limit:g} kg at startup, below {new:g} kg. ")
    else:
        old = Decimal(str(x["iti"]["min_start_lag_minutes"]))
        horizon = x["horizon_slots"] * x["slot_minutes"]
        new = max(Decimal(0), old - x["slot_minutes"]) if no_error else Decimal(horizon)
        updated["iti"]["min_start_lag_minutes"] = float(new)
        field = "设备1至设备2的最小启动间隔" if zh else "minimum machine 1 to machine 2 start lag"
        evidence = (f"设备1不可能早于时刻 0 启动，设备2只能在第 {horizon} 分钟或之后启动，已经到达规划期末边界，无法再加工。"
                    if zh else f"Machine 1 cannot start before zero. Machine 2 can start no earlier than minute "
                    f"{horizon}, the exclusive end of the horizon, leaving no processing slot. ")
    if old == new:
        # Some valid source instances use zero thresholds or zero lag.
        old, new = cap, cap + unit
        capacities[branch] = float(new)
        field = f"设备5的{name}输入缓冲容量" if zh else f"machine 5 input capacity for {name}"
        kind = "capacity"
    label = ("分钟" if zh else "min") if kind == "iti" else "kg"
    change = f"{field}改为 {new:g} {label}" if zh else f"set the {field} to {new:g} {label}"
    fix = f"把{field}恢复为 {old:g} {label}。" if zh else f"Restore the {field} to {old:g} {label}. "
    return updated, change, evidence, fix


def diagnosis_example(x: dict, plan: dict, language: str, rng: random.Random,
                      local: bool, no_error: bool) -> tuple[str, str]:
    """Prove a conflict or recheck a feasible witness under a revised requirement."""
    zh = language == "zh"
    finish = plan["completion_time_minutes"]
    updated, change, evidence, fix = _change(x, rng, zh, no_error, finish)
    validate_flow_instance(updated)
    if no_error:
        verdict = "可行（FEASIBLE）。" if zh else "Feasible (FEASIBLE). "
        explanation = ("原排程在新条件下逐槽复核通过，无需修复。" if zh else
                       "The original schedule passes all slot checks under the new condition. No repair is needed. ")
    else:
        key = json.dumps(physical_ir(updated), sort_keys=True, separators=(",", ":"), allow_nan=False)
        _prove_infeasible(key)
        verdict = "不可行（INFEASIBLE）。" if zh else "Infeasible (INFEASIBLE). "
        explanation = evidence + fix
    # Restoring the original condition restores the entire verified source.
    # The same witness also proves feasibility after a one-sided relaxation.
    valid, errors = validate_flow_solution(updated if no_error else x, plan)
    if not valid:
        raise ValueError(f"Proposed repair has no verified witness: {errors[:2]}")
    if zh:
        instruction = f"最新要求：{change}，以此变更为准，其他条件不变。判断是否可行，给出依据；有冲突时提出一项可行修复。"
        witness = f"经复核，{'此条件下' if no_error else '修复后'}存在 {finish} 分钟完工的排程。"
    else:
        instruction = (f"Latest update: {change}. This overrides that one condition only. Determine feasibility, "
                       "justify your answer and propose a feasible repair if needed.")
        witness = f"A checked schedule {'under the update' if no_error else 'after repair'} finishes in {finish} minutes."
    answer = verdict + explanation + witness
    if not local:
        instruction += ("附上可行条件下各设备的启动槽号与两支路累计质量。" if zh else
                        " Include each machine's first slot and both branch totals for the feasible case.")
        summary = {key: plan[key] for key in ("first_processing_slot", "branch_a_total_kg", "branch_b_total_kg")}
        answer += "\n\n```json\n" + json.dumps(summary, sort_keys=True, ensure_ascii=False) + "\n```"
    return instruction, answer
