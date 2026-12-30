"""CP-SAT experiments over one production input, without executing model text."""

from __future__ import annotations

import copy
import math

from ..common.codec import compress_solution, expand_solution
from ..common.validation import check_solution
from .history import frozen_state, verify_history

ANALYSIS_TASKS = ("counterfactual", "bottleneck_analysis", "improvement", "rescheduling")
FAMILIES = ("FJSP", "YarnFlow")
EVENT_TASKS = ("counterfactual", "rescheduling")


def classify_effect(before: int, after: int | None, old_feasible: bool, *, status: str) -> str:
    """A changed witness alone is not evidence that the old schedule stopped working."""
    if status == "INFEASIBLE" and after is None and not old_feasible:
        return "infeasible"
    if status != "OPTIMAL" or type(before) is not int or type(after) is not int:
        raise ValueError("Only proved outcomes can be used to classify an intervention")
    if before != after:
        return "objective_changed"
    return "unchanged" if old_feasible else "schedule_changed"


def _objective(plan: dict) -> int:
    return plan["objective_value"] if "objective_value" in plan else plan["objective"]


def _solved(family: str, x: dict, limit: float, history: dict, cut=0) -> dict:
    if family == "FJSP":
        from ..fjsp.modeling import solve_frozen_schedule
        result = solve_frozen_schedule(x, history, cut, time_limit=limit)
    else:
        from ..yarn_flow.modeling import solve_flow_instance
        result = solve_flow_instance(x, time_limit_seconds=limit, history=history if cut else None, freeze_until=cut)
    if result.get("status") == "INFEASIBLE":
        return {"status": "INFEASIBLE"}
    if result.get("status") != "OPTIMAL":
        raise RuntimeError(f"No proof for analysis: {result.get('status')}")
    checked = {k: v for k, v in result.items() if k != "solver_wall_time_seconds"}
    check_solution(family, x, checked)
    return checked


def _still_feasible(family: str, x: dict, history: dict) -> bool:
    if family == "FJSP":
        from ..fjsp.modeling import validate_schedule
        return not validate_schedule(x, history)
    from ..yarn_flow.validation import validate_flow_solution
    return validate_flow_solution(x, history)[0]


def _machines(family: str, x: dict) -> list[str]:
    return sorted(x["machines"] if family == "FJSP" else x["stages"])


def _event(x: dict, cut: int, duration: int, machine: str | None) -> dict:
    modified = copy.deepcopy(x)
    if machine is None:
        windows = modified.setdefault("shift_calendar", [])
    else:
        windows = modified.setdefault("downtimes", {}).setdefault(machine, [])
    windows.append([cut, cut + duration])
    windows.sort()
    return modified


def _upgrade(family: str, x: dict, machine: str) -> dict:
    modified = copy.deepcopy(x)
    if family == "YarnFlow":
        modified["stages"][machine]["rate_kg_per_hour"] += 6
    else:
        for job in modified["jobs"]:
            for op in job["operations"]:
                if machine in op["eligible"]:
                    op["eligible"][machine] = max(1, op["eligible"][machine] - 1)
    return modified


def _upgrades(family: str, x: dict, limit: float, base: dict) -> tuple[dict, dict]:
    baseline = _objective(base)
    trials = []
    best, chosen = baseline, base
    for machine in _machines(family, x):
        changed = _upgrade(family, x, machine)
        plan = _solved(family, changed, limit, base)
        if plan["status"] == "INFEASIBLE":
            trials.append({"machine": machine, "status": "INFEASIBLE", "objective": None, "gain": None})
            continue
        value = _objective(plan)
        trials.append({"machine": machine, "status": "OPTIMAL", "objective": value, "gain": baseline - value})
        if value < best:
            best, chosen = value, plan
    # Permit no investment. Report all primary-objective ties, never infer a unique bottleneck.
    winners = [t["machine"] for t in trials if t["objective"] == best and best < baseline]
    return {"trials": trials, "best_machines": winners, "gain": baseline - best,
            "objective": best, "status": "OPTIMAL"}, chosen


def _compare(family, x, base, cut, duration, machine, freeze, limit):
    changed = _event(x, cut, duration, machine)
    plan = _solved(family, changed, limit, base, cut if freeze else 0)
    feasible = _still_feasible(family, changed, base)
    value = _objective(plan) if plan["status"] == "OPTIMAL" else None
    result = {"event": {"machine": machine, "window": [cut, cut + duration]},
              "status": plan["status"], "original_schedule_feasible": feasible,
              "objective": value, "delta": None if value is None else value - _objective(base),
              "effect": classify_effect(_objective(base), value, feasible, status=plan["status"])}
    if value is not None:
        if feasible and value > _objective(base):
            raise ValueError("A feasible old schedule contradicts the reported new optimum")
        result["schedule"] = compress_solution(plan)
    if freeze:
        result["freeze_until"] = cut
        result["state_before_arrivals"] = (verify_history(family, x, base, changed, plan, cut) if value is not None
                                            else frozen_state(family, x, base, cut))
    return result


def solve_experiments(family: str, instance: dict, tasks=ANALYSIS_TASKS, *, history=None, cut=None,
                      duration=5, machine=None, time_limit=30) -> dict[str, dict]:
    """Reprove the baseline, then share upgrade trials across the two sensitivity tasks."""
    if family not in FAMILIES or not tasks or set(tasks) - set(ANALYSIS_TASKS) or len(set(tasks)) != len(tasks):
        raise ValueError("Expected an analysis family and distinct supported tasks")
    if type(time_limit) not in (int, float) or not math.isfinite(time_limit) or time_limit <= 0:
        raise ValueError("time_limit must be finite and positive")
    if type(duration) is not int or duration <= 0 or (cut is not None and (type(cut) is not int or cut < 0)):
        raise ValueError("Use a nonnegative event time and a positive duration")
    if machine is not None and machine not in _machines(family, instance):
        raise ValueError("Unknown machine for this event")
    if history is None and "rescheduling" in tasks:
        raise ValueError("A real original schedule is required for rescheduling")
    base = expand_solution(history) if history is not None else None
    if base is not None:
        check_solution(family, instance, base)
    reference = _solved(family, instance, time_limit, base or {"schedule": []})
    if reference["status"] != "OPTIMAL":
        raise ValueError("The baseline must have a verified optimum")
    if base is None:
        base = reference
    if (_objective(base), base.get("secondary_value")) != (_objective(reference), reference.get("secondary_value")):
        raise ValueError("The original schedule is not optimal for this production input")
    finish = base["makespan"] if family == "FJSP" else base["completion_time_minutes"]
    if cut is None:
        cut = max(1, finish // 2)
    if "rescheduling" in tasks and not 0 < cut < finish:
        raise ValueError("Rescheduling requires a boundary strictly inside the original schedule")
    header = {"solver": "CP-SAT", "objective_type": instance["objective"],
              "time_unit": instance["time_unit"], "baseline": _objective(base)}
    trials = None
    answers = {}
    for task in tasks:
        if task in EVENT_TASKS:
            data = _compare(family, instance, base, cut, duration, machine, task == "rescheduling", time_limit)
        else:
            if trials is None:
                trials, chosen = _upgrades(family, instance, time_limit, reference)
            data = copy.deepcopy(trials)
            if task == "improvement":
                data["selected_machine"] = next(iter(data["best_machines"]), None)
                data["schedule"] = compress_solution(chosen)
        answers[task] = {**header, **data}
    return answers


def analyze_cpsat(family: str, instance: dict, task: str, **options) -> dict:
    """Run one trusted tool request, returning no plan for a proved infeasibility."""
    return solve_experiments(family, instance, (task,), **options)[task]
