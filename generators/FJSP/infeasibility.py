"""Construct deadline challenges with a mathematical certificate and a checked witness."""

from __future__ import annotations

import copy
import json
import random
from dataclasses import dataclass
from functools import lru_cache

from fjsp_forge.fjsp.modeling import merge_intervals, solve_cp_model, validate_schedule
from fjsp_forge.fjsp.schema import physical_ir


@dataclass(frozen=True)
class DeadlineBound:
    """A necessary completion time, independent of the CP-SAT implementation."""

    jobs: tuple[str, ...]
    earliest: int
    zh: str
    en: str


def _duration(op: dict) -> int:
    return min(p + op.get("setup", {}).get(m, 0) for m, p in op["eligible"].items())


def _finish_after_closures(ready, effort, closures):
    """Earliest completion in isolation, ignoring all other machine and fixture users."""
    end = ready + effort
    for a, b in closures:
        if end <= a:
            break
        end += max(0, b - max(a, ready))
    return end


def deadline_bounds(instance: dict) -> list[DeadlineBound]:
    """Bound chains, machine bottlenecks, and shared fixtures using compulsory work."""
    jobs = instance["jobs"]
    bounds = []
    calendars = {m: merge_intervals([*instance.get("shift_calendar", []),
                                    *instance.get("downtimes", {}).get(m, [])])
                 for m in instance["machines"]}
    for job in jobs:
        times = [_duration(op) for op in job["operations"]]
        start = job["release"]
        end = start + sum(times)
        name = job["name"]
        if instance.get("pause_policy") in ("calendar_only", "flexible") and any(calendars.values()):
            ready = start
            chain = []
            for op in job["operations"]:
                # Completion on every candidate is monotone in the ready time.
                # Taking the earliest candidate after each predecessor is a bound
                # even if its machine would be busy in the joint shop schedule.
                ready = min(_finish_after_closures(ready, p + op.get("setup", {}).get(m, 0), calendars[m])
                            for m, p in op["eligible"].items())
                chain.append(f"{op['name']}={ready}")
            if ready > end:
                detail = ", ".join(chain)
                bounds.append(DeadlineBound(
                    (name,), ready,
                    f"忽略其他工件竞争，从释放时刻 {start} 起，按各候选机器的日历扣除休息与停机，"
                    f"逐道取最早可完工时刻：{detail}。因此 {name} 最早也要到 {ready} 才能完工。",
                    f"Ignoring competing jobs, start from release {start} and take the earliest completion over "
                    f"eligible calendars for each operation, excluding breaks and outages: {detail}. "
                    f"Hence {name} cannot finish before {ready}.",
                ))
                continue
        expr = " + ".join(map(str, [start, *times])) + f" = {end}"
        bounds.append(DeadlineBound(
            (name,), end,
            f"{name} 的工序必须串行执行。释放时刻加上各工序在可选机器上的最短占用时间（含准备）为 {expr}，这是完工时刻的下界。",
            f"The operations of {name} are sequential. Its release plus the minimum duration of each operation, including setup, gives the lower bound {expr}.",
        ))

    def add_bottleneck(ops: list[tuple[dict, dict]], name: str, capacity: int) -> None:
        group = tuple(dict.fromkeys(job["name"] for job, _ in ops))
        if len(group) <= capacity:
            return
        work = sum(_duration(op) for _, op in ops)
        start = min(job["release"] for job, _ in ops)
        end = start + (work + capacity - 1) // capacity
        operations = ", ".join(op["name"] for _, op in ops)
        bounds.append(DeadlineBound(
            group, end,
            f"工序 {operations} 都必须占用 {name}，总占用时间至少为 {work}。最早释放时刻为 {start}，并行容量为 {capacity}，"
            f"全部完工不可能早于 {start} + ⌈{work}/{capacity}⌉ = {end}。",
            f"Operations {operations} require at least {work} units of work on {name}. With earliest release {start} and capacity {capacity}, "
            f"their completion cannot precede {start} + ceil({work}/{capacity}) = {end}.",
        ))

    operations = [(j, op) for j in jobs for op in j["operations"]]
    for machine in instance["machines"]:
        add_bottleneck([(j, op) for j, op in operations if set(op["eligible"]) == {machine}], machine, 1)
    for fixture in instance.get("fixtures", []):
        add_bottleneck([(j, op) for j, op in operations if op.get("fixture") == fixture],
                       fixture, instance["fixture_capacities"].get(fixture, 1))
    return bounds


def _constrain(instance: dict, names: tuple[str, ...], deadline: int) -> dict:
    constrained = copy.deepcopy(instance)
    for job in constrained["jobs"]:
        if job["name"] in names:
            old = job.get("deadline")
            job["deadline"] = deadline if old is None else min(old, deadline)
    return constrained


@lru_cache(maxsize=64)
def _require_infeasible(serialized: str) -> None:
    status, _, _ = solve_cp_model(json.loads(serialized), time_limit=10, num_workers=1)
    if status != "INFEASIBLE":
        raise ValueError(f"Deadline conflict not proven: {status}")


def deadline_example(instance: dict, solution: dict, language: str, seed: int, *, no_error: bool) -> tuple[str, str]:
    """Add a hard deadline; a due date in the original objective stays soft."""
    rng = random.Random(seed)
    bounds = deadline_bounds(instance)
    groups = [b for b in bounds if len(b.jobs) > 1]
    bound = rng.choice(groups if groups and rng.random() < 0.5 else bounds)
    last = {j["name"]: j["operations"][-1]["name"] for j in instance["jobs"]}
    ends = {r["operation"]: r["end"] for r in solution["schedule"]}
    witness = {name: ends[last[name]] for name in bound.jobs}
    safe = max(witness.values())
    if safe < bound.earliest or validate_schedule(_constrain(instance, bound.jobs, safe), solution):
        raise ValueError("A valid schedule is required to certify the proposed deadline")
    deadline = safe if no_error else bound.earliest - rng.randint(1, min(3, bound.earliest))
    if not no_error:
        conflict = _constrain(instance, bound.jobs, deadline)
        _require_infeasible(json.dumps(physical_ir(conflict), sort_keys=True))
    names = ", ".join(bound.jobs)
    actual = ", ".join(f"{j}={t}" for j, t in witness.items())
    if language == "zh":
        instruction = (f"追加硬性约束：{names} 均须在时刻 {deadline} 或之前完工，其他要求不变。"
                       "判断可行性并给出证据；若不可行，请给出保证可行的一种放宽方法。")
        if no_error:
            answer = f"可行。经逐项检查的排程中，相关工件的完工时刻为 {actual}，均不晚于 {deadline}，无需修改。"
        else:
            answer = (f"不可行。{bound.zh}硬截止时刻 {deadline} 早于下界 {bound.earliest}，CP-SAT 已证实无解。"
                      f"可将新增截止时刻放宽至 {safe}；已验证排程的完工时刻为 {actual}，满足其他所有约束。")
    else:
        instruction = (f"Additional hard constraint: {names} must all finish at or before time {deadline}. All other requirements remain in force. "
                       "Determine feasibility with evidence. If infeasible, propose a sufficient relaxation.")
        if no_error:
            answer = f"Feasible. A checked schedule gives completion times {actual}, all at or before {deadline}. No change is needed."
        else:
            answer = (f"Infeasible. {bound.en} The hard deadline {deadline} is below {bound.earliest}; CP-SAT confirms infeasibility. "
                      f"Relax the additional deadline to {safe}. A checked schedule finishes at {actual} and satisfies all other constraints.")
    return instruction, answer
