"""Bilingual tool conversations with source-bound, independently replayable inputs."""

from __future__ import annotations

from pathlib import Path

from ..common.codec import compress_solution, expand_solution
from ..common.dataset_io import parse_json, unpack_id
from ..common.splitting import DIFFICULTIES, SPLITS, difficulty, digest, source_keys
from ..common.training import LANGUAGES, compact, physical_ir
from ..common.validation import check_solution
from .engine import (ANALYSIS_TASKS, EVENT_TASKS, FAMILIES, _event, _machines, _objective,
                     _still_feasible, _upgrade, analyze_cpsat, classify_effect, solve_experiments)
from .history import frozen_state, verify_history


def source_identity(example: dict) -> tuple[str, str, str, str]:
    """Only a checked example may donate its split and its physical lineage."""
    family, split = example.get("family"), example.get("split")
    if family not in FAMILIES or split not in SPLITS:
        raise ValueError("Expected an exported FJSP or YarnFlow example with a known split")
    x = example.get("instance")
    group, key = source_keys(family, x)
    if key != example.get("id") or group != example.get("group", group):
        raise ValueError("Example ID does not match the physical problem")
    level = difficulty(family, x)
    views = example.get("records", {})
    if not isinstance(views, dict):
        raise ValueError("Invalid source record mapping")
    for language, mapping in views.items():
        if language not in LANGUAGES or not isinstance(mapping, dict):
            raise ValueError("Invalid source language or record mapping")
        for record in mapping.values():
            parts = record.split(".") if isinstance(record, str) else []
            if (len(parts) not in (7, 8) or parts[:3] != [family, group, key] or parts[4] != language
                    or len(parts) == 8 and parts[7] != level):
                raise ValueError("Example does not match its original record group")
    return family, group, key, level


def _instruction(family, task, zh, options):
    if task in EVENT_TASKS:
        cut, machine = options["cut"], options["machine"]
        span = f"[{cut},{cut + options['duration']})"
        event = (f"{machine} 停机" if machine else "全车间休息") if zh else (
            f"an outage on {machine}" if machine else "a shop-wide break")
        if task == "rescheduling":
            return (f"现在是时刻 {cut}，新增{event}时段 {span}。冻结此前已执行的全部工作和物料流，"
                    "继承在制、库存和在途物料（如有），重排剩余生产。" if zh else
                    f"At time {cut} add {event} during {span}. Freeze all earlier work and material flows, "
                    "carry over WIP, inventory and transfers in transit where applicable, then reschedule.")
        return (f"假设生产前已知新增{event}时段 {span}，其他要求不变。从头重排，判断原计划是否仍可执行，"
                "比较最优主目标并给出新方案；无解时说明。" if zh else
                f"Suppose {event} during {span} was known in advance. Keep all other conditions. Replan from "
                "scratch, check the original plan, compare primary optima and provide a schedule or infeasibility.")
    if family == "YarnFlow":
        rule = "将一台设备的最大吞吐率增加 6 kg/h" if zh else "raise one machine's rate by 6 kg/h"
    else:
        rule = ("将一台机器上各可选工序的纯加工时长各减少 1 个时间单位（最低为 1），准备时长不变" if zh else
                "reduce every eligible processing duration on one machine by one tick (minimum one), leaving setup unchanged")
    request = (("请选出至多一台值得升级的设备，并给出相应排程。" if zh else
                "Recommend at most one investment and give the corresponding schedule.")
               if task == "improvement" else
               ("列出单机提速对主目标的边际影响和收益最大的设备，不预设唯一瓶颈。" if zh else
                "List marginal effects on the primary objective and the most beneficial machines. Do not assume a unique bottleneck."))
    return (f"每次只{rule}，逐台独立试算。{request}" if zh else
            f"Run a separate trial for each machine: {rule}. {request}")


def _intro(task, zh):
    if task == "rescheduling":
        return ("我会固定已经执行的部分，让 CP-SAT 只重排剩余生产。" if zh else
                "I will freeze the executed prefix and use CP-SAT to reschedule only the remaining work.")
    if task in EVENT_TASKS:
        return ("我会复算原计划，加入指定时段，再检查排程和主目标。" if zh else
                "I will re-solve the baseline, apply the new interval and check the schedule and primary objective.")
    return ("我会用 CP-SAT 分别求解原题和每项单机改造，比较主目标。" if zh else
            "I will solve the baseline and each single-machine upgrade with CP-SAT and compare primary objectives.")


def _answer(task, zh, result):
    if task in EVENT_TASKS:
        labels = {
            "unchanged": ("原排程仍可行，最优主目标不变", "The original plan remains feasible and the primary optimum is unchanged"),
            "schedule_changed": ("原排程不可行，但重排后主目标不变", "The old plan is invalid but replanning preserves the primary optimum"),
            "objective_changed": ("主目标最优值发生变化", "The primary optimum changes"),
            "infeasible": ("CP-SAT 证明新条件下无解", "CP-SAT proved infeasibility under the new conditions"),
        }
        text = labels[result["effect"]][0 if zh else 1]
        if result["status"] == "INFEASIBLE":
            text += "。" if zh else "."
        if result["status"] == "OPTIMAL":
            change = f"{result['baseline']} → {result['objective']} ({result['delta']:+d})"
            text += f"：{change}。" if zh else f": {change}."
            if task == "rescheduling":
                cut = result["freeze_until"]
                text += (f"已核对 [0,{cut}) 的执行记录，未改动历史。" if zh else
                         f" The executed trace on [0,{cut}) was checked and is unchanged.")
    else:
        winners, gain = ", ".join(result["best_machines"]), result["gain"]
        if winners:
            text = (f"本次单机改造试算中，最大主目标降幅为 {gain}，对应设备：{winners}。" if zh else
                    f"The largest primary-objective reduction in the single-machine trials is {gain}, achieved by: {winners}.")
            if task == "improvement":
                selected = result["selected_machine"]
                text += f"建议升级 {selected}。" if zh else f" Upgrade {selected}."
        else:
            text = ("本次逐台试算均未改善主目标，建议保持原配置。" if zh else
                    "No tested single-machine change improves the primary objective. Retain the original configuration.")
    return text + "\n\n```json\n" + compact(result) + "\n```"


def _request(family, task, zh, payload, options):
    call = compact({"name": "analyze_cpsat", "arguments": {"family": family, "task": task, **options}})
    prompt = _instruction(family, task, zh, options)
    if family == "YarnFlow":
        prompt += ("质量序列为 [起始槽, 逐分钟整数数组]，每个量子为 0.1 kg。" if zh else
                   " Mass series use [start slot, integer minute vector], in units of 0.1 kg.")
    prompt += ("请调用 analyze_cpsat，收到求解器结果后再回答。" if zh else
               " Call analyze_cpsat and wait for the solver result before answering.")
    prompt += "\n\n```json\n" + compact(payload) + "\n```"
    return [{"role": "user", "content": prompt},
            {"role": "assistant", "content": _intro(task, zh) + "\n\n<tool_call>\n" + call + "\n</tool_call>"}]


def _messages(family, task, language, payload, result):
    zh = language == "zh"
    options = {}
    if task in EVENT_TASKS:
        start, end = result["event"]["window"]
        options = {"cut": start, "duration": end - start, "machine": result["event"]["machine"]}
    return [*_request(family, task, zh, payload, options),
            {"role": "tool", "content": compact(result)},
            {"role": "assistant", "content": _answer(task, zh, result)}]


def _payload(prompt):
    return parse_json(prompt.split("\n\n```json\n", 1)[1].removesuffix("\n```"))


def run_analysis_tool(request: list[dict], *, time_limit=30) -> dict:
    """Accept a validated two-message request and invoke only the trusted analysis engine."""
    try:
        payload = _payload(request[0]["content"])
        call = parse_json(request[1]["content"].split("<tool_call>\n")[1].split("\n</tool_call>")[0])
        args = call["arguments"].copy()
        family, task = args.pop("family"), args.pop("task")
        if family not in FAMILIES or task not in ANALYSIS_TASKS:
            raise ValueError("Unsupported analysis request")
        event = task in EVENT_TASKS
        if (set(args) != ({"cut", "duration", "machine"} if event else set())
                or set(payload) != ({"instance", "history"} if event else {"instance"})
                or physical_ir(family, payload["instance"]) != payload["instance"]):
            raise ValueError("Unexpected analysis inputs")
        if not any(request == _request(family, task, zh, payload, args) for zh in (True, False)):
            raise ValueError("The analysis call does not match the approved request")
        result = analyze_cpsat(family, task=task, **args, **payload, time_limit=time_limit)
        return {"role": "tool", "content": compact(result)}
    except (TypeError, IndexError, AttributeError, KeyError) as exc:
        raise ValueError("Malformed analysis request") from exc


def generate_analysis(example: dict, tasks=ANALYSIS_TASKS, languages=LANGUAGES, **options) -> list[dict]:
    """Generate independent analysis rows. The original bank is never modified."""
    if not languages or set(languages) - set(LANGUAGES) or len(set(languages)) != len(languages):
        raise ValueError("Expected distinct output languages")
    family, group, key, level = source_identity(example)
    instance = example["instance"]
    history = {k: v for k, v in expand_solution(example["solution"]).items() if k != "solver_wall_time_seconds"}
    results = solve_experiments(family, instance, tasks, history=history, **options)
    rows = []
    for task, result in results.items():
        payload = {"instance": physical_ir(family, instance)}
        if task in EVENT_TASKS:
            payload["history"] = compress_solution(history)
        for lang in languages:
            messages = _messages(family, task, lang, payload, result)
            rid = f"{family}.{group}.{key}.{task}.{lang}.main.{digest(messages)}.{level}"
            split = example["split"]
            row = {"id": rid, "split": split, "difficulty": level, "messages": messages,
                   "lineage": digest([rid, split])}
            validate_analysis(row)
            rows.append(row)
    return rows


def _check_result(family, task, x, payload, result):
    if (result["solver"] != "CP-SAT" or result["objective_type"] != x["objective"]
            or result["time_unit"] != x["time_unit"] or type(result["baseline"]) is not int):
        raise ValueError("Analysis output does not match the production objective")
    plan = expand_solution(result["schedule"]) if "schedule" in result else None
    value = result["objective"]
    if task in EVENT_TASKS:
        history = expand_solution(payload["history"])
        check_solution(family, x, history)
        start, end = result["event"]["window"]
        machine = result["event"]["machine"]
        if (type(start) is not int or type(end) is not int or not 0 <= start < end
                or machine is not None and machine not in _machines(family, x)):
            raise ValueError("Invalid new unavailability window")
        changed = _event(x, start, end - start, machine)
        feasible = _still_feasible(family, changed, history)
        expected = classify_effect(_objective(history), value, feasible, status=result["status"])
        if (expected != result["effect"] or feasible is not result["original_schedule_feasible"]
                or _objective(history) != result["baseline"]
                or result["delta"] != (None if value is None else value - result["baseline"])):
            raise ValueError("Incorrect event impact classification")
        if task == "rescheduling":
            state = frozen_state(family, x, history, start)
            if result["freeze_until"] != start or result["state_before_arrivals"] != state:
                raise ValueError("Invalid work-in-progress boundary")
            if plan is not None:
                verify_history(family, x, history, changed, plan, start)
    else:
        trials = result["trials"]
        if [t["machine"] for t in trials] != _machines(family, x):
            raise ValueError("Missing or repeated single-machine trial")
        for t in trials:
            v = t["objective"]
            if not (t["status"] == "OPTIMAL" and type(v) is int and t["gain"] == result["baseline"] - v
                    or t["status"] == "INFEASIBLE" and v is None and t["gain"] is None):
                raise ValueError("Invalid trial outcome")
        gain = max([0, *(t["gain"] for t in trials if t["gain"] is not None)])
        winners = [t["machine"] for t in trials if gain and t["gain"] == gain]
        if (result["status"] != "OPTIMAL" or result["gain"] != gain or result["best_machines"] != winners
                or value != result["baseline"] - gain):
            raise ValueError("Inconsistent ranking of the trial results")
        selected = next(iter(winners), None)
        if task == "improvement" and result["selected_machine"] != selected:
            raise ValueError("Incorrect investment decision")
        changed = _upgrade(family, x, selected) if selected else x
    if (plan is not None) != (result["status"] == "OPTIMAL" and task != "bottleneck_analysis"):
        raise ValueError("Analysis answer has a missing or unexpected plan")
    if plan is not None:
        check_solution(family, changed, plan)
        if _objective(plan) != value:
            raise ValueError("The reported optimum disagrees with the verified schedule")


def validate_analysis(row: dict, *, replay=False, time_limit=30) -> None:
    """Validate lineage, history and target consistency; optionally re-prove optimality."""
    try:
        family, group, key, task, lang, variant, _, level = row["id"].split(".")
        if (family not in FAMILIES or task not in ANALYSIS_TASKS or lang not in LANGUAGES or variant != "main"
                or level not in DIFFICULTIES or level != row["difficulty"] or row["split"] not in SPLITS
                or digest([row["id"], row["split"]]) != row["lineage"]):
            raise ValueError("Invalid source split, task or difficulty")
        unpack_id(row, family, task, lang)
        turns = row["messages"]
        payload = _payload(turns[0]["content"])
        if set(payload) != ({"instance", "history"} if task in EVENT_TASKS else {"instance"}):
            raise ValueError("Unexpected analysis input fields")
        x = payload["instance"]
        if source_keys(family, x) != (group, key) or physical_ir(family, x) != x:
            raise ValueError("Analysis source disagrees with the physical input")
        result = parse_json(turns[2]["content"])
        if turns != _messages(family, task, lang, payload, result):
            raise ValueError("The tool call, return or final answer is inconsistent")
        _check_result(family, task, x, payload, result)
        if replay:
            new = parse_json(run_analysis_tool(turns[:2], time_limit=time_limit)["content"])
            if {k: v for k, v in new.items() if k != "schedule"} != {k: v for k, v in result.items() if k != "schedule"}:
                raise ValueError("Analysis disagrees with a fresh CP-SAT run")
            if new.get("schedule", {}).get("secondary_value") != result.get("schedule", {}).get("secondary_value"):
                raise ValueError("Analysis disagrees with the secondary optimum")
    except (TypeError, IndexError, AttributeError, KeyError) as exc:
        raise ValueError(f"Malformed analysis record: {exc}") from exc


def related_groups(row: dict) -> set[str]:
    """Find the source group plus all physical variants tested by this analysis."""
    family, group, _, task = row["id"].split(".")[:4]
    groups = {group}
    if task in ("bottleneck_analysis", "improvement"):
        x = _payload(row["messages"][0]["content"])["instance"]
        groups.update(source_keys(family, _upgrade(family, x, m))[0] for m in _machines(family, x))
    return groups


def read_analysis(path: str | Path, split="train", *, replay=False):
    """Read only the requested partition and reject split conflicts even in skipped rows."""
    if split not in SPLITS:
        raise ValueError("Unknown split")
    groups, ids = {}, set()
    with Path(path).open(encoding="utf-8-sig") as stream:
        for number, line in enumerate(stream, 1):
            try:
                row = parse_json(line)
                validate_analysis(row, replay=replay)
                family, _, key, task, lang = row["id"].split(".")[:5]
                for group in related_groups(row):
                    if groups.setdefault((family, group), row["split"]) != row["split"]:
                        raise ValueError("A source group crosses analysis splits")
                identity = (family, key, task, lang)
                if identity in ids:
                    raise ValueError("Duplicate source task in analysis file")
                ids.add(identity)
            except ValueError as exc:
                raise ValueError(f"{path}:{number}: {exc}") from exc
            if row["split"] == split:
                yield row
