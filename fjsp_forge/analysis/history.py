"""Replay a production prefix independently of the CP-SAT variable assignments."""

from __future__ import annotations

import math
from decimal import Decimal

from ..common.codec import expand_solution


def _shop_prefix(instance: dict, plan: dict, cut: int) -> dict:
    from fjsp_forge.fjsp.modeling import work_segments

    started = {}
    for row in plan["schedule"]:
        if row["start"] >= cut:
            continue
        segments = [[a, min(cut, b)] for a, b in work_segments(instance, row) if a < cut]
        started[row["operation"]] = {
            "machine": row["machine"], "start": row["start"], "segments": segments,
            "completed_at": row["end"] if row["end"] <= cut else None,
            "worked": sum(b - a for a, b in segments),
        }
    return dict(sorted(started.items()))


def _yarn_prefix(instance: dict, plan: dict, cut: int) -> dict:
    from fjsp_forge.yarn_flow.calendar import preparation_slots

    def doses(rows):
        return {k: sorted((r["slot"], round(Decimal(str(r["kg"])) * 10))
                          for r in items if r["slot"] < cut and r["kg"])
                for k, items in rows.items()}

    return {
        "processing": doses(plan["processing_kg_per_slot"]),
        "dispatch": doses(plan["departures_kg_per_slot"]),
        "consumption": doses(plan["stage5_consumption_by_branch_kg_per_slot"]),
        "preparation": {s: sorted(t for t in times if t < cut)
                        for s, times in preparation_slots(instance, plan).items() if any(t < cut for t in times)},
    }


def _stocks(instance: dict, prefix: dict, cut: int) -> dict:
    # The boundary is before the arrivals of slot cut. An arrival exactly at
    # that boundary must enter once, not once here and again in the next slot.
    def total(doses):
        return sum(v for _, v in doses)

    made = {s: total(rows) for s, rows in prefix["processing"].items()}
    outputs = {s: amount for s, amount in made.items() if s != "stage5"}
    inputs, in_transit, pending = {}, {}, {}
    for edge in instance["edges"]:
        source, target = edge["source"], edge["target"]
        name = f"{source}->{target}"
        sent = prefix["dispatch"][name]
        lag = math.ceil(edge["transfer_delay_minutes"] / instance["slot_minutes"])
        future = [[t + lag, amount] for t, amount in sent if t + lag >= cut]
        if future:
            pending[name] = future
        in_transit[name] = total(future)
        outputs[source] -= total(sent)
        consumed = total(prefix["consumption"][source]) if target == "stage5" else made[target]
        inputs[name] = total(sent) - in_transit[name] - consumed

    lot = round(Decimal(str(instance["lot"]["quantity_kg"])) * 10)
    raw, finished = lot - made["stage1"], made["stage5"]
    stocks = [raw, finished, *inputs.values(), *outputs.values(), *in_transit.values()]
    if min(stocks) < 0 or sum(stocks) != lot:
        raise ValueError("Mass is missing, duplicated or unavailable at the rescheduling boundary")
    return {"mass_quantum_kg": 0.1, "raw": raw, "finished": finished,
            "input_by_edge": inputs, "output_by_stage": outputs, "in_transit": in_transit,
            "pending_arrivals": pending, "processed": made,
            "preparation_slots": prefix["preparation"]}


def frozen_state(family: str, instance: dict, schedule: dict, cut: int) -> dict:
    """Summarize completed work and WIP just before slot cut, from a validated schedule."""
    if type(cut) is not int or cut < 0:
        raise ValueError("The rescheduling boundary must be a nonnegative integer")
    if family == "YarnFlow":
        return _stocks(instance, _yarn_prefix(instance, expand_solution(schedule), cut), cut)
    if family == "FJSP":
        started = _shop_prefix(instance, schedule, cut)
        return {"completed": {k: r for k, r in started.items() if r["completed_at"] is not None},
                "in_progress": {k: r for k, r in started.items() if r["completed_at"] is None}}
    raise ValueError(f"Unsupported analysis family: {family}")


def verify_history(family: str, before: dict, history: dict, after: dict, plan: dict, cut: int) -> dict:
    """Check both the exact executed trace and the physical state, not just equal totals."""
    history, plan = expand_solution(history), expand_solution(plan)
    prefix = _yarn_prefix if family == "YarnFlow" else _shop_prefix
    if prefix(before, history, cut) != prefix(after, plan, cut):
        raise ValueError("The proposed schedule rewrote the executed history")
    state = frozen_state(family, before, history, cut)
    if state != frozen_state(family, after, plan, cut):
        raise ValueError("The rescheduled inventory or work in progress differs from history")
    return state
