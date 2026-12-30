"""Generate FJSP logic repairs using only trusted, closed-set template edits."""

from __future__ import annotations

import ast
import json
import random
from dataclasses import dataclass
from functools import lru_cache

from fjsp_forge.common.execution import _execute_verified_python
from fjsp_forge.fjsp.modeling import (
    build_python_code, parse_instance_from_code, parse_program_output, validate_schedule, work_segments,
)
from fjsp_forge.fjsp.schema import physical_ir


FAULT_TYPES = (
    "drop_precedence", "drop_machine_capacity", "drop_release", "wrong_objective",
    "precedence_boundary", "release_index", "downtime_index", "fixture_capacity",
    "tardiness_index", "finish_boundary", "count_closure_as_work", "no_error",
)


@dataclass(frozen=True)
class Edit:
    """One edit at a complete, unique line or block of the internal template."""

    correct: str
    candidate: str
    zh: str
    en: str


_PRECEDENCE = '            else:\n                model.add(start >= previous_end)'
_RELEASE = '                if job["release"] > 0:\n                    model.add(start >= job["release"])'
_MACHINE = ('    for machine_id in range(len(machines)):\n'
            '        intervals = intervals_per_machine[machine_id]\n'
            '        if len(intervals) > 1:\n'
            '            model.add_no_overlap(intervals)')


def _program_edits(x: dict) -> dict[str, Edit]:
    """Select only changes that touch a potentially active part of the model."""
    jobs = x["jobs"]
    serial = any(len(job["operations"]) > 1 for job in jobs)
    release = any(job["release"] for job in jobs)
    objective = "makespan" if x["objective"] == "makespan" else "sum(tardiness_vars)"
    goal = f"        model.minimize({objective})"
    capacity = '            capacity = fixture_capacities.get(fixture, 1)'
    start_bound = '                model.add(start >= previous_end)'
    end = '            start_value = solver.value(starts[(job_id, task_id)])'
    rules = {
        "wrong_objective": Edit(
            goal, f"        model.minimize(-{objective})",
            "当前目标项带有反号，最小化负值会颠倒优化方向。应直接最小化题目给定的非负目标。",
            "The active expression is negated. Minimizing its negative reverses the objective; minimize the specified nonnegative quantity directly.",
        ),
        "finish_boundary": Edit(
            end, '            start_value = solver.value(starts[(job_id, task_id)]) + 1',
            "输出时给起点多加了一个时间单位，整段占用被平移。应直接输出求解器给出的起点，并按左闭右开区间计算终点。",
            "An extra time unit shifts the reported interval. Use the solver start directly and compute the exclusive end from it.",
        ),
    }
    if "pause_policy" in x:
        end = '            end_value = solver.value(ends[(job_id, task_id)])'
        rules["finish_boundary"] = Edit(
            end, end + " + 1",
            "程序在输出时把每道工序的结束边界多算了一个时间单位。应直接读取求解器的结束时刻。",
            "The reported end of every operation is one tick too late. Read the solver's exclusive end directly.",
        )
    if x.get("pause_policy") == "calendar_only" and (x["shift_calendar"] or any(x["downtimes"].values())):
        rules["count_closure_as_work"] = Edit(
            '        return boundary - sum(lost)', '        return boundary',
            "程序按经过的时间计算工作量，没有扣除停机与休息的并集。应使用扣除停工后的工作时钟。",
            "The program counts elapsed time as work. Subtract the union of outages and breaks from the clock.",
        )
    if serial:
        rules["drop_precedence"] = Edit(
            _PRECEDENCE, "",
            "缺少相邻工序的先后约束；非首道工序必须等前一道完工后才能开始。",
            "The predecessor constraint is missing. Each noninitial operation must wait for its predecessor to finish.",
        )
        rules["precedence_boundary"] = Edit(
            start_bound, start_bound[:-1] + " - 1)",
            "前序结束时刻减一允许相邻工序重叠一个单位。后序开始时刻不得早于前序结束时刻。",
            "Subtracting one permits a one-unit overlap. The successor must start at or after its predecessor's end.",
        )
    if len(jobs) > 1 or x["downtimes"] or x["shift_calendar"]:
        rules["drop_machine_capacity"] = Edit(
            _MACHINE, "",
            "机器区间已收集，但没有按机器施加互斥约束，可能导致同机重叠或在不可用时段工作。",
            "Machine intervals are collected but not constrained. Restore per-machine non-overlap.",
        )
    if release:
        rules["drop_release"] = Edit(
            '            if previous_end is None:\n' + _RELEASE + '\n            else:',
            '            if previous_end is not None:',
            "首道工序没有受本工件释放时刻限制，需在首道工序上恢复释放约束。",
            "The first operation lacks its own job's release bound. Restore that constraint before the precedence branch.",
        )
    if len({j["release"] for j in jobs}) > 1:
        rules["release_index"] = Edit(
            _RELEASE, _RELEASE.replace('job["release"]', 'jobs[job_id - 1]["release"]'),
            "释放时刻使用了上一个工件的索引。应读取当前工件的释放时刻，避免首道工序提前执行。",
            "The release bound uses the preceding job's index. Read the current job's release for its first operation.",
        )
    if len(x["machines"]) > 1 and x["downtimes"]:
        windows = '            list(downtimes.get(machine_id, [])) + list(shift_calendar)'
        rules["downtime_index"] = Edit(
            windows, windows.replace('get(machine_id,', 'get(machine_id + 1,'),
            "停机表的索引偏移了一台机器。按当前机器编号读取窗口，再合并全车间休息。",
            "The outage lookup is off by one machine. Read the current machine's windows before merging shop breaks.",
        )
    if any(sum(op["fixture"] == f for j in jobs for op in j["operations"]) > n
           for f, n in x["fixture_capacities"].items()):
        rules["fixture_capacity"] = Edit(
            capacity, capacity + " + 1",
            "给夹具数量额外加了一份。累计资源上限必须等于实际可用份数。",
            "The capacity calculation adds an extra fixture. Use the actual number of copies.",
        )
    if x["objective"] == "total_tardiness" and len({j["due"] for j in jobs}) > 1:
        tardy = '            model.add(tardiness >= job_ends[job_id] - job["due"])'
        rules["tardiness_index"] = Edit(
            tardy, tardy.replace('job_ends[job_id]', 'job_ends[job_id - 1]'),
            "拖期将上一工件的完工时刻与当前交期配对。必须对同一工件计算完工时刻减交期的正部。",
            "Tardiness pairs the previous job's completion with the current due date. Both must refer to the same job.",
        )
    return rules


def _replace_block(code: str, old: str, new: str) -> tuple[str, int]:
    """Edit whole lines only; never match text inside a literal instance field."""
    old_block = "\n" + old + "\n"
    if code.count(old_block) != 1:
        raise ValueError("FJSP template edit has no unique site")
    line = code.count("\n", 0, code.index(old_block)) + 2
    return code.replace(old_block, "\n" + (new + "\n" if new else "")), line


def _render(x: dict, language: str, style: int, fault: str) -> tuple[str, str, Edit | None, int]:
    source = build_python_code(x, language)
    # These variants only change the spelling of a duration expression or the
    # creation of a shallow interval list. Neither choice depends on the label.
    if style & 1:
        indent = " " * (16 if "pause_policy" in x else 20)
        source, _ = _replace_block(source, indent + 'alt_duration = setup + processing',
                                   indent + 'alt_duration = processing + setup')
    if style & 2:
        source, _ = _replace_block(source, '        intervals = intervals_per_machine[machine_id]',
                                   '        intervals = list(intervals_per_machine[machine_id])')
    if fault == "no_error":
        return source, source, None, 0
    edit = _program_edits(x)[fault]
    if fault == "drop_machine_capacity" and style & 2:
        edit = Edit(edit.correct.replace('= intervals_per_machine[machine_id]', '= list(intervals_per_machine[machine_id])'),
                    edit.candidate, edit.zh, edit.en)
    candidate, line = _replace_block(source, edit.correct, edit.candidate)
    if parse_instance_from_code(candidate) != x:
        raise ValueError("A logic repair must preserve the complete physical input")
    return source, candidate, edit, line


def _witness(x: dict, result: dict, fault: str) -> tuple[str, str] | None:
    """Require the targeted violation, not just a change in the objective value."""
    if result.get("status") != "OPTIMAL" or not result.get("schedule"):
        return None
    rows = {row["operation"]: row for row in result["schedule"]}
    errors = validate_schedule(x, result)
    if fault == "wrong_objective":
        # Negating the active objective is an algebraic witness even if every
        # feasible schedule happens to have the same primary value.
        return "", ""
    if not errors:
        return None
    if fault == "count_closure_as_work":
        for job in x["jobs"]:
            for op in job["operations"]:
                name = op["name"]
                row = rows[name]
                m = row["machine"]
                required = op["eligible"][m] + op["setup"][m]
                actual = sum(b - a for a, b in work_segments(x, row))
                if actual < required:
                    return (f"{name} 在 {m} 上只有 {actual} 个实际工作时间单位，少于所需的 {required}。",
                            f"{name} on {m} has only {actual} working ticks, short of the required {required}.")
        return None
    if fault in ("drop_precedence", "precedence_boundary", "drop_release", "release_index"):
        for job in x["jobs"]:
            prev = job["release"]
            for k, op in enumerate(job["operations"]):
                name = op["name"]
                row = rows[name]
                release = fault in ("drop_release", "release_index")
                if (k == 0) == release and row["start"] < prev:
                    return (f"例如候选解中 {name} 在 {row['start']} 开始，早于应满足的下界 {prev}。",
                            f"For example, the candidate starts {name} at {row['start']}, before its required bound {prev}.")
                prev = row["end"]
    if fault in ("drop_machine_capacity", "downtime_index"):
        for row in rows.values():
            m = row["machine"]
            # For a misindexed calendar, reconstruct what the *candidate* actually
            # worked. A correct operation can straddle a break without working in it.
            source = x
            if fault == "downtime_index":
                index = x["machines"].index(m) + 1
                wrong = x["downtimes"].get(x["machines"][index], []) if index < len(x["machines"]) else []
                source = dict(x, downtimes={m: wrong})
            other = [(f"[{a},{b})", a, b) for a, b in x["downtimes"].get(m, []) + x["shift_calendar"]]
            if fault == "drop_machine_capacity":
                other.extend((r["operation"], a, b) for r in rows.values()
                             if r["operation"] != row["operation"] and r["machine"] == m
                             for a, b in work_segments(x, r))
            for s, e in work_segments(source, row):
                for target, a, b in other:
                    if s < b and a < e:
                        return (f"候选解中 {m} 上的 {row['operation']} 与 {target} 在 [{max(a,s)},{min(b,e)}) 冲突。",
                                f"In the candidate, {row['operation']} on {m} conflicts with {target} over [{max(a,s)},{min(b,e)}).")
    if fault == "fixture_capacity":
        for fixture, cap in x["fixture_capacities"].items():
            users = [rows[o["name"]] for j in x["jobs"] for o in j["operations"] if o["fixture"] == fixture]
            for t in (r["start"] for r in users):
                active = sum(r["start"] <= t < r["end"] for r in users)
                if active > cap:
                    return (f"时刻 {t}，{fixture} 需要 {active} 份，但只有 {cap} 份。",
                            f"At {t}, {fixture} needs {active} copies but only {cap} exist.")
    if fault in ("finish_boundary", "tardiness_index"):
        ends = [rows[j["operations"][-1]["name"]]["end"] for j in x["jobs"]]
        if fault == "finish_boundary" and max(ends) != result["makespan"]:
            return (f"输出工序最晚在 {max(ends)} 完成，程序却报告 {result['makespan']}。",
                    f"Printed operations finish at {max(ends)}, while the program reports {result['makespan']}.")
        actual = sum(max(0, t - j["due"]) for t, j in zip(ends, x["jobs"]) if j["due"] is not None)
        if fault == "tardiness_index" and actual != result["objective_value"]:
            return (f"按工件重算总拖期为 {actual}，而程序报告 {result['objective_value']}。",
                    f"Recomputing by job gives {actual}, not the reported {result['objective_value']}.")
    return None


@lru_cache(maxsize=64)
def _checked_source(payload: str, style: int, expected_objective: int) -> None:
    """Re-execute the exact repaired variant, not just its original template."""
    x = json.loads(payload)
    program, _, _, _ = _render(x, "en", style, "no_error")
    if parse_instance_from_code(program) != x:
        raise ValueError("Repaired code changed the physical instance")
    output = _execute_verified_python(program, "fjsp-verified-repair")
    solved = parse_program_output(output)
    if (solved["status"] != "OPTIMAL" or solved["objective_value"] != expected_objective
            or validate_schedule(x, solved)):
        raise ValueError("Repaired code failed independent schedule or optimum verification")


@lru_cache(maxsize=64)
def _checked_edit(payload: str, seed: int, no_error: bool, held_out: bool = False) -> tuple[int, str, tuple[str, str]]:
    """Run a trusted renderer product once per source and share it across languages."""
    x = json.loads(payload)
    rng = random.Random(seed)
    style = rng.randrange(4)
    faults = list(_program_edits(x))
    rng.shuffle(faults)
    # Index substitution on a calendar or tardiness sum is reserved for evaluation.
    unseen = {"downtime_index", "tardiness_index"}
    faults = ([f for f in faults if f in unseen] + [f for f in faults if f not in unseen]
              if held_out else [f for f in faults if f not in unseen])
    # The report mismatch always has a witness and bounds generation cost on
    # trivial inputs without a resource bottleneck or active release bound.
    choices = ["no_error"] if no_error else faults[:3] + ["finish_boundary"]
    for fault in dict.fromkeys(choices):
        _, code, _, _ = _render(x, "en", style, fault)
        if fault == "no_error":
            witness = ("", "")
        else:
            output = _execute_verified_python(code, "fjsp-logic-candidate")
            witness = _witness(x, parse_program_output(output), fault)
        if witness is not None:
            return style, fault, witness
    raise ValueError("No verified FJSP code fault for this source")


def code_example(instance: dict, language: str, seed: int, *, local: bool, no_error: bool,
                 expected_objective: int, held_out: bool = False) -> tuple[str, str]:
    """Render the selected candidate and an exact replacement or complete program."""
    x = physical_ir(instance)
    payload = json.dumps(x, ensure_ascii=False)
    style, fault, witness = _checked_edit(payload, seed, no_error, held_out)
    _checked_source(payload, style, expected_objective)
    source, candidate, edit, line = _render(x, language, style, fault)
    if language != "en":
        checked, trial, _, _ = _render(x, "en", style, fault)
        if (ast.dump(ast.parse(candidate)) != ast.dump(ast.parse(trial))
                or ast.dump(ast.parse(source)) != ast.dump(ast.parse(checked))):
            raise ValueError("Localized program differs from the checked program")
    zh = language == "zh"
    if zh:
        instruction = "按题意审查候选求解程序。若正确，请说明无需修改并保留原程序；若有误，请解释原因。"
        instruction += "修复时仅给出必要的局部修改，行号从代码块内首行起算。" if local else "给出完整程序。"
    else:
        instruction = "Review the candidate solver against the problem. If correct, state that no change is needed and preserve it. Otherwise explain the defect. "
        instruction += "For repairs give only the local edit, counting lines from the start of the code block." if local else "Return the full program."
    prompt = f"{instruction}\n\n```python\n{candidate.rstrip()}\n```"
    if edit is None:
        explanation = ("无需修改。程序保留了题设参数、工序与资源约束，活动目标与题意一致。" if zh else
                       "No change is needed. The inputs, operation and resource constraints, and active objective agree with the problem.")
        if local:
            return prompt, explanation
    else:
        explanation = edit.zh + witness[0] if zh else (edit.en + " " + witness[1]).strip()
        if local:
            if edit.candidate:
                last = line + edit.candidate.count("\n")
                location = str(line) if last == line else f"{line}–{last}"
                explanation += f"\n替换第 {location} 行：" if zh else f"\nReplace line(s) {location}:"
            else:
                explanation += f"\n在第 {line} 行前插入：" if zh else f"\nInsert before line {line}:"
            source = edit.correct
    return prompt, f"{explanation}\n\n```python\n{source.rstrip()}\n```"
