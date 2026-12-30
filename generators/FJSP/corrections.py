"""Verified bilingual parameter, program, schedule, and feasibility examples for FJSP."""

from __future__ import annotations

import copy
import json
import random
from functools import lru_cache

from fjsp_forge.fjsp.modeling import solve_cp_model, validate_schedule
from fjsp_forge.fjsp.schema import physical_ir, validate_fjsp_instance

from .code_repairs import code_example
from .infeasibility import deadline_example


# A single physical defect can touch several dependent fields, e.g. a removed
# alternative must also lose its setup entry. Patches restore every such field.
_DATA_REASONS = {
    "ignore_fixture": ("缺失夹具需求和资源容量，应恢复工序与夹具的对应关系。",
                       "Restore the omitted fixture requirements and their capacities."),
    "ignore_multi_fixture_capacity": ("多份夹具被当作单份，错误地限制了并行加工。",
                                      "A multi-copy fixture was treated as a single copy, restricting concurrency."),
    "ignore_downtime": ("遗漏机器停机时段，这些时段内不能准备或加工。",
                        "Machine outages are missing. Neither setup nor processing is allowed during those intervals."),
    "ignore_shift_calendar": ("遗漏全车间休息时段，应将其应用到所有机器。",
                              "Shop-wide breaks are missing. Apply them to all machines."),
    "ignore_setup": ("遗漏准备时间。准备也需要使用所选机器和相应夹具。",
                     "Setup was omitted. Setup also requires the selected machine and any listed fixture."),
    "ignore_release": ("工件的非零释放时刻被清零，可能导致过早开工。",
                       "Nonzero releases were cleared, allowing work to begin too early."),
    "wrong_objective_makespan": ("应按各工件的交期计算总拖期，而不是最小化最大完工时间。",
                                 "Minimize total tardiness against the specified due dates, not makespan."),
    "wrong_objective_tardiness": ("应最小化最大完工时间，不能擅自设置交期并改为最小化总拖期。",
                                  "Minimize makespan. Do not introduce due dates and switch to total tardiness."),
    "restrict_eligibility": ("可选机器集合不完整，应同时恢复遗漏机器的加工时间和准备时间。",
                             "The eligible set is incomplete. Restore the missing alternative with processing and setup times."),
    "change_processing_time": ("候选机器的加工时间与题设不符，应按该工序和机器的组合恢复。",
                               "The processing time is wrong for the indicated operation-machine pair."),
    "change_setup_time": ("候选机器的准备时间不正确，不能将其与纯加工时间混淆。",
                          "The setup time for this machine is wrong. It is separate from processing time."),
    "change_release_time": ("工件释放时刻错误，首道工序的最早启动时刻应以题设为准。",
                            "The release is wrong. Use the specified lower bound on the first operation's start."),
    "change_due_date": ("软交期与题设不符，会影响该工件的拖期计算。",
                        "The soft due date does not match the problem and affects the job's tardiness calculation."),
    "drop_fixture_from_operation": ("遗漏了指定工序的夹具需求，准备和加工期间均需占用该夹具。",
                                    "Restore the omitted fixture for this operation throughout setup and processing."),
    "change_pause_policy": ("暂停规则与题意不符。需区分禁止中断、仅在停工时暂停和允许主动暂停。",
                            "The interruption rule is wrong. Distinguish uninterrupted work, closure-only pauses and voluntary pauses."),
}
FAULT_TYPES = tuple(_DATA_REASONS)


def _operations(x: dict) -> list[dict]:
    return [op for j in x["jobs"] for op in j["operations"]]


def applicable_faults(instance: dict) -> list[str]:
    """Do not select omissions of absent features or make a no-op mutation."""
    x = physical_ir(instance)
    ops = _operations(x)
    tardy = x["objective"] == "total_tardiness"
    enabled = {
        "ignore_fixture": any(o["fixture"] is not None for o in ops),
        "ignore_multi_fixture_capacity": any(c > 1 for c in x["fixture_capacities"].values()),
        "ignore_downtime": any(x["downtimes"].values()),
        "ignore_shift_calendar": bool(x["shift_calendar"]),
        "ignore_setup": any(any(o["setup"].values()) for o in ops),
        "ignore_release": any(j["release"] for j in x["jobs"]),
        "wrong_objective_makespan": tardy,
        "wrong_objective_tardiness": not tardy,
        "restrict_eligibility": any(len(o["eligible"]) > 1 for o in ops),
        "change_due_date": tardy,
        "drop_fixture_from_operation": any(o["fixture"] is not None for o in ops),
    }
    enabled["change_pause_policy"] = "pause_policy" in x
    return [name for name in FAULT_TYPES if enabled.get(name, True)]


def apply_fault(instance: dict, fault: str, rng: random.Random) -> dict:
    """Build a schema-valid candidate from a fresh, metadata-free IR."""
    if fault not in applicable_faults(instance):
        raise ValueError(f"Unavailable FJSP data defect: {fault}")
    x = physical_ir(instance)
    jobs = x["jobs"]
    ops = _operations(x)

    def changed(n: int, floor: int = 0) -> int:
        return n + rng.choice((-1, 1)) if n > floor else n + 1

    if fault == "ignore_fixture":
        for op in ops:
            op["fixture"] = None
        x["fixtures"], x["fixture_capacities"] = [], {}
    elif fault == "ignore_multi_fixture_capacity":
        cap = x["fixture_capacities"]
        cap[rng.choice([name for name, count in cap.items() if count > 1])] = 1
    elif fault == "ignore_downtime":
        x["downtimes"] = {}
    elif fault == "ignore_shift_calendar":
        x["shift_calendar"] = []
    elif fault == "change_pause_policy":
        x["pause_policy"] = "calendar_only" if x["pause_policy"] == "non_interruptible" else "non_interruptible"
    elif fault == "ignore_setup":
        for op in ops:
            op["setup"] = dict.fromkeys(op["eligible"], 0)
    elif fault == "ignore_release":
        for job in jobs:
            job["release"] = 0
    elif fault == "wrong_objective_makespan":
        x["objective"] = "makespan"
        for job in jobs:
            job["due"] = None
    elif fault == "wrong_objective_tardiness":
        x["objective"] = "total_tardiness"
        for job in jobs:
            chain = sum(min(p + op["setup"][m] for m, p in op["eligible"].items()) for op in job["operations"])
            job["due"] = job["release"] + chain + rng.randint(0, 4)
    elif fault == "restrict_eligibility":
        op = rng.choice([o for o in ops if len(o["eligible"]) > 1])
        machine = rng.choice(sorted(op["eligible"]))
        del op["eligible"][machine], op["setup"][machine]
    elif fault in ("change_processing_time", "change_setup_time"):
        op = rng.choice(ops)
        field = "eligible" if fault == "change_processing_time" else "setup"
        machine = rng.choice(sorted(op[field]))
        op[field][machine] = changed(op[field][machine], int(field == "eligible"))
    elif fault in ("change_release_time", "change_due_date"):
        job = rng.choice(jobs)
        key = "due" if fault == "change_due_date" else "release"
        job[key] = changed(job[key])
    elif fault == "drop_fixture_from_operation":
        op = rng.choice([o for o in ops if o["fixture"] is not None])
        fixture, op["fixture"] = op["fixture"], None
        if not any(o["fixture"] == fixture for o in ops):
            x["fixtures"].remove(fixture)
            del x["fixture_capacities"][fixture]
    validate_fjsp_instance(x)
    if x == physical_ir(instance):
        raise ValueError("Fault left the instance unchanged")
    return x


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def _patch(source, target, path: str = "") -> list[dict]:
    """Construct RFC 6902 edits. Unequal-length arrays are replaced atomically."""
    if source == target:
        return []
    edits = []
    if isinstance(source, dict) and isinstance(target, dict):
        for key in sorted(source.keys() | target.keys()):
            sub = path + "/" + key.replace("~", "~0").replace("/", "~1")
            if key not in target:
                edits.append({"op": "remove", "path": sub})
            elif key not in source:
                edits.append({"op": "add", "path": sub, "value": target[key]})
            else:
                edits.extend(_patch(source[key], target[key], sub))
    elif isinstance(source, list) and isinstance(target, list) and len(source) == len(target):
        for i, (a, b) in enumerate(zip(source, target)):
            edits.extend(_patch(a, b, f"{path}/{i}"))
    else:
        edits.append({"op": "replace", "path": path, "value": target})
    return edits


def _reported_schedule(solution: dict) -> dict:
    # Only expose values the candidate is supposed to report. A solver status
    # or stored witness would label the candidate before the model sees it.
    return {k: copy.deepcopy(solution[k]) for k in ("time_unit", "objective_type", "objective_value", "makespan", "schedule")}


def _schedule_fault(x: dict, original: dict, seed: int, zh: bool) -> tuple[dict, str]:
    """Modify one dispatch decision or reported quantity and check a real violation."""
    rng = random.Random(seed)
    candidate = copy.deepcopy(original)
    rows = candidate["schedule"]
    by_name = {row["operation"]: row for row in rows}
    moves = []
    for j in x["jobs"]:
        previous = None
        for op in j["operations"]:
            name = op["name"]
            row = by_name[name]
            unavailable = sorted(set(x["machines"]) - set(op["eligible"]))
            if unavailable:
                moves.append((row, {"machine": rng.choice(unavailable)},
                              f"{name} 的候选机器只能从 {', '.join(op['eligible'])} 中选择。",
                              f"{name} is only eligible on {', '.join(op['eligible'])}."))
            earliest = previous["end"] if previous is not None else j["release"]
            length = row["end"] - row["start"]
            if earliest > 0:
                shifted = {"start": earliest - 1, "end": earliest - 1 + length}
                if "segments" in row:
                    offset = shifted["start"] - row["start"]
                    shifted["segments"] = [[a + offset, b + offset] for a, b in row["segments"]]
                moves.append((row, shifted,
                              f"{name} 不能早于{('前序工序 ' + previous['operation'] + ' 的结束时刻') if previous else '工件释放时刻'} {earliest} 开始。",
                              f"{name} starts before the {'end of ' + previous['operation'] if previous else 'job release'} at {earliest}."))
            machine = row["machine"]
            if "segments" in row:
                # A voluntary idle gap is legal: mutate an actual working tick,
                # not a point inside the wall-clock span that may already be idle.
                pieces = copy.deepcopy(row["segments"])
                pieces[-1][1] += 1
                net = op["eligible"][machine] + op["setup"][machine]
                moves.append((row, {"end": row["end"] + 1, "segments": pieces},
                              f"{name} 在 {machine} 上的准备和加工净工时应为 {net}，各工作片段却合计 {net+1}。",
                              f"{name} on {machine} needs {net} net ticks including setup, but the segments total {net+1}."))
                previous = row
                continue
            peer = next((other for other in rows if other["machine"] == machine
                         and other["operation"] != name), None)
            if peer:
                t = peer["start"]
                moves.append((row, {"start": t, "end": t + length},
                              f"{name} 和 {peer['operation']} 在时刻 {t} 同时占用 {machine}。同一台机器不能并行执行两道工序。",
                              f"{name} and {peer['operation']} both occupy {machine} at {t}. A machine cannot run two operations at once."))
            for start, end in x["downtimes"].get(machine, []) + x["shift_calendar"]:
                moves.append((row, {"start": start, "end": start + length},
                              f"{name} 与 {machine} 的不可用时段 [{start},{end}) 冲突。",
                              f"{name} overlaps the blocked interval [{start},{end}) on {machine}."))
            net = op["eligible"][machine] + op["setup"][machine]
            moves.append((row, {"end": row["end"] + 1},
                          f"{name} 从 {row['start']} 开始，准备和加工净工时合计 {net}，按给定日历应在 {row['end']} 结束。",
                          f"{name} starts at {row['start']} and needs {net} net ticks including setup. The calendar gives end {row['end']}."))
            previous = row
    moves.append((candidate, {"objective_value": candidate["objective_value"] + 1},
                  f"根据各工件最后一道工序的完工时刻重算，目标值为 {candidate['objective_value']}。",
                  f"Recomputing from the last operation of each job gives {candidate['objective_value']}."))
    row, fields, chinese, english = rng.choice(moves)
    row.update(fields)
    if not validate_schedule(x, dict(candidate, status="FEASIBLE")):
        raise ValueError("Schedule fault lacks an independent violation witness")
    return candidate, chinese if zh else english


@lru_cache(maxsize=128)
def _candidate_status(payload: str) -> str:
    status, _, _ = solve_cp_model(json.loads(payload), time_limit=10, num_workers=2)
    return status


def _json_example(x: dict, solution: dict, task: str, language: str, seed: int, local: bool, no_error: bool) -> tuple[str, str]:
    zh = language == "zh"
    data = task == "data_repair"
    source = x if data else _reported_schedule(solution)
    if no_error:
        candidate = source
        reason = ("无需修改。候选内容符合题设。" if zh else "No change is needed. The candidate agrees with the problem.")
    elif data:
        rng = random.Random(seed)
        faults = applicable_faults(x)
        rng.shuffle(faults)
        for fault in faults:
            candidate = apply_fault(x, fault, rng)
            # A data repair is about a mismatched, solvable instance, not a
            # timeout, a conflict in a hard deadline, or objective drift alone.
            if _candidate_status(_json(candidate)) == "OPTIMAL":
                reason = _DATA_REASONS[fault][0 if zh else 1]
                break
        else:
            raise ValueError("No solvable FJSP parameter candidate")
    else:
        candidate, reason = _schedule_fault(x, source, seed, zh)
    patch = _patch(candidate, source)
    if bool(patch) == no_error:
        raise ValueError("Candidate and correction label disagree")
    if zh:
        what = "生产参数" if data else "排产方案及其目标值"
        question = f"按题意核对候选{what}，说明是否需要修正及原因。若正确请保持原样。"
        question += "说明后附必要的 JSON Patch 数组（下标从 0 开始，无需修改时为 []），无需重复全量数据。" if local else "给出完整的正确 JSON 对象。"
    else:
        what = "production parameters" if data else "schedule and its reported objective"
        question = f"Check the candidate {what} against the problem. Explain any discrepancy; preserve correct input. "
        question += "After the explanation give a JSON Patch array instead of the full object (zero-based indices; [] for no change)." if local else "Return the complete correct JSON object."
    if data and patch:
        first = patch[0]
        # Name the precise mismatch as well as its category, even in full mode.
        reason += (f" 首个需修正的字段：{first['path']}。" if zh else f" First affected field: {first['path']}.")
    answer = patch if local else source
    return (f"{question}\n\n```json\n{_json(candidate)}\n```",
            f"{reason}\n\n```json\n{_json(answer)}\n```")


def make_example(task: str, instance: dict, solution: dict, language: str, seed: int, *,
                 local: bool = False, no_error: bool = False, held_out: bool = False) -> tuple[str, str]:
    """Return a user suffix and answer, without duplicating the original problem."""
    if language not in ("zh", "en"):
        raise ValueError("language must be zh or en")
    if task not in ("data_repair", "code_repair", "schedule_repair", "infeasibility"):
        raise ValueError(f"Unsupported FJSP repair task: {task}")
    x = physical_ir(instance)
    if solution.get("status") != "OPTIMAL" or validate_schedule(x, solution):
        raise ValueError("An independently checked optimal source schedule is required")
    if task == "infeasibility":
        return deadline_example(x, solution, language, seed, no_error=no_error)
    if task == "code_repair":
        return code_example(x, language, seed, local=local, no_error=no_error, held_out=held_out,
                            expected_objective=solution["objective_value"])
    return _json_example(x, solution, task, language, seed, local, no_error)
