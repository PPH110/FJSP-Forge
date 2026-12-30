"""Discrete-time CP-SAT model for continuous material flow through a process.

This is deliberately separate from the job-shop model. A bucketed stream is
represented by integer mass quanta, per-bucket machine capacities, finite
buffers, and delayed transfer edges. Output produced in one bucket becomes
available to dispatch at the following bucket boundary. A zero-delay edge
arrives at the beginning of the dispatch bucket, so a downstream stage can
process previously produced stock during that bucket.

The model is exact for the declared time/mass grid and its stated assumptions.
It is an approximation to physical continuous time. Rates and all mass values
must be exactly representable on the configured grid. No implicit rounding is
used for machine throughput.
"""

from __future__ import annotations

import json
import math
import time
from typing import Any

from ortools.sat.python import cp_model

from .schema import (
    EDGES, LANGUAGES, SCHEMA_VERSION, STAGES, STAGE_LABELS, _capacity_units_per_slot,
    _edge_map, _mass_units, validate_flow_instance,
)
from .validation import validate_flow_solution
from .calendar import closures, explicit_horizon, horizon_limits, policy, preparation_slots, search_horizon


def _balanced_schedule(instance: dict[str, Any]) -> dict[str, Any]:
    """Construct a balanced constant-throughput feasibility witness.

    Throughput respects machine, transport, transit and startup limits. This
    supplies a finite horizon and solver hint, never an optimality certificate.
    """
    dt = instance["slot_minutes"]
    unit = instance["mass_quantum_kg"]
    quantity = _mass_units(instance["lot"]["quantity_kg"], unit)
    if (instance['split']['mode'] == 'fixed' and instance['split']['branch_a_fixed_percent'] != 50
            or instance['merge'].get('blend_ratio') and
            instance['merge']['blend_ratio']['branch_a_parts'] != instance['merge']['blend_ratio']['branch_b_parts']):
        raise ValueError("the quick witness only supports balanced routes")
    edge_data = _edge_map(instance)
    lags = {key: math.ceil(edge["transfer_delay_minutes"] / dt) for key, edge in edge_data.items()}
    starts = {"stage1": 0}
    starts["stage2"] = max(
        1 + lags[("stage1", "stage2")],
        math.ceil(instance["iti"].get("min_start_lag_minutes", 0) / dt),
    )
    capacity = {stage: _capacity_units_per_slot(values["rate_kg_per_hour"], dt, unit)
                for stage, values in instance["stages"].items()}
    limit = min(capacity[s] for s in ("stage1", "stage2", "stage5"))
    limit = min(limit, *(2 * capacity[s] for s in STAGES if s.startswith("branch_")))
    if instance["assumptions"]["require_pipeline_overlap"]:
        limit = min(limit, (quantity - 1) // starts["stage2"])
    for edge, data in edge_data.items():
        factor = 1 if edge == ("stage1", "stage2") else 2
        if data.get("transport_rate_kg_per_hour") is not None:
            limit = min(limit, factor * _capacity_units_per_slot(data["transport_rate_kg_per_hour"], dt, unit))
        if lags[edge]:
            limit = min(limit, factor * (_mass_units(data["transit_capacity_kg"], unit) // lags[edge]))
    ready2 = 1 + lags[("stage1", "stage2")]
    limit = min(limit, _mass_units(instance["stages"]["stage2"]["input_buffer_capacity_kg"], unit)
                // (starts["stage2"] - ready2 + 1))
    # A 50/50 witness is sufficient for the starter curriculum. Each branch
    # processes positive mass throughout, including the final partial slot.
    if limit < 2:
        raise ValueError("starter witness needs at least two total mass quanta per slot")
    doses, remaining = [], quantity
    while remaining:
        amount = min(limit, remaining)
        if remaining - amount == 1 and amount > 2:
            amount -= 1
        doses.append(amount)
        remaining -= amount
    a_doses, b_doses, extra_a = [], [], True
    for amount in doses:
        a = amount // 2 + int(amount % 2 and extra_a)
        a_doses.append(a)
        b_doses.append(amount - a)
        if amount % 2:
            extra_a = not extra_a
    n = len(doses)
    if instance["assumptions"]["require_pipeline_overlap"] and starts["stage2"] >= n:
        raise ValueError("starter witness cannot satisfy startup overlap")
    start3 = max(starts["stage2"] + 1 + lags[("stage2", f"branch_{branch}_stage3")]
                 for branch in ("a", "b"))
    start4 = max(start3 + 1 + lags[(f"branch_{branch}_stage3", f"branch_{branch}_stage4")]
                 for branch in ("a", "b"))
    for branch in ("a", "b"):
        starts[f"branch_{branch}_stage3"] = start3
        starts[f"branch_{branch}_stage4"] = start4
    feeder_ready = {
        branch: starts[f"branch_{branch}_stage4"] + 1 + lags[(f"branch_{branch}_stage4", "stage5")]
        for branch in ("a", "b")
    }
    starts["stage5"] = max(feeder_ready.values())
    threshold = _mass_units(instance["merge"].get("startup_threshold_kg", 0), unit)
    if threshold > quantity:
        raise ValueError("startup threshold exceeds the full lot")
    startup = {branch: _mass_units(instance["merge"].get("minimum_branch_startup_kg", {}).get(f"branch_{branch}", 0), unit)
               for branch in ("a", "b")}
    sequences = {"a": a_doses, "b": b_doses}
    if any(value > sum(sequences[b]) for b, value in startup.items()):
        raise ValueError("starter feeder minimum exceeds its allocated route mass")
    def available(branch):
        count = max(0, starts["stage5"] - feeder_ready[branch] + 1)
        return sum(sequences[branch][:count])
    while (
        any(available(b) < startup[b] for b in ("a", "b"))
        or sum(available(b) for b in ("a", "b")) < max(1, threshold)
    ):
        starts["stage5"] += 1
    rows = lambda start, values: [{"slot": start + t, "kg": round(amount * unit, 10)} for t, amount in enumerate(values) if amount]
    processing = {stage: rows(starts[stage], a_doses if stage.startswith("branch_a") else
                                             b_doses if stage.startswith("branch_b") else doses) for stage in STAGES}
    departures = {}
    for source, target in EDGES:
        branch = "a" if source.startswith("branch_a") or target.startswith("branch_a") else "b"
        values = doses if source == "stage1" else sequences[branch]
        departures[f"{source}->{target}"] = rows(starts[source] + 1, values)
    # Consume the initial feeder reserve at the machine-5 limit, then follow
    # the incoming flow. Delaying the entire last-stage sequence wastes the
    # reserve and gives unnecessarily long horizons on the minute grid.
    stocks = {"a": 0, "b": 0}
    processing["stage5"] = []
    consumed = {"a": [], "b": []}
    done, t = 0, 0
    while done < quantity:
        for b in ("a", "b"):
            offset = t - feeder_ready[b]
            if 0 <= offset < n:
                stocks[b] += sequences[b][offset]
        take = {"a": 0, "b": 0}
        if t >= starts["stage5"]:
            amount = min(sum(stocks.values()), capacity["stage5"])
            take["a"] = min(stocks["a"], amount)
            take["b"] = amount - take["a"]
            if amount <= 0:
                raise ValueError("starter stage5 greedy construction has an interruption")
            processing["stage5"].append({"slot": t, "kg": round(amount * unit, 10)})
            for b in ("a", "b"):
                stocks[b] -= take[b]
                if take[b]:
                    consumed[b].append({"slot": t, "kg": round(take[b] * unit, 10)})
            done += amount
        t += 1
    finish = t
    return {
        "status": "FEASIBLE",
        "objective": finish,
        "completion_time_minutes": finish * dt,
        "first_processing_slot": starts,
        "processing_kg_per_slot": processing,
        "departures_kg_per_slot": departures,
        "stage5_consumption_by_branch_kg_per_slot": {
            "branch_a_stage4": consumed["a"],
            "branch_b_stage4": consumed["b"],
        },
        "branch_a_total_kg": round(sum(a_doses) * unit, 10),
        "branch_b_total_kg": round(sum(b_doses) * unit, 10),
        "optimality_proven": False,
        "purpose": "feasibility witness for the horizon bound only",
    }


def starter_feasible_schedule(instance: dict[str, Any]) -> dict[str, Any]:
    """Produce a checked witness even when a balanced pipeline cannot run."""
    validate_flow_instance(instance)
    candidate = instance
    try:
        result = _balanced_schedule(candidate)
        if not validate_flow_solution(candidate, result)[0]:
            raise ValueError("unusable balanced witness")
    except ValueError:
        result = solve_flow_instance(candidate, 15)
        if result["status"] != "OPTIMAL" or not validate_flow_solution(candidate, result)[0]:
            raise ValueError(f"no verified starter witness: {result['status']}")
    return dict(result, status="FEASIBLE", optimality_proven=False, purpose="horizon witness only")


def tighten_starter_horizon(instance: dict[str, Any]) -> dict[str, Any]:
    """Set a search estimate without solving or confusing a hint with a deadline."""
    candidate = dict(instance, horizon_slots=None, pause_policy=policy(instance))
    h = search_horizon(candidate)
    return dict(candidate, horizon_slots=h, auto_horizon=True, _auto_bound=h)


def flow_completion_lower_bound(instance: dict[str, Any]) -> int:
    """Relaxed cumulative flow upper envelopes imply a safe completion bound.

    Machine buffers, continuity, route competition and startup overlap are relaxed.
    Thus these envelopes can only overestimate deliverable material. Shared
    stages 1 and 2 also bound the aggregate mass entering the two feeders.
    """
    dt, unit, H = instance["slot_minutes"], instance["mass_quantum_kg"], search_horizon(instance)
    Q = _mass_units(instance["lot"]["quantity_kg"], unit)
    R = {s: _capacity_units_per_slot(v["rate_kg_per_hour"], dt, unit) for s, v in instance["stages"].items()}
    edges = _edge_map(instance)
    L = {e: math.ceil(v["transfer_delay_minutes"] / dt) for e, v in edges.items()}
    def previous(values, t):
        return values[t] if t >= 0 else 0
    def pipe(values, rate, delay=0, start=0):
        out = []
        for t in range(H):
            out.append(min(Q, (out[-1] if out else 0) + (rate if t >= start else 0), previous(values, t-delay)))
        return out
    def transfer(values, e):
        data = edges[e]
        rate = Q if data.get("transport_rate_kg_per_hour") is None else _capacity_units_per_slot(data["transport_rate_kg_per_hour"], dt, unit)
        lag = L[e]
        in_transit = _mass_units(data["transit_capacity_kg"], unit)
        dispatched = []
        for t in range(H):
            # At most one transit buffer's worth can leave in any lag-slot window.
            window = previous(dispatched, t - lag) + in_transit if lag else Q
            dispatched.append(min(previous(values, t - 1), previous(dispatched, t - 1) + rate, window))
        return [previous(dispatched, t - lag) for t in range(H)]
    p1 = [min(Q, (t+1)*R["stage1"]) for t in range(H)]
    p2 = pipe(transfer(p1, ("stage1", "stage2")), R["stage2"],
              start=math.ceil(instance["iti"].get("min_start_lag_minutes", 0)/dt))
    feeders, tails = {}, []
    split = instance["split"]
    shares = ((split["branch_a_fixed_percent"], 100-split["branch_a_fixed_percent"])
              if split["mode"] == "fixed" else (split["branch_a_max_percent"], 100-split["branch_a_min_percent"]))
    blend = instance["merge"].get("blend_ratio")
    for i, b in enumerate(("a", "b")):
        s3, s4 = f"branch_{b}_stage3", f"branch_{b}_stage4"
        maximum = Q * shares[i] // 100
        if blend:
            maximum = min(maximum, Q*blend[f"branch_{b}_parts"]//(blend["branch_a_parts"]+blend["branch_b_parts"]))
        p3 = pipe(transfer(p2, ("stage2", s3)), R[s3])
        p4 = pipe(transfer(p3, (s3, s4)), R[s4])
        feeders[b] = [min(maximum, value) for value in transfer(p4, (s4, "stage5"))]
        tails.append(3+L[("stage2", s3)]+L[(s3, s4)]+L[(s4, "stage5")])
    combined = [min(Q, feeders["a"][t]+feeders["b"][t], previous(p2,t-min(tails))) for t in range(H)]
    threshold = max(1, _mass_units(instance["merge"].get("startup_threshold_kg",0),unit))
    minima = {b: _mass_units(instance["merge"].get("minimum_branch_startup_kg",{}).get(f"branch_{b}",0),unit) for b in ("a","b")}
    threshold = max(threshold,sum(minima.values()))
    first = next((t for t in range(H) if combined[t]>=threshold and all(feeders[b][t]>=minima[b] for b in minima)),H)
    made = pipe(combined,R["stage5"],start=first)
    return next((t + 1 for t, value in enumerate(made) if value >= Q), H + 1)


def build_flow_model(instance: dict[str, Any]) -> dict[str, Any]:
    """Build a CP-SAT flow model and expose its variables for checking.

    q[s,t] is mass processed during slot t. It is available to dispatch from
    the source buffer at the beginning of slot t+1. Edge departure d[e,t]
    arrives at the start of slot t+L, where L=ceil(transfer_delay / slot).
    With L=0, it can be consumed in slot t, but the source mass still came
    from an earlier processing slot.
    """
    validate_flow_instance(instance)
    model = cp_model.CpModel()
    slot_minutes = int(instance["slot_minutes"])
    quantum_kg = float(instance["mass_quantum_kg"])
    quantity = _mass_units(instance["lot"]["quantity_kg"], quantum_kg)
    horizon = search_horizon(instance)
    stages = instance["stages"]
    edge_info = _edge_map(instance)
    capacities = {
        stage_id: _capacity_units_per_slot(
            stage["rate_kg_per_hour"], slot_minutes, quantum_kg
        )
        for stage_id, stage in stages.items()
    }
    lag = {
        key: math.ceil(edge["transfer_delay_minutes"] / slot_minutes)
        for key, edge in edge_info.items()
    }

    processed = {
        stage: [
            model.new_int_var(0, min(quantity, capacities[stage]), f"q_{stage}_{t}")
            for t in range(horizon)
        ]
        for stage in STAGES
    }
    active = {
        stage: [model.new_bool_var(f"active_{stage}_{t}") for t in range(horizon)]
        for stage in STAGES
    }
    first = {
        stage: [model.new_bool_var(f"first_{stage}_{t}") for t in range(horizon)]
        for stage in STAGES
    }
    for stage in STAGES:
        model.add(sum(first[stage]) == 1)
        for t in range(horizon):
            model.add(processed[stage][t] <= capacities[stage] * active[stage][t])
            model.add(first[stage][t] <= active[stage][t])
            model.add(processed[stage][t] >= first[stage][t])
            if t == 0:
                model.add(active[stage][t] == first[stage][t])
            else:
                model.add(
                    active[stage][t]
                    == active[stage][t - 1] + first[stage][t]
                )
    # Stage 2 may only start after stage 1 has reached the specified ITI lag.
    iti_slots = math.ceil(
        instance["iti"].get("min_start_lag_minutes", 0) / slot_minutes
    )
    first_start = {}
    for stage in ("stage1", "stage2"):
        first_start[stage] = model.new_int_var(0, horizon - 1, f"first_start_{stage}")
        model.add(
            first_start[stage]
            == sum(t * first[stage][t] for t in range(horizon))
        )
    model.add(first_start["stage2"] >= first_start["stage1"] + iti_slots)
    # The final positive slot of machine 1 still counts: its output is only
    # complete at the end of that slot. 'active' alone means ever started.
    if instance["assumptions"]["require_pipeline_overlap"]:
        for t in range(horizon):
            model.add(processed["stage1"][t] >= first["stage2"][t])
    if instance["assumptions"]["require_parallel_branches"]:
        for level in (3, 4):
            left, right = f"branch_a_stage{level}", f"branch_b_stage{level}"
            shared = [model.new_bool_var(f"shared_{level}_{t}") for t in range(horizon)]
            model.add_exactly_one(shared)
            for t, witness in enumerate(shared):
                model.add(processed[left][t] >= witness)
                model.add(processed[right][t] >= witness)

    departures: dict[tuple[str, str], list[cp_model.IntVar]] = {}
    arrivals: dict[tuple[str, str], list[Any]] = {}
    transit_stock: dict[tuple[str, str], list[cp_model.IntVar]] = {}
    for key, edge in edge_info.items():
        source, target = key
        if edge.get("transport_rate_kg_per_hour") is None:
            transport_capacity = quantity
        else:
            transport_capacity = _capacity_units_per_slot(
                edge["transport_rate_kg_per_hour"], slot_minutes, quantum_kg
            )
        departures[key] = [
            model.new_int_var(
                0, min(quantity, transport_capacity), f"d_{source}_{target}_{t}"
            )
            for t in range(horizon)
        ]
        delay = lag[key]
        arrivals[key] = [
            departures[key][t - delay] if t >= delay else 0
            for t in range(horizon)
        ]
        transit_capacity = min(
            quantity, _mass_units(edge["transit_capacity_kg"], quantum_kg)
        )
        transit = [
            model.new_int_var(
                0, transit_capacity, f"transit_{source}_{target}_{t}"
            )
            for t in range(horizon + 1)
        ]
        transit_stock[key] = transit
        model.add(transit[0] == 0)
        for t in range(horizon):
            model.add(
                transit[t + 1]
                == transit[t] + departures[key][t] - arrivals[key][t]
            )
        model.add(transit[horizon] == 0)

    # Source buffers contain completed output that has not yet departed.
    output_stock = {
        stage: [
            model.new_int_var(0, quantity, f"outstock_{stage}_{t}")
            for t in range(horizon + 1)
        ]
        for stage in STAGES[:-1]
    }
    for stage in STAGES[:-1]:
        model.add(output_stock[stage][0] == 0)
        outgoing = [key for key in edge_info if key[0] == stage]
        out_capacity = min(
            quantity,
            _mass_units(stages[stage]["output_buffer_capacity_kg"], quantum_kg),
        )
        for t in range(horizon):
            model.add(output_stock[stage][t] <= out_capacity)
            model.add(
                sum(departures[key][t] for key in outgoing)
                <= output_stock[stage][t]
            )
            model.add(
                output_stock[stage][t + 1]
                == output_stock[stage][t]
                + processed[stage][t]
                - sum(departures[key][t] for key in outgoing)
            )
            model.add(output_stock[stage][t + 1] <= out_capacity)
        model.add(output_stock[stage][horizon] == 0)

    # Intermediate input inventories. Stage 1 is supplied by a finite raw lot.
    input_stock: dict[str, list[Any]] = {}
    raw_stock = [
        model.new_int_var(0, quantity, f"rawstock_{t}")
        for t in range(horizon + 1)
    ]
    model.add(raw_stock[0] == quantity)
    for t in range(horizon):
        model.add(processed["stage1"][t] <= raw_stock[t])
        model.add(raw_stock[t + 1] == raw_stock[t] - processed["stage1"][t])
    model.add(raw_stock[horizon] == 0)

    merge_inputs = ("branch_a_stage4", "branch_b_stage4")
    for stage in STAGES[1:-1]:
        incoming = [key for key in edge_info if key[1] == stage]
        assert len(incoming) == 1
        key = incoming[0]
        capacity = min(
            quantity,
            _mass_units(stages[stage]["input_buffer_capacity_kg"], quantum_kg),
        )
        stock = [
            model.new_int_var(0, capacity, f"instock_{stage}_{t}")
            for t in range(horizon + 1)
        ]
        input_stock[stage] = stock
        model.add(stock[0] == 0)
        for t in range(horizon):
            arrived = arrivals[key][t]
            model.add(stock[t] + arrived <= capacity)
            model.add(processed[stage][t] <= stock[t] + arrived)
            model.add(
                stock[t + 1] == stock[t] + arrived - processed[stage][t]
            )
        model.add(stock[horizon] == 0)

    # Stage 2's output is dispatched into the two coupled processing routes.
    branch_a_key = ("stage2", "branch_a_stage3")
    branch_b_key = ("stage2", "branch_b_stage3")
    share_a = sum(departures[branch_a_key])
    share_b = sum(departures[branch_b_key])
    model.add(share_a + share_b == quantity)
    split = instance["split"]
    low = int(split["branch_a_min_percent"])
    high = int(split["branch_a_max_percent"])
    model.add(100 * share_a >= low * quantity)
    model.add(100 * share_a <= high * quantity)
    if split["mode"] == "fixed":
        model.add(100 * share_a == int(split["branch_a_fixed_percent"]) * quantity)
    model.add(
        sum(processed["branch_a_stage3"]) == share_a
    )
    model.add(
        sum(processed["branch_a_stage4"]) == share_a
    )
    model.add(
        sum(processed["branch_b_stage3"]) == share_b
    )
    model.add(
        sum(processed["branch_b_stage4"]) == share_b
    )

    mode = policy(instance)
    blocked = {s: closures(instance, s, horizon) for s in STAGES}
    fine_ends = {}
    open_runs = {}
    if mode != "flexible":
        # Explicit finish boundaries avoid reifying cumulative-mass comparisons
        # for every stage and every minute. Active means started, while done
        # means the finish boundary has been reached before this slot.
        for stage in STAGES:
            end = model.new_int_var(1, horizon, f"finish_{stage}")
            fine_ends[stage] = end
            done_flags = []
            open_runs[stage] = []
            for t in range(horizon):
                done = model.new_bool_var(f"ended_{stage}_{t}")
                done_flags.append(done)
                model.add(end <= t).only_enforce_if(done)
                model.add(end > t).only_enforce_if(done.Not())
                running = active[stage][t] - done
                open_runs[stage].append(running)
                if mode == "non_interruptible" or not blocked[stage]:
                    model.add(processed[stage][t] >= running)
                model.add(processed[stage][t] <= capacities[stage] * running)
            model.add(end == sum(1-d for d in done_flags))
            if mode == "calendar_only" and blocked[stage]:
                model.add_element(end - 1, processed[stage], model.new_int_var(1, quantity, f"last_{stage}"))

    # Stage 5 preserves branch provenance. Each feeder has its own finite
    # inventory, and the shared machine rate applies to combined processing.
    stage5_stock: dict[str, list[cp_model.IntVar]] = {}
    for branch in merge_inputs:
        key = (branch, "stage5")
        cap = min(
            _mass_units(
                instance["merge"]["input_buffer_capacity_kg"][
                    "branch_a" if branch == "branch_a_stage4" else "branch_b"
                ],
                quantum_kg,
            ),
            quantity,
        )
        stock = [
            model.new_int_var(0, cap, f"instock_stage5_{branch}_{t}")
            for t in range(horizon + 1)
        ]
        stage5_stock[branch] = stock
        model.add(stock[0] == 0)
        model.add(stock[horizon] == 0)

    consume_a = [
        model.new_int_var(0, quantity, f"consume_stage5_a_{t}")
        for t in range(horizon)
    ]
    consume_b = [
        model.new_int_var(0, quantity, f"consume_stage5_b_{t}")
        for t in range(horizon)
    ]
    for t in range(horizon):
        edge_a = ("branch_a_stage4", "stage5")
        edge_b = ("branch_b_stage4", "stage5")
        arrive_a = arrivals[edge_a][t]
        arrive_b = arrivals[edge_b][t]
        model.add(consume_a[t] <= stage5_stock["branch_a_stage4"][t] + arrive_a)
        model.add(consume_b[t] <= stage5_stock["branch_b_stage4"][t] + arrive_b)
        model.add(
            stage5_stock["branch_a_stage4"][t] + arrive_a
            <= _mass_units(
                instance["merge"]["input_buffer_capacity_kg"]["branch_a"],
                quantum_kg,
            )
        )
        model.add(
            stage5_stock["branch_b_stage4"][t] + arrive_b
            <= _mass_units(
                instance["merge"]["input_buffer_capacity_kg"]["branch_b"],
                quantum_kg,
            )
        )
        model.add(
            stage5_stock["branch_a_stage4"][t + 1]
            == stage5_stock["branch_a_stage4"][t] + arrive_a - consume_a[t]
        )
        model.add(
            stage5_stock["branch_b_stage4"][t + 1]
            == stage5_stock["branch_b_stage4"][t] + arrive_b - consume_b[t]
        )
        model.add(
            processed["stage5"][t] == consume_a[t] + consume_b[t]
        )
        # The first positive stage-5 slot may only start after enough total
        # material is available. Inventory constraints also guard each branch.
        threshold = _mass_units(
            instance["merge"].get("startup_threshold_kg", 0), quantum_kg
        )
        available_total = (
            stage5_stock["branch_a_stage4"][t]
            + arrive_a
            + stage5_stock["branch_b_stage4"][t]
            + arrive_b
        )
        model.add(available_total >= max(1, threshold) * first["stage5"][t])
        model.add(
            stage5_stock["branch_a_stage4"][t] + arrive_a
            >= _mass_units(
                instance["merge"].get("minimum_branch_startup_kg", {}).get(
                    "branch_a", 0
                ),
                quantum_kg,
            )
            * first["stage5"][t]
        )
        model.add(
            stage5_stock["branch_b_stage4"][t] + arrive_b
            >= _mass_units(
                instance["merge"].get("minimum_branch_startup_kg", {}).get(
                    "branch_b", 0
                ),
                quantum_kg,
            )
            * first["stage5"][t]
        )

    # Optional recipe ratios apply cumulatively to stage-5 consumption. They are
    # omitted for the baseline same-material merge.
    blend = instance["merge"].get("blend_ratio")
    if blend:
        a_parts = int(blend["branch_a_parts"])
        b_parts = int(blend["branch_b_parts"])
        model.add(a_parts * sum(consume_b) == b_parts * sum(consume_a))

    model.add(sum(processed["stage5"]) == quantity)
    if fine_ends:
        completion = fine_ends["stage5"]
        finished = []
        model.minimize(completion)
    else:
        completion = model.new_int_var(1, horizon, "completion_slot")
        finished = [model.new_bool_var(f"finished_by_{t}") for t in range(horizon)]
        cumulative_stage5 = [
            model.new_int_var(0, quantity, f"completed_stage5_{t}")
            for t in range(horizon)
        ]
        for t in range(horizon):
            if t == 0:
                model.add(cumulative_stage5[t] == processed["stage5"][t])
            else:
                model.add(
                    cumulative_stage5[t]
                    == cumulative_stage5[t - 1] + processed["stage5"][t]
                )
            model.add(cumulative_stage5[t] >= quantity * finished[t])
            model.add(cumulative_stage5[t] <= quantity - 1 + finished[t])
            if t > 0:
                model.add(finished[t] >= finished[t - 1])
        model.add(completion == 1 + sum(1 - flag for flag in finished))
        model.minimize(completion)

    preparing, restarts = _apply_calendar(instance, model, processed, first, departures, arrivals,
                                          open_runs, blocked, horizon, capacities)
    if instance.get("deadline_minutes") is not None:
        model.add(completion <= instance["deadline_minutes"])
    criterion = instance.get("secondary_objective", "none")
    secondary = None
    if criterion == "restarts":
        secondary = sum(restarts)
        model.minimize((len(STAGES) * horizon + 1) * completion + secondary)
    elif criterion == "inventory":
        # Physical WIP after each slot = raw input consumed minus finished goods.
        secondary = sum((horizon - t) * (processed["stage1"][t] - processed["stage5"][t])
                        for t in range(horizon))
        model.minimize((quantity * horizon + 1) * completion + secondary)
    return {
        "model": model,
        "secondary": secondary,
        "preparing": preparing,
        "processed": processed,
        "active": active,
        "first": first,
        "departures": departures,
        "arrivals": arrivals,
        "transit_stock": transit_stock,
        "output_stock": output_stock,
        "input_stock": input_stock,
        "raw_stock": raw_stock,
        "stage5_stock": stage5_stock,
        "consume_a": consume_a,
        "consume_b": consume_b,
        "finishes": finished,
        "completion": completion,
        "fine_ends": fine_ends,
        "mass_units": quantity,
        "rate_capacity_units_per_slot": capacities,
        "transfer_lag_slots": lag,
        "iti_lag_slots": iti_slots,
    }


def _apply_calendar(x, model, q, first, dispatch, arrivals, spans, closed, h, caps):
    mode = policy(x)
    release = x.get("release_time_minutes", 0)
    resources = x.get("shared_resources", {})
    setups = {s: [[] for _ in range(h)] for s in STAGES}
    restarts = []
    if transport := resources.get("transport_rate_kg_per_hour"):
        cap = _capacity_units_per_slot(transport, 1, 0.1)
        for t in range(h):
            model.add(sum(series[t] for series in dispatch.values()) <= cap)
    for s in STAGES:
        start_limit = x.get("machine_available_from", {}).get(s, 0)
        initial = x.get("setup_times", {}).get(s, 0)
        back = x.get("restart_times", {}).get(s, 0)
        # The first positive minute after a gap triggers exactly one restart.
        track = (back or x.get("secondary_objective") == "restarts") and (
            mode == "flexible" or mode == "calendar_only" and closed[s])
        previous = 0
        last_closed = -1
        for t in range(h):
            if t in closed[s]:
                last_closed = t
                if (mode == "calendar_only" and back and t + 1 not in closed[s]
                        and any(u in closed[s] for u in range(t + 1, min(h, t + back + 2)))):
                    # A new outage would split the mandatory restart or its first dose.
                    model.add(spans[s][t] == 0)
                if not x.get("dispatch_during_downtime", True):
                    for edge in EDGES:
                        if edge[0] == s:
                            model.add(dispatch[edge][t] == 0)
            if t in closed[s] or t < start_limit or s == "stage1" and t < release:
                model.add(q[s][t] == 0)
            elif mode == "calendar_only" and closed[s]:
                # During a restart only a machine that ran before the outage must wait.
                if last_closed >= 0 and t - last_closed <= back:
                    prior = sum(first[s][:last_closed])
                    model.add(q[s][t] >= spans[s][t] - prior)
                    model.add(q[s][t] <= caps[s] * (1 - prior))
                else:
                    model.add(q[s][t] >= spans[s][t])
            if initial:
                begin = t - initial
                if begin < start_limit or last_closed >= begin:
                    model.add(first[s][t] == 0)
                else:
                    for u in range(begin, t):
                        setups[s][u].append(first[s][t])
                    if not x.get("allow_anticipatory_setup", True):
                        if s == "stage1":
                            if begin < release:
                                model.add(first[s][t] == 0)
                        else:
                            stock = {a: sum(v[:begin+1]) for (a, b), v in arrivals.items() if b == s}
                            need = 1
                            if s == "stage5":
                                merge = x["merge"]
                                need = max(1, _mass_units(merge.get("startup_threshold_kg", 0), 0.1))
                                for b in ("branch_a", "branch_b"):
                                    minimum = _mass_units(merge.get("minimum_branch_startup_kg", {}).get(b, 0), 0.1)
                                    model.add(stock[b + "_stage4"] >= minimum * first[s][t])
                            model.add(sum(stock.values()) >= need * first[s][t])
            if track:
                positive = model.new_bool_var(f"run_{s}_{t}")
                model.add(q[s][t] >= positive)
                model.add(q[s][t] <= caps[s] * positive)
                again = model.new_bool_var(f"restarting_{s}_{t}")
                model.add(again >= positive - previous - first[s][t])
                model.add(again <= positive - first[s][t])
                model.add(again + previous <= 1)
                restarts.append(again)
                if t - back < start_limit or last_closed >= t - back:
                    model.add(again == 0)
                else:
                    for u in range(t - back, t):
                        setups[s][u].append(again)
                previous = positive

    prep = {s: [sum(items) for items in seq] for s, seq in setups.items()}
    for t in range(h):
        for s in STAGES:
            if setups[s][t]:
                model.add(q[s][t] <= caps[s] * (1 - prep[s][t]))
        if operators := resources.get("operators"):
            model.add(sum(prep[s][t] for s in STAGES) <= operators)
    return prep, restarts


def freeze_history(built: dict, x: dict, history: dict, cut: int) -> None:
    """Fix past events, preserving inventory, provenance, transit and ongoing preparation."""
    model = built["model"]
    if type(cut) is not int or not 0 <= cut <= len(built["consume_a"]):
        raise ValueError("history boundary must be inside the planning horizon")
    def fix(variables, rows):
        values = {row["slot"]: _mass_units(row["kg"], 0.1) for row in rows}
        for t in range(cut):
            model.add(variables[t] == values.get(t, 0))
    prep = preparation_slots(x, history)
    for s in STAGES:
        rows = history["processing_kg_per_slot"][s]
        fix(built["processed"][s], rows)
        for t in range(cut):
            model.add(built["preparing"][s][t] == int(t in prep[s]))
        if cut - 1 in prep[s]:
            target = min(r["slot"] for r in rows if r["kg"] > 0 and r["slot"] >= cut)
            if target >= len(built["processed"][s]):
                model.add(False)
            else:
                model.add(built["processed"][s][target] >= 1)
    for (a, b), variables in built["departures"].items():
        fix(variables, history["departures_kg_per_slot"][f"{a}->{b}"])
    for branch in ("a", "b"):
        fix(built["consume_" + branch], history["stage5_consumption_by_branch_kg_per_slot"][f"branch_{branch}_stage4"])


def _structural_conflict(x: dict) -> bool:
    """Horizon-independent certificates for incompatible startup and routing requirements."""
    units = lambda mass: _mass_units(mass, 0.1)
    quantity = units(x["lot"]["quantity_kg"])
    split, merge = x["split"], x["merge"]
    caps = [units(merge["input_buffer_capacity_kg"][b]) for b in ("branch_a", "branch_b")]
    minima = [units(merge.get("minimum_branch_startup_kg", {}).get(b, 0)) for b in ("branch_a", "branch_b")]
    low = max((quantity * split["branch_a_min_percent"] + 99) // 100, minima[0])
    high = min(quantity * split["branch_a_max_percent"] // 100, quantity - minima[1])
    if split["mode"] == "fixed":
        fixed = quantity * split["branch_a_fixed_percent"] // 100
        low, high = max(low, fixed), min(high, fixed)
    if blend := merge.get("blend_ratio"):
        n, r = divmod(quantity * blend["branch_a_parts"], blend["branch_a_parts"] + blend["branch_b_parts"])
        if r or not low <= n <= high:
            return True
    if low > high or any(req > cap for req, cap in zip(minima, caps)):
        return True
    if units(merge.get("startup_threshold_kg", 0)) > min(quantity, sum(caps)):
        return True
    if policy(x) != "flexible" and x["assumptions"]["require_pipeline_overlap"]:
        windows = [*x.get("shift_calendar", []), *x.get("downtimes", {}).get("stage1", [])]
        slack = (sum(b-a+x.get("restart_times", {}).get("stage1", 0) for a, b in windows)
                 if policy(x) == "calendar_only" else 0)
        earliest = max(math.ceil(x["iti"].get("min_start_lag_minutes", 0)),
                       1 + math.ceil(_edge_map(x)["stage1", "stage2"]["transfer_delay_minutes"]))
        if earliest >= quantity + slack:
            return True
    return False


def solve_flow_instance(
    instance: dict[str, Any], time_limit_seconds: float = 10.0, *,
    history: dict | None = None, freeze_until: int = 0,
) -> dict[str, Any]:
    """Optimize a minute-grid instance; a timeout is never evidence of infeasibility."""
    if (type(time_limit_seconds) not in (float, int) or not math.isfinite(time_limit_seconds)
            or time_limit_seconds <= 0):
        raise ValueError("time_limit_seconds must be finite and positive")
    validate_flow_instance(instance)
    if type(freeze_until) is not int or freeze_until < 0 or freeze_until and not history:
        raise ValueError("freeze_until requires a matching prior plan")
    if _structural_conflict(instance):
        return {"status": "INFEASIBLE", "objective": None}
    h, limit = horizon_limits(instance)
    if freeze_until and explicit_horizon(instance) is None:
        limit += freeze_until
        if instance.get("deadline_minutes") is not None:
            limit = min(limit, max(1, instance["deadline_minutes"]))
        h = min(limit, h + freeze_until)
    started = time.monotonic()
    while True:
        if h < freeze_until:
            return {"status": "INFEASIBLE", "objective": None}
        remaining = time_limit_seconds - (time.monotonic() - started)
        if remaining <= 0:
            return {"status": "UNKNOWN", "objective": None}
        result = _solve_bounded(dict(instance, auto_horizon=False, horizon_slots=h), remaining,
                                history, freeze_until)
        if result["status"] != "INFEASIBLE" or h >= limit:
            return result
        h = min(limit, h * 2)


def _solve_bounded(instance, time_limit_seconds, history, freeze_until):
    built = build_flow_model(instance)
    built["model"].add(built["completion"] >= flow_completion_lower_bound(instance))
    if history is not None:
        freeze_history(built, instance, history, freeze_until)
    elif not any(instance.get(k) for k in ("shift_calendar", "downtimes", "release_time_minutes",
                                            "machine_available_from", "setup_times")):
        built["model"].add(built["first"]["stage1"][0] == 1)
    try:
        hint = _balanced_schedule(instance)
        if hint["objective"] <= instance["horizon_slots"] and validate_flow_solution(instance, hint)[0]:
            unit = instance["mass_quantum_kg"]
            vectors = [(built["processed"][s], hint["processing_kg_per_slot"][s]) for s in STAGES]
            vectors.extend((built["departures"][e], hint["departures_kg_per_slot"][f"{e[0]}->{e[1]}"]) for e in EDGES)
            vectors.extend((built[field], hint["stage5_consumption_by_branch_kg_per_slot"][branch])
                           for field, branch in (("consume_a", "branch_a_stage4"), ("consume_b", "branch_b_stage4")))
            for variables, rows in vectors:
                amounts = {r["slot"]: _mass_units(r["kg"], unit) for r in rows}
                for t, variable in enumerate(variables):
                    built["model"].add_hint(variable, amounts.get(t, 0))
            for s in STAGES:
                start = hint["first_processing_slot"][s]
                for t in range(instance["horizon_slots"]):
                    built["model"].add_hint(built["first"][s][t], int(t == start))
                    built["model"].add_hint(built["active"][s][t], int(t >= start))
    except ValueError:
        # Starter hints cover the generated curriculum. Other valid input
        # instances are solved without this optional search assistance.
        pass
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit_seconds
    solver.parameters.num_search_workers = 8
    solver.parameters.random_seed = 0
    solver.parameters.cp_model_probing_level = 0
    solver.parameters.max_presolve_iterations = 1
    status = solver.solve(built["model"])
    status_name = solver.status_name(status)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return {"status": status_name, "objective": None}
    if status != cp_model.OPTIMAL:
        return {
            "status": status_name,
            "objective": None,
            "best_bound": solver.best_objective_bound,
        }
    slot_minutes = int(instance["slot_minutes"])
    quantum_kg = float(instance["mass_quantum_kg"])
    schedule = {
        stage: [
            round(solver.value(value) * quantum_kg, 10) for value in built["processed"][stage]
        ]
        for stage in STAGES
    }
    departures = {
        f"{source}->{target}": [
            round(solver.value(value) * quantum_kg, 10) for value in values
        ]
        for (source, target), values in built["departures"].items()
    }
    consume = {
        "branch_a_stage4": [
            round(solver.value(value) * quantum_kg, 10) for value in built["consume_a"]
        ],
        "branch_b_stage4": [
            round(solver.value(value) * quantum_kg, 10) for value in built["consume_b"]
        ],
    }
    first_slots = {
        stage: next(
            t
            for t, flag in enumerate(built["first"][stage])
            if solver.boolean_value(flag)
        )
        for stage in STAGES
    }
    completion_slot = solver.value(built["completion"])
    nonzero = lambda values: [
        {"slot": slot, "kg": amount}
        for slot, amount in enumerate(values)
        if amount
    ]
    return {
        "status": status_name,
        **({"secondary_value": solver.value(built["secondary"])} if built["secondary"] is not None else {}),
        **({"tardiness_minutes": max(0, completion_slot - instance["due_date_minutes"])}
           if instance.get("due_date_minutes") is not None else {}),
        "objective": completion_slot,
        "completion_time_minutes": completion_slot * slot_minutes,
        "first_processing_slot": first_slots,
        "processing_kg_per_slot": {
            stage: nonzero(values) for stage, values in schedule.items()
        },
        "departures_kg_per_slot": {
            edge: nonzero(values) for edge, values in departures.items()
        },
        "stage5_consumption_by_branch_kg_per_slot": {
            branch: nonzero(values) for branch, values in consume.items()
        },
        "branch_a_total_kg": round(sum(departures["stage2->branch_a_stage3"]), 8),
        "branch_b_total_kg": round(sum(departures["stage2->branch_b_stage3"]), 8),
        "solver_wall_time_seconds": solver.wall_time,
    }


def execute_flow_target(
    instance: dict[str, Any], label: str, language: str = "en", *, time_limit_seconds: float = 120.0
) -> dict[str, Any]:
    """Execute only a freshly rendered flow target in a bounded subprocess."""
    from .program import build_standalone_flow_code
    from fjsp_forge.common.execution import _execute_verified_python

    validate_flow_instance(instance)
    output = _execute_verified_python(
        build_standalone_flow_code(instance, language, time_limit_seconds=time_limit_seconds), label,
        timeout_seconds=time_limit_seconds + 30.0,
        max_output_bytes=1_000_000,
    )
    result = json.loads(output)
    valid, errors = validate_flow_solution(instance, result)
    if not valid or result.get("status") != "OPTIMAL":
        raise ValueError(f"{label}: invalid standalone target result ({result.get('status')}): {errors}")
    return result
