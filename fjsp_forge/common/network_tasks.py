"""Checked derivative tasks for networks with one or more independent orders."""

import copy
import random
from functools import lru_cache

from .training import compact


def _block(data):
    return "\n\n```json\n" + compact(data) + "\n```"


def source_diagnosis(x, facts, language):
    zh = language == "zh"
    ask = ("判断该网络中所有订单能否按要求完成，并说明依据。" if zh else
           "Can all orders be completed under these constraints? Explain the evidence.")
    verdict = ("不可行。CP-SAT 的两套模型均证明给定条件无解。" if zh else
               "Infeasible. CP-SAT proved the constraints infeasible in both formulations.")
    for order in x["orders"]:
        limits = [t for t in (x["horizon_slots"], order["deadline"]) if t is not None]
        if limits and min(limits) <= order["release"]:
            j = order["id"]
            verdict += (f"订单 {j} 的释放时刻不早于可用期限，连一个加工槽都没有。" if zh else
                        f" Order {j} is released no earlier than its limit, leaving no processing slot.")
    return facts.rstrip() + "\n\n" + ask, verdict


@lru_cache(maxsize=32)
def _prove_conflict(data):
    import json
    from ..network import solve_checked
    if solve_checked(json.loads(data), time_limit=15)["status"] != "INFEASIBLE":
        raise ValueError("Network deadline conflict not confirmed")


def _deadline(x, solution, selected, lang, control):
    from ..network import validate_solution
    zh = lang == "zh"
    order = x["orders"][selected]
    j, release = order["id"], order["release"]
    finish = solution["completion_by_order"][j]
    revised = copy.deepcopy(x)
    deadline = finish if control else release
    revised["orders"][selected]["deadline"] = deadline
    prompt = (f"将订单 {j} 的硬截止设为第 {deadline} 分钟，其他条件不变。是否可行？如无解，请给出可行的调整。" if zh else
              f"Set the hard deadline of order {j} to minute {deadline} and leave all else fixed. Is it feasible? Suggest a fix if needed.")
    if control:
        conclusion = "可行。" if zh else "Feasible. "
    else:
        _prove_conflict(compact(revised))
        conclusion = (f"不可行。订单 {j} 在第 {release} 分钟才释放，至少需要一个生产槽。将截止放宽至第 {finish} 分钟。" if zh else
                      f"Infeasible. Order {j} cannot finish at release {release}; at least one slot is needed. Set the deadline to {finish}. ")
    revised["orders"][selected]["deadline"] = finish
    if not validate_solution(revised, solution)[0]:
        raise ValueError("No witness for proposed deadline")
    return prompt, conclusion + (f"复核排程中 {j} 在第 {finish} 分钟完成。" if zh else
                                 f"A checked plan completes {j} at minute {finish}.")


def make_example(task, instance, solution, language, seed, *, local, no_error, held_out=False):
    from ..network import physical_ir, validate_solution, program
    from generators.FJSP.corrections import _patch
    x = physical_ir(instance)
    zh = language == "zh"
    idx = random.Random(seed).randrange(len(x["orders"]))
    order = x["orders"][idx]
    j = order["id"]
    if task == "infeasibility":
        return _deadline(x, solution, idx, language, no_error)
    if task == "code_repair":
        # The order must reach the unique sink in full; increasing every
        # sink total by one quantum contradicts the conserved raw supply.
        source = program(x, language).strip()
        clause = "m.add(P[j, s][h] == (sum(D[j, e][h] for e in out) if out else cap(J[j]['quantity_kg'])))"
        if source.count(clause) != 1:
            raise ValueError("Missing or ambiguous network sink constraint")
        correct = clause if local else source
        bad = clause.replace("else cap(", "else 1 + cap(")
        candidate = correct if no_error else correct.replace(clause, bad)
        reason = ("各订单必须守恒。终点累计加工量多算了 1 个 0.1 kg 量子。" if zh else
                  "Conserve each order. The sink incorrectly requires one extra 0.1 kg quantum.")
        label = "约束" if local else "完整程序"
        item = "constraint" if local else "full program"
        prompt = (f"核对并返回正确的{label}。P 是累计加工量，D 是累计发料量，out 是出边，cap 将 kg 转为整数个 0.1 kg。" if zh else
                  f"Check and return the correct {item}. P and D are cumulative processing and dispatch, out lists outbound edges, cap converts kg to quanta.")
        suffix = "\n\n```python\n{}\n```"
        query, answer = prompt + suffix.format(candidate), suffix.format(correct)
    else:
        data = task == "data_repair"
        target = x if data else solution
        candidate = copy.deepcopy(target)
        if data:
            release = order["release"]
            if not no_error:
                candidate["orders"][idx]["release"] = release + 1
            reason = (f"订单 {j} 的释放时刻应为 {release}。" if zh else f"Order {j} is released at {release}.")
        else:
            finish = solution["completion_by_order"][j]
            if not no_error:
                candidate["completion_by_order"][j] += 1
                if validate_solution(x, candidate)[0]:
                    raise ValueError("Network plan mutation escaped validation")
            reason = (f"订单 {j} 的末个成品加工槽右端点为 {finish}。" if zh else
                      f"The final sink slot of {j} ends at {finish}.")
        edits = _patch(candidate, target)
        if bool(edits) == no_error:
            raise ValueError("Network correction does not match control status")
        label = ("生产参数" if data else "排程") if zh else ("inputs" if data else "schedule")
        form = "JSON Patch" if local else ("完整 JSON" if zh else "complete JSON")
        prompt = (f"核对候选{label}，说明依据并返回{form}；正确时不修改。" if zh else
                  f"Audit the candidate {label}, explain and return {form}. Preserve correct input.")
        query, answer = prompt + _block(candidate), _block(edits if local else target)
    if no_error:
        reason = "符合题设，无需修改。" if zh else "No change is needed."
    return query, reason + answer
