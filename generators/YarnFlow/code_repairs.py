"""Produce single-constraint edits witnessed by an independently checked schedule."""

from __future__ import annotations

import ast
import math
import random
from dataclasses import dataclass
from decimal import Decimal

from fjsp_forge.yarn_flow.calendar import policy
from fjsp_forge.yarn_flow.program import build_standalone_flow_code


@dataclass(frozen=True)
class _Rule:
    correct: str
    candidate: str
    meaning: str
    witness: str
    original_ok: bool
    candidate_ok: bool


def _rules(x: dict, plan: dict, zh: bool) -> list[_Rule]:
    """Evaluate the two sides on exact quanta, not on a changed solver objective."""
    unit = Decimal(str(x["mass_quantum_kg"]))

    def quanta(value: float) -> int:
        return int(round(Decimal(str(value)) / unit))

    q = quanta(x["lot"]["quantity_kg"])
    a, b = (quanta(plan[f"branch_{k}_total_kg"]) for k in ("a", "b"))
    first = plan["first_processing_slot"]
    start1, start2 = first["stage1"], first["stage2"]
    iti = math.ceil(x["iti"]["min_start_lag_minutes"] / x["slot_minutes"])
    process = plan["processing_kg_per_slot"]
    rows = process["stage1"]
    last = max(r["slot"] for r in rows)
    light = min(rows, key=lambda r: r["kg"])
    load = quanta(light["kg"])
    rate = quanta(Decimal(str(x["stages"]["stage1"]["rate_kg_per_hour"])) * x["slot_minutes"] / 60)
    branch_rows = process["branch_a_stage3"]
    processed = sum(quanta(r["kg"]) for r in branch_rows)
    rules = [
        _Rule("m.add(a+b == Q)", "m.add(a+a == Q)",
              "两支路的量分别为 a、b，二者之和才是整批 Q。" if zh else
              "The two distinct branch amounts a and b must sum to the lot Q.",
              f"a={a}, b={b}, Q={q}; a+b={a+b}, a+a={a+a}", a+b == q, a+a == q),
        _Rule("m.add(P[s][H] == amounts[s])", "m.add(P[s][H] == Q)",
              "支路设备只加工本路分配量，不加工整批物料。" if zh else
              "A branch machine handles its own allocation, not the whole lot.",
              f"s=branch_a_stage3, P[s][H]={processed}, amounts[s]={a}, Q={q}", processed == a, processed == q),
        _Rule('m.add(start["stage2"] >= start["stage1"]+iti)',
              'm.add(start["stage1"] >= start["stage2"]+iti)',
              "ITI 限制设备2相对于设备1的最早启动时刻，不能颠倒两台设备。" if zh else
              "ITI delays machine 2 relative to machine 1, not the reverse.",
              f"start[stage1]={start1}, start[stage2]={start2}, iti={iti}",
              start2 >= start1+iti, start1 >= start2+iti),
        # A reversed inequality would allow p=0 under flexible pauses. Equality
        # excludes a partial dose for *both* possible values of the run flag.
        _Rule("m.add(q[s][t] <= R[s]*p)", "m.add(q[s][t] == R[s]*p)",
              "R 是每槽加工上限；运行时可低于额定速率。等式只允许零加工或满速加工。" if zh else
              "R is a per-slot cap. A run may be below capacity. Equality permits only zero or a full dose.",
              f"s=stage1, t={light['slot']}, q[s][t]={load}, R[s]={rate}, p=1", 0 < load <= rate, load in (0, rate)),
    ]
    if release := x.get("release_time_minutes"):
        rules.append(_Rule("m.add(start[s]>=release)", "m.add(start[s]<release)",
                           "原料可用时刻是设备1首次加工的下界，而非严格上界。" if zh else
                           "Release is a lower bound on the first production of machine 1, not a strict upper bound.",
                           f"s=stage1, start[s]={start1}, release={release}", start1 >= release, start1 < release))
    if (deadline := x.get("deadline_minutes")) is not None:
        finish = plan["completion_time_minutes"]
        rules.append(_Rule('m.add(end["stage5"]<=x["deadline_minutes"])',
                           'm.add(end["stage5"]>x["deadline_minutes"])',
                           "硬截止是设备5完工的最晚时刻，不能要求逾期。" if zh else
                           "Machine 5 must complete by the hard deadline, not after it.",
                           f"end[stage5]={finish}, deadline_minutes={deadline}", finish <= deadline, finish > deadline))
    if policy(x) == "non_interruptible" or (policy(x) == "calendar_only" and not (
            x.get("shift_calendar") or x.get("downtimes"))):
        span = last + 1 - start1
        rules.append(_Rule("m.add(sum(running[s]) == end[s]-start[s])",
                           "m.add(sum(running[s]) == end[s]-start[s]+1)",
                           "结束边界不属于加工区间，连续加工槽数等于结束边界减起始槽号。" if zh else
                           "The end boundary is exclusive. A continuous run spans end minus start slots.",
                           f"s=stage1, start={start1}, end={last+1}, sum(running[s])={len(rows)}",
                           len(rows) == span, len(rows) == span+1))
    if x["assumptions"]["require_pipeline_overlap"]:
        dose = next((quanta(r["kg"]) for r in rows if r["slot"] == start2), 0)
        rules.append(_Rule('m.add(q["stage1"][t] >= first["stage2"][t])',
                           'm.add(q["stage1"][t] <= first["stage2"][t])',
                           "设备2初次加工时，设备1必须至少加工一个质量量子，而非至多一个。" if zh else
                           "Machine 1 must process at least one quantum when machine 2 starts, not at most one.",
                           f"t={start2}, q[stage1][t]={dose}, first[stage2][t]=1", dose >= 1, dose <= 1))
    consumption = plan["stage5_consumption_by_branch_kg_per_slot"]
    doses = {k: {r["slot"]: quanta(r["kg"]) for r in consumption[f"branch_{k}_stage4"]} for k in ("a", "b")}
    slot = next((t for t in sorted(set(doses["a"]) | set(doses["b"]))
                 if doses["a"].get(t, 0) != doses["b"].get(t, 0)), None)
    if slot is not None:
        ca, cb = (doses[k].get(slot, 0) for k in ("a", "b"))
        merged = next(quanta(r["kg"]) for r in process["stage5"] if r["slot"] == slot)
        rules.append(_Rule('m.add(q["stage5"][t] == consume["a"][t]+consume["b"][t])',
                           'm.add(q["stage5"][t] == consume["b"][t]+consume["b"][t])',
                           "汇流量必须计入两路消费量各一次，不能把同一路重复计入。" if zh else
                           "The merge must count each feeder once, not the same feeder twice.",
                           f"t={slot}, q[stage5][t]={merged}, consume[a][t]={ca}, consume[b][t]={cb}",
                           merged == ca+cb, merged == cb+cb))
    return [rule for rule in rules if rule.original_ok and not rule.candidate_ok]


def code_example(x: dict, plan: dict, language: str, rng: random.Random,
                 local: bool, no_error: bool, held_out: bool = False) -> tuple[str, str]:
    """Edit a unique line of a trusted template. Never execute arbitrary candidate text."""
    zh = language == "zh"
    rules = _rules(x, plan, zh)
    # Double-counting a feeder is a held-out error mode, not an easy training token.
    reserved = [r for r in rules if 'consume["b"]' in r.correct]
    if held_out and reserved and rng.random() < 0.5:
        rule = rng.choice(reserved)
    else:
        rule = rng.choice([r for r in rules if r not in reserved])
    program = build_standalone_flow_code(x, language).rstrip()
    if program.count(rule.correct) != 1:
        raise ValueError(f"Missing or ambiguous yarn constraint: {rule.correct}")
    source = rule.correct if local else program
    candidate = source if no_error else source.replace(rule.correct, rule.candidate, 1)
    if not no_error and ast.dump(ast.parse(candidate)) == ast.dump(ast.parse(source)):
        raise ValueError("A program repair must change the syntax tree")
    unit = x["mass_quantum_kg"]
    if zh:
        scope = "这条约束" if local else "这个完整程序"
        instruction = (f"请核对{scope}是否符合题意，说明依据并返回修正后的{scope}，正确时原样保留。"
                       f"质量变量以 {unit:g} kg 为一个量子，槽号从 0 开始。")
        context = ("a、b 是两支路分配量，Q 是批量，P[s][H] 是设备 s 到期末边界 H 的累计加工量，"
                   "amounts[s] 为其应加工量。q 为逐槽加工量，R 为每槽上限，consume 为设备5分路消费量。"
                    "start、end 是起始和结束边界，running、p 表示运行，first 表示首个正加工槽，iti 以槽计。"
                    "release 是设备1的原料释放时刻，x 是输入条件，deadline_minutes 是硬截止。")
        verdict = "约束与题意一致，无需修改。" if no_error else "候选约束会排除合法排程，应修正。"
        evidence = f"一份已验算的可行排程满足 `{rule.witness}`。"
    else:
        scope = "constraint" if local else "complete program"
        instruction = (f"Audit this {scope} against the problem. Explain and return the corrected {scope}; "
                       f"preserve it if correct. Mass variables count {unit:g} kg quanta and slots start at zero.")
        context = ("a and b are branch allocations, Q is lot mass, P[s][H] is cumulative processing at horizon H, "
                   "and amounts[s] is the allocation to s. q denotes processing, R per-slot capacity and consume "
                   "the two machine-5 feeder withdrawals. start/end are boundaries, running and p are activity "
                   "flags, first marks initial processing and iti is measured in slots. Release (release) applies "
                   "to machine 1, x holds the inputs and deadline_minutes is the hard deadline.")
        verdict = "The constraint matches the specification; no change is needed. " if no_error else (
            "The candidate excludes a valid schedule and must be corrected. ")
        evidence = f" A verified feasible schedule gives `{rule.witness}`."
    prompt = instruction + ("\n" + context if local else "") + f"\n\n```python\n{candidate}\n```"
    return prompt, f"{verdict}{rule.meaning}{evidence}\n\n```python\n{source}\n```"
