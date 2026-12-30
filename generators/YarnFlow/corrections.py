"""Create bilingual yarn-flow repair examples from a verified source pair."""

from __future__ import annotations

import copy
import json
import random
from decimal import Decimal
from functools import lru_cache

from fjsp_forge.yarn_flow.modeling import STAGES, validate_flow_instance, validate_flow_solution
from fjsp_forge.yarn_flow.texts import physical_ir

from .code_repairs import code_example
from .infeasibility import diagnosis_example


def _json(data: object) -> str:
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


@lru_cache(maxsize=16)
def _check_plan(instance_json: str, plan_json: str) -> tuple[bool, tuple[str, ...]]:
    """Share checks across language and answer views without trusting object identity."""
    ok, issues = validate_flow_solution(json.loads(instance_json), json.loads(plan_json))
    return ok, tuple(issues[:2])


def _plus(value: float, step: float) -> float:
    return float(Decimal(str(value)) + Decimal(str(step)))


def _parameter_edit(x: dict, rng: random.Random, zh: bool) -> tuple[tuple, float, str]:
    """Pick one visible physical quantity, never a seed, ID or solution value."""
    unit = x["mass_quantum_kg"]
    dt = x["slot_minutes"]
    stage = rng.choice(STAGES)
    edge_index = rng.randrange(len(x["edges"]))
    edge = x["edges"][edge_index]
    branch = rng.choice(("branch_a", "branch_b"))
    choices = [
        (("lot", "quantity_kg"), 2 * unit, "批量（kg）", "lot mass (kg)"),
        (("stages", stage, "rate_kg_per_hour"), 60 * unit / dt, "设备吞吐率（kg/h）", "machine rate (kg/h)"),
        (("iti", "min_start_lag_minutes"), dt, "两台设备的最小启动间隔（分钟）", "minimum start lag (min)"),
        (("edges", edge_index, "transfer_delay_minutes"), dt, "转运时延（分钟）", "transfer delay (min)"),
        (("edges", edge_index, "transit_capacity_kg"), unit, "在途容量（kg）", "in-transit capacity (kg)"),
        (("merge", "minimum_branch_startup_kg", branch), unit, "支路最低启动库存（kg）", "branch startup stock (kg)"),
        (("merge", "input_buffer_capacity_kg", branch), unit, "汇流缓冲容量（kg）", "merge buffer capacity (kg)"),
        (("merge", "startup_threshold_kg"), unit, "汇流总启动门槛（kg）", "total startup threshold (kg)"),
    ]
    if edge.get("transport_rate_kg_per_hour") is not None:
        choices.append((("edges", edge_index, "transport_rate_kg_per_hour"), 60 * unit / dt,
                        "转运吞吐率（kg/h）", "transport rate (kg/h)"))
    if x["split"]["mode"] == "bounded" and x["split"]["branch_a_max_percent"] < 99:
        choices.append((("split", "branch_a_max_percent"), 1, "支路 A 分流上限（%）", "branch A share limit (%)"))
    for key, cn, en in (("setup_times", "首次准备时长", "first setup duration"),
                        ("restart_times", "重启时长", "restart duration"),
                        ("machine_available_from", "最早可用时刻", "availability time")):
        for owner in sorted(x.get(key, {})):
            choices.append(((key, owner), 1, f"{owner} 的{cn}（分钟）", f"{en} of {owner} (min)"))
    for key, cn, en in (("release_time_minutes", "原料可用时刻", "raw lot release"),
                        ("due_date_minutes", "软交期", "soft due date"),
                        ("deadline_minutes", "硬截止时刻", "hard deadline")):
        if x.get(key) is not None:
            choices.append(((key,), 1, f"{cn}（分钟）", f"{en} (min)"))
    if x.get("shift_calendar"):
        choices.append((("shift_calendar", 0, 1), 1, "首段车间休息结束时刻（分钟）", "first break end (min)"))
    for owner in sorted(x.get("downtimes", {})):
        if x["downtimes"][owner]:
            choices.append((("downtimes", owner, 0, 1), 1, f"{owner} 首段停机结束时刻（分钟）",
                            f"first maintenance end on {owner} (min)"))
    if x.get("shared_resources", {}).get("operators") is not None:
        choices.append((("shared_resources", "operators"), 1, "操作员人数", "number of operators"))
    path, step, cn, en = rng.choice(choices)
    old = _read(x, path)
    if old > step and rng.choice((True, False)) and path[0] not in ("split", "shift_calendar", "downtimes"):
        step = -step
    value = _plus(old, step)
    return path, int(value) if value.is_integer() else value, cn if zh else en


def _read(obj: dict, path: tuple):
    for key in path:
        obj = obj[key]
    return obj


def _schedule_edit(x: dict, plan: dict, rng: random.Random, zh: bool) -> tuple[tuple, float, str]:
    """Inject a one-cell error with a quantity independently implied by the other cells."""
    unit = x["mass_quantum_kg"]
    kind = rng.choice(("processing", "departure", "consume", "start", "total", "finish"))
    if kind == "start":
        stage = rng.choice(STAGES)
        first = min(row["slot"] for row in plan["processing_kg_per_slot"][stage] if row["kg"] > 0)
        bad = first + 1 if first + 1 < plan["completion_time_minutes"] else first - 1
        reason = (f"{stage} 第一个正加工量出现在槽 {first}。" if zh else
                  f"The first positive processing quantity on {stage} occurs in slot {first}.")
        return ("first_processing_slot", stage), bad, reason
    if kind == "finish":
        last = max(row["slot"] for row in plan["processing_kg_per_slot"]["stage5"] if row["kg"] > 0)
        dt = x["slot_minutes"]
        reason = (f"设备5最后加工槽为 {last}，完工时间应为 ({last}+1)×{dt} 分钟。" if zh else
                  f"Machine 5 last processes in slot {last}, so completion is ({last}+1)×{dt} minutes.")
        return ("completion_time_minutes",), last * dt, reason
    if kind == "total":
        branch = rng.choice(("branch_a", "branch_b"))
        key = f"{branch}_total_kg"
        route = f"stage2->{branch}_stage3"
        total = sum(Decimal(str(r["kg"])) for r in plan["departures_kg_per_slot"][route])
        reason = (f"沿 {route} 的全部发料量合计 {total:g} kg。" if zh else
                  f"Dispatches on {route} sum to {total:g} kg.")
        return (key,), _plus(plan[key], unit), reason

    if kind == "processing":
        field, key = "processing_kg_per_slot", rng.choice(STAGES)
        basis = f"{key} 的应加工总量" if zh else f"required processing total for {key}"
    elif kind == "departure":
        field = "departures_kg_per_slot"
        key = rng.choice(sorted(plan[field]))
        basis = f"{key} 的应发料总量" if zh else f"required dispatch total on {key}"
    else:
        field = "stage5_consumption_by_branch_kg_per_slot"
        key = rng.choice(sorted(plan[field]))
        basis = f"{key} 向设备5提供的总量" if zh else f"mass supplied to machine 5 by {key}"
    branch = next((b for b in ("branch_a", "branch_b") if b in key), None)
    total = plan[branch + "_total_kg"] if branch else x["lot"]["quantity_kg"]
    rows = plan[field][key]
    index = rng.randrange(len(rows))
    row = rows[index]
    remainder = sum((Decimal(str(r["kg"])) for i, r in enumerate(rows) if i != index), Decimal(0))
    if Decimal(str(total)) - remainder != Decimal(str(row["kg"])):
        raise ValueError("Cannot reconstruct the original dose from the mass balance")
    bad = _plus(row["kg"], -unit if row["kg"] > unit and rng.choice((True, False)) else unit)
    reason = (f"{basis}为 {total:g} kg，其余槽合计 {remainder:g} kg。根据守恒，槽 {row['slot']} 应取两者之差。"
              if zh else f"The {basis} is {total:g} kg. The other slots sum to {remainder:g} kg; "
              f"mass balance fixes slot {row['slot']} at the difference.")
    return (field, key, index, "kg"), bad, reason


def _json_example(task: str, x: dict, solution: dict, rng: random.Random,
                  zh: bool, local: bool, no_error: bool) -> tuple[str, str]:
    data = task == "data_repair"
    if data:
        original = physical_ir(x)
        intro = ("核对候选物理参数与题面。" if zh else "Check the candidate physical inputs against the problem. ")
    else:
        original = {k: v for k, v in solution.items() if k not in {"solver_wall_time_seconds", "independent_validation"}}
        intro = ("核对候选排程；时间槽从 0 编号，未列出的槽质量为零。" if zh else
                 "Audit the candidate schedule. Slots start at zero; unlisted quantities are zero. ")
    if local:
        instruction = ("如有错误，请用证据说明并给出 JSON Patch；无错则说明并返回空数组。" if zh else
                       "Explain any discrepancy with evidence and supply a JSON Patch. If correct, explain and return [].")
    else:
        instruction = ("说明核查依据并返回完整的正确 JSON；如无错误则原样保留。" if zh else
                       "Explain the checks and return the complete corrected JSON. Preserve a correct candidate unchanged.")
    candidate = copy.deepcopy(original)
    patch = []
    if no_error:
        if data:
            reason = ("候选参数与题面一致，批量、设备速率、启动条件和转运约束均无需修改。" if zh else
                      "The lot, rates, startup conditions and transfer constraints match the problem. No change is needed.")
        else:
            reason = ("排程通过了流量、库存、时序和完工时间复核，无需修改。" if zh else
                      "Flow, inventory, timing and completion checks pass. No change is needed.")
    else:
        path, wrong, evidence = _parameter_edit(original, rng, zh) if data else _schedule_edit(x, original, rng, zh)
        right = _read(original, path)
        if right == wrong:
            raise ValueError("A repair must change the selected quantity")
        _read(candidate, path[:-1])[path[-1]] = wrong
        pointer = "/" + "/".join(map(str, path))
        patch = [{"op": "replace", "path": pointer, "value": right}]
        if data:
            evidence = (f"题面给出的{evidence}是 {right:g}。" if zh else
                        f"The specified {evidence} is {right:g}. ")
        elif _check_plan(_json(x), _json(candidate))[0]:
            raise ValueError("A schedule mutation passed the independent checker")
        reason = evidence + (f"将 `{pointer}` 从 {wrong:g} 改为 {right:g}，其他字段不变。" if zh else
                             f" Replace `{pointer}` from {wrong:g} with {right:g}; leave other fields unchanged.")
    prompt = f"{intro}{instruction}\n\n```json\n{_json(candidate)}\n```"
    return prompt, f"{reason}\n\n```json\n{_json(patch if local else original)}\n```"


def make_example(task: str, instance: dict, solution: dict, language: str, seed: int,
                 *, local: bool = False, no_error: bool = False, held_out: bool = False) -> tuple[str, str]:
    """Return a task suffix and its answer, with the same edit across languages and views."""
    if language not in {"zh", "en"} or task not in {"data_repair", "schedule_repair", "code_repair", "infeasibility"}:
        raise ValueError("Unsupported yarn-flow task or language")
    validate_flow_instance(instance)
    ok, issues = _check_plan(_json(instance), _json(solution))
    if not ok or solution.get("status") != "OPTIMAL":
        raise ValueError(f"A verified optimal source schedule is required: {issues[:2]}")
    rng = random.Random(seed)
    if task == "code_repair":
        return code_example(instance, solution, language, rng, local, no_error, held_out)
    if task == "infeasibility":
        return diagnosis_example(instance, solution, language, rng, local, no_error)
    return _json_example(task, instance, solution, rng, language == "zh", local, no_error)
