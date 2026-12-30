"""Joint SFT quotas without replacement, in rows or assistant-loss tokens."""

from collections import Counter, defaultdict
from fractions import Fraction
import math
import random

from ortools.sat.python import cp_model


WEIGHTS = {"modeling": 35, "physical_ir": 20, "schedule": 12, "data_repair": 8,
           "code_repair": 8, "schedule_repair": 7, "infeasibility": 5, "clarification": 5}
LANGUAGE_WEIGHTS = {"zh": 70, "en": 30}
DIFFICULTY_WEIGHTS = {"basic": 40, "intermediate": 40, "advanced": 20}
AXES = ("task", "family", "language", "difficulty")


def checked_weights(axis, weights, allowed):
    """Validate even zero-weight keys; an omitted category is not sampled."""
    if not isinstance(weights, dict) or set(weights) - set(allowed):
        raise ValueError(f"Expected {axis} weights keyed by {sorted(allowed)}")
    if not any(weights.values()) or any(
        type(n) not in (int, float) or n < 0 or (type(n) is float and not math.isfinite(n))
        for n in weights.values()
    ):
        raise ValueError(f"Expected finite nonnegative {axis} weights with positive total")
    return {k: v for k, v in weights.items() if v}


def _quota(weights, size):
    """Hamilton apportionment, with exact decimal weights and stable ties."""
    weights = {key: Fraction(str(number)) for key, number in weights.items()}
    total = sum(weights.values())
    ideal = {key: size * weight / total for key, weight in weights.items()}
    result = {key: int(n) for key, n in ideal.items()}
    order = sorted(ideal, key=lambda key: (result[key] - ideal[key], key))
    for key in order[:size - sum(result.values())]:
        result[key] += 1
    return result


def _defaults(axis, available):
    if axis == "family":
        yarn = sorted(set(available) & {"YarnFlow", "YarnNetwork"})
        # Split the 60% yarn target only between available yarn generators.
        return {"FJSP": 40, **{k: 60 // len(yarn) for k in yarn}}
    return LANGUAGE_WEIGHTS if axis == "language" else DIFFICULTY_WEIGHTS


def allocate(keys, costs, requested, *, count, token_budget, seed, report):
    """Pick distinct source rows while respecting all explicit marginal quotas.

    Keys are (task, family, language, difficulty). Each indivisible conversation
    costs one unit in row mode or its loss-bearing length in token mode.
    """
    tokens = token_budget is not None
    places, availability, cheapest = defaultdict(list), {name: Counter() for name in AXES}, {}
    for index, (key, cost) in enumerate(zip(keys, costs, strict=True)):
        places[(key, cost)].append(index)
        for axis, value in zip(AXES, key, strict=True):
            availability[axis][value] += cost
            cheapest[axis, value] = min(cheapest.get((axis, value), cost), cost)

    targets = {}
    for axis, available in availability.items():
        if axis in requested:
            missing = sorted(requested[axis].keys() - available.keys())
            if missing:
                raise ValueError(f"Missing positive-weight {axis} train samples: {missing}. "
                                 f"Available: {sorted(available)}. Generate them or request a smaller subset.")
            targets[axis] = requested[axis]
        else:
            defaults = _defaults(axis, available)
            targets[axis] = {k: defaults[k] for k in defaults if k in available}
            if not targets[axis]:
                targets[axis] = dict(available)

    if not tokens and count is None:
        # Avoid shrinking a small pilot just because a default preference is scarce.
        bounds = []
        for axis, weights in requested.items():
            total = sum(Fraction(str(w)) for w in weights.values())
            bounds.extend(int(availability[axis][k] * total / Fraction(str(w))) for k, w in weights.items())
        count = min(bounds)
    size = token_budget if tokens else count
    if size > 10**12:
        raise ValueError("Requested sampling budget is too large")
    quotas = {axis: _quota(weights, size) for axis, weights in targets.items()}
    report.update(unit="assistant_tokens" if tokens else "rows", budget=size, available=availability,
                  targets=quotas, strict_axes=list(requested))
    model = cp_model.CpModel()
    selected, cells, amounts = {}, defaultdict(list), {axis: defaultdict(list) for axis in AXES}
    for (key, cost), indexes in sorted(places.items()):
        var = model.new_int_var(0, min(len(indexes), size // cost), f"cell_{len(selected)}")
        selected[key, cost] = var
        cells[key].append(cost * var)
        for axis, value in zip(AXES, key):
            amounts[axis][value].append(cost * var)
    used = sum(cost * var for (_, cost), var in selected.items())
    model.add(used >= 1)
    model.add(used <= size if tokens else used == size)
    deviations = []
    for axis, quota in quotas.items():
        for key, target in quota.items():
            amount = sum(amounts[axis][key])
            if axis in requested:
                if tokens:
                    # Never split or truncate a conversation to hit a token target.
                    if target < cheapest[axis, key]:
                        raise ValueError(f"Insufficient token budget for {axis}={key}: "
                                         f"allocated {target}, shortest answer needs {cheapest[axis, key]}")
                    model.add(amount <= target)
                    model.add(amount >= 1)
                else:
                    if target > availability[axis][key]:
                        raise ValueError(f"Not enough {axis}={key} rows: need {target}, "
                                         f"have {availability[axis][key]}")
                    model.add(amount == target)
            else:
                diff = model.new_int_var(0, size, f"deviation_{axis}_{key}")
                model.add_abs_equality(diff, amount - target)
                deviations.append(diff)

    # First spend the requested budget; optimize implicit preferences only when
    # capacity allows. Bounded deterministic search keeps large token pools usable.
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.max_deterministic_time = 1.0
    solver.parameters.max_time_in_seconds = 15
    if tokens:
        model.maximize(used)
    else:
        model.minimize(sum(deviations))
    status = solver.solve(model)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise ValueError(f"Cannot meet joint quotas ({solver.status_name(status)}): {quotas}. "
                         "Check category intersections; adjust the count, weights or per-task token budget.")
    plan = {cell: solver.value(v) for cell, v in selected.items()}
    report["allocation_status"] = solver.status_name(status)
    # Correct marginal totals alone can still concentrate an entire task in
    # one language. Prefer the independent joint distribution at equal cost.
    if len(cells) > 1:
        spent = solver.value(used)
        model.add(used == spent)
        if not tokens and deviations:
            model.add(sum(deviations) <= solver.value(sum(deviations)))
        for cell, v in selected.items():
            model.add_hint(v, plan[cell])
        cross = []
        for key, values in sorted(cells.items()):
            fraction = math.prod(Fraction(quotas[axis].get(k, 0), size) for axis, k in zip(AXES, key))
            diff = model.new_int_var(0, spent * 100, f"cross_{len(cross)}")
            model.add_abs_equality(diff, 100 * sum(values) - round(100 * spent * fraction))
            cross.append(diff)
        model.minimize(sum(cross) + (1000 * sum(deviations) if tokens else 0))
        status = solver.solve(model)
        report["balance_status"] = solver.status_name(status)
        if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            plan = {cell: solver.value(v) for cell, v in selected.items()}
    rng = random.Random(seed)
    result = []
    for cell, qty in plan.items():
        result.extend(rng.sample(places[cell], qty))
    rng.shuffle(result)
    report["used"] = sum(costs[i] for i in result)
    report["remaining"] = size - report["used"]
    report["available_combinations"] = len(cells)
    report["sampled_combinations"] = len({keys[i] for i in result})
    report["rounded_to_zero"] = {axis: [k for k, n in quotas[axis].items() if not n] for axis in requested}
    return result


def breakdown(keys, indexes, units):
    result = {name: Counter() for name in AXES}
    for i in indexes:
        for axis, value in zip(AXES, keys[i]):
            result[axis][value] += units[i]
    return result
