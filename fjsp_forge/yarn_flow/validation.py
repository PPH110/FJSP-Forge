"""Solver-independent replay of a sparse schedule in integer mass quanta."""
from __future__ import annotations

import math
from typing import Any

from .schema import EDGES, STAGES, validate_flow_instance
from .calendar import explicit_horizon, policy


def validate_flow_solution(
    instance: dict[str, Any], result: dict[str, Any]
) -> tuple[bool, list[str]]:
    """Independently check mass, rate, routing, lag, and output claims."""
    from fractions import Fraction

    errors: list[str] = []
    try:
        validate_flow_instance(instance)
    except (KeyError, TypeError, ValueError, OverflowError, AttributeError) as exc:
        return False, [f"invalid instance: {exc}"]
    if not isinstance(result, dict) or result.get("status") not in ("OPTIMAL", "FEASIBLE"):
        return False, ["result does not contain a feasible schedule"]
    quantum_decimal = Fraction(str(instance["mass_quantum_kg"]))
    slot_minutes = int(instance["slot_minutes"])

    def grid_count(value: int | float, step: Fraction, label: str) -> int:
        units = Fraction(str(value)) / step
        if units.denominator == 1:
            return units.numerator
        nearest = round(units)
        # Never let a nonzero decimal amount create a positive witness by
        # rounding it to zero or hide a material difference at large scales.
        if type(value) is float and nearest > 0:
            discrepancy = abs(units - nearest)
            if discrepancy <= Fraction(1, 10**10) and discrepancy * step <= 8 * Fraction.from_float(math.ulp(value)):
                return nearest
        raise ValueError(f"{label} is off the declared mass grid")

    def mass_units(value: Any, label: str) -> int:
        """Read decimal kilograms as exact grid units.

        A solver quantity serialized as ``int_units * float(quantum)`` may
        stringify to its adjacent binary float, such as 0.30000000000000004
        for three 0.1-kg units. A few ULPs of representation error from an
        ordinary accumulated float sum are also accepted, capped at 1e-10 of
        one quantum. Positive sub-quantum values never become zero.
        """
        if type(value) not in (int, float):
            raise ValueError(f"{label} mass must be numeric")
        try:
            finite_value = float(value)
        except OverflowError as exc:
            raise ValueError(f"{label} mass is too large") from exc
        if not math.isfinite(finite_value) or value < 0:
            raise ValueError(f"{label} mass must be finite and nonnegative")
        return grid_count(value, quantum_decimal, f"{label} mass")

    def rate_units(rate_kg_per_hour: Any, label: str) -> int:
        units = grid_count(rate_kg_per_hour, 60 * quantum_decimal / slot_minutes, f"{label} rate")
        if units < 1:
            raise ValueError(f"{label} rate is off the declared mass grid")
        return units

    stages = instance["stages"]
    finish = result.get("completion_time_minutes")
    if type(finish) is not int or finish <= 0:
        return False, ["completion time must be a positive integer"]
    horizon = explicit_horizon(instance)
    if horizon is None:
        from .calendar import horizon_limits
        if finish > horizon_limits(instance)[1]:
            return False, ["completion exceeds the automatic replay envelope"]
        horizon = finish
    if finish > horizon or (instance.get("deadline_minutes") is not None and finish > instance["deadline_minutes"]):
        return False, ["hard completion limit exceeded"]
    if instance.get("due_date_minutes") is not None and (
            type(result.get("tardiness_minutes")) is not int or
            result["tardiness_minutes"] != max(0, finish - instance["due_date_minutes"])):
        return False, ["incorrect tardiness"]
    process = {stage: [0] * horizon for stage in STAGES}
    depart = {key: [0] * horizon for key in EDGES}
    try:
        quantity = mass_units(instance["lot"]["quantity_kg"], "lot")
        capacities = {stage: rate_units(stages[stage]["rate_kg_per_hour"], stage) for stage in STAGES}
        input_caps = {stage: mass_units(stages[stage]["input_buffer_capacity_kg"], f"{stage} input buffer")
                      for stage in STAGES[1:-1]}
        output_caps = {stage: mass_units(stages[stage]["output_buffer_capacity_kg"], f"{stage} output buffer")
                       for stage in STAGES[:-1]}
        transit_caps = {(e["source"], e["target"]): mass_units(e["transit_capacity_kg"], "transit capacity")
                        for e in instance["edges"]}
        transfer_caps = {(e["source"], e["target"]): rate_units(e["transport_rate_kg_per_hour"], "transfer")
                         for e in instance["edges"] if e.get("transport_rate_kg_per_hour") is not None}
        merge_caps = {branch: mass_units(instance["merge"]["input_buffer_capacity_kg"][branch], f"stage5 {branch} input buffer")
                      for branch in ("branch_a", "branch_b")}
        merge_minima = {branch: mass_units(instance["merge"].get("minimum_branch_startup_kg", {}).get(branch, 0), f"{branch} startup")
                        for branch in ("branch_a", "branch_b")}
        startup_threshold = mass_units(instance["merge"].get("startup_threshold_kg", 0), "startup threshold")
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        return False, [f"invalid instance: {exc}"]

    def load_sparse_rows(
        rows_by_key: dict,
        target_by_key: dict,
        allowed_keys: set,
        label: str,
    ) -> None:
        if not isinstance(rows_by_key, dict) or set(rows_by_key) != allowed_keys:
            raise ValueError(f"{label} keys do not match the instance topology")
        for key, rows in rows_by_key.items():
            if not isinstance(rows, list):
                raise ValueError(f"{label} rows for {key} are not a list")
            seen_slots = set()
            for row in rows:
                slot = row["slot"]
                if type(slot) is not int:
                    raise ValueError(f"{label} slots must be integers")
                if slot < 0 or slot >= horizon:
                    raise ValueError(f"{label} slot {slot} lies outside the horizon")
                if slot in seen_slots:
                    raise ValueError(f"{label} has duplicate entries for slot {slot}")
                units = mass_units(row["kg"], label)
                seen_slots.add(slot)
                target_by_key[key][slot] = units

    try:
        load_sparse_rows(
            result["processing_kg_per_slot"],
            process,
            set(STAGES),
            "processing",
        )
        departure_names = {f"{source}->{target}" for source, target in EDGES}
        departure_targets = {
            f"{source}->{target}": depart[(source, target)] for source, target in EDGES
        }
        load_sparse_rows(
            result["departures_kg_per_slot"],
            departure_targets,
            departure_names,
            "departures",
        )

        def reported_total(branch: str, edge: tuple[str, str], label: str) -> int:
            value = result.get(f"{branch}_total_kg")
            try:
                return mass_units(value, label)
            except ValueError:
                # Callers may report an ordinary floating sum of hundreds
                # of valid doses. Accept that exact sum, with the integer total
                # established independently from its already checked summands.
                rows = result["departures_kg_per_slot"][f"{edge[0]}->{edge[1]}"]
                count = sum(depart[edge])
                if type(value) is float and math.isfinite(value) and count > 0:
                    # Reproduce left-to-right addition even on Python >=3.12,
                    # where built-in sum() uses compensated summation.
                    sequential_total = 0.0
                    for row in rows:
                        sequential_total += row["kg"]
                    if value == sequential_total and abs(Fraction(str(value)) / quantum_decimal - count) < Fraction(1, 10**7):
                        return count
                raise

        total_a = reported_total("branch_a", ("stage2", "branch_a_stage3"), "reported branch A total")
        total_b = reported_total("branch_b", ("stage2", "branch_b_stage3"), "reported branch B total")
    except (KeyError, ValueError, TypeError, IndexError) as exc:
        return False, [f"invalid schedule shape: {exc}"]

    route_a_reported = sum(depart[("stage2", "branch_a_stage3")])
    route_b_reported = sum(depart[("stage2", "branch_b_stage3")])
    expected_stage_mass = {
        "stage1": quantity,
        "stage2": quantity,
        "branch_a_stage3": route_a_reported,
        "branch_a_stage4": route_a_reported,
        "branch_b_stage3": route_b_reported,
        "branch_b_stage4": route_b_reported,
        "stage5": quantity,
    }
    for stage in STAGES:
        cap = capacities[stage]
        if any(value < 0 or value > cap for value in process[stage]):
            errors.append(f"{stage} per-slot rate exceeded")
        if sum(process[stage]) != expected_stage_mass[stage]:
            errors.append(
                f"{stage} total processed mass is not "
                f"{float(expected_stage_mass[stage] * quantum_decimal)} kg"
            )
    mode = policy(instance)
    operators = [0] * horizon
    release = instance.get("release_time_minutes", 0)
    resources = instance.get("shared_resources", {})
    restart_count = 0
    for stage in STAGES:
        windows = [*instance.get("shift_calendar", []), *instance.get("downtimes", {}).get(stage, [])]
        blocked = {t for a, b in windows for t in range(a, min(b, horizon))}
        ready = instance.get("machine_available_from", {}).get(stage, 0)
        positive = [t for t, v in enumerate(process[stage]) if v]
        if not positive:
            errors.append(f"{stage} never started")
            continue
        if stage == "stage1" and positive[0] < release:
            errors.append("processing precedes lot release")
        if positive[0] < ready or blocked.intersection(positive):
            errors.append(f"{stage} processed while unavailable")
        if not instance.get("dispatch_during_downtime", True):
            if any(seq[t] for (s, _), seq in depart.items() if s == stage for t in blocked):
                errors.append(f"{stage} dispatched while closed")
        for i, start in enumerate(positive):
            if i and positive[i-1] + 1 == start:
                continue
            duration = instance.get("restart_times" if i else "setup_times", {}).get(stage, 0)
            begin = start - duration
            if begin < ready or i and begin <= positive[i - 1] or any(t in blocked for t in range(begin, start)):
                errors.append(f"{stage} lacks a contiguous preparation window")
                continue
            for t in range(begin, start):
                operators[t] += 1
            if i:
                restart_count += 1
                if mode == "non_interruptible":
                    errors.append(f"{stage} has an interruption during continuous processing")
                if mode == "calendar_only":
                    # Resume immediately after the (possibly overlapping) outages.
                    resumed = positive[i-1] + 1
                    if resumed not in blocked:
                        errors.append(f"{stage} has an interruption outside the calendar")
                    while resumed in blocked:
                        resumed += 1
                    if resumed != begin:
                        errors.append(f"{stage} did not resume immediately after closure")
            elif duration and not instance.get("allow_anticipatory_setup", True):
                if stage == "stage1":
                    if begin < release:
                        errors.append("setup precedes lot release")
                else:
                    ready_stock = {}
                    for e in instance["edges"]:
                        if e["target"] == stage:
                            end = max(0, begin + 1 - math.ceil(e["transfer_delay_minutes"]))
                            ready_stock[e["source"]] = sum(depart[e["source"], stage][:end])
                    if sum(ready_stock.values()) < (max(1, startup_threshold) if stage == "stage5" else 1):
                        errors.append(f"{stage} setup precedes material availability")
                    if stage == "stage5" and any(ready_stock[b + "_stage4"] < merge_minima[b] for b in merge_minima):
                        errors.append("stage5 setup precedes branch readiness")
    if resources.get("operators") and max(operators) > resources["operators"]:
        errors.append("shared preparation operator capacity exceeded")
    if limit := resources.get("transport_rate_kg_per_hour"):
        if max(map(sum, zip(*depart.values()))) > rate_units(limit, "shared transport"):
            errors.append("shared transport capacity exceeded")
    secondary = instance.get("secondary_objective", "none")
    if secondary != "none":
        if secondary == "inventory":
            wip, expected = 0, 0
            for raw, shipped in zip(process["stage1"], process["stage5"]):
                wip += raw - shipped
                expected += wip
        else:
            expected = restart_count
        if type(result.get("secondary_value")) is not int or result["secondary_value"] != expected:
            errors.append("incorrect secondary objective value")

    if instance["assumptions"]["require_pipeline_overlap"]:
        start2 = next((t for t, v in enumerate(process["stage2"]) if v > 0), None)
        if start2 is None or process["stage1"][start2] <= 0:
            errors.append("stage1 must be processing at stage2 startup")
    if instance["assumptions"]["require_parallel_branches"]:
        for level in (3, 4):
            left, right = process[f"branch_a_stage{level}"], process[f"branch_b_stage{level}"]
            if not any(a > 0 and b > 0 for a, b in zip(left, right)):
                errors.append(f"stage{level} branches never process in parallel")

    for edge in EDGES:
        edge_record = next(
            item
            for item in instance["edges"]
            if (item["source"], item["target"]) == edge
        )
        values = depart[edge]
        transfer_cap = edge_record.get("transport_rate_kg_per_hour")
        if transfer_cap is not None:
            per_slot = transfer_caps[edge]
            if any(value > per_slot for value in values):
                errors.append(f"{edge[0]}->{edge[1]} transfer rate exceeded")
        lag = math.ceil(edge_record["transfer_delay_minutes"] / slot_minutes)
        arrived = [values[t - lag] if t >= lag else 0 for t in range(horizon)]
        transit = [0] * (horizon + 1)
        transit_capacity = transit_caps[edge]
        for t in range(horizon):
            transit[t + 1] = transit[t] + values[t] - arrived[t]
            if transit[t + 1] < 0 or transit[t + 1] > transit_capacity:
                errors.append(f"{edge[0]}->{edge[1]} transit capacity violated")
        if transit[-1] != 0:
            errors.append(f"{edge[0]}->{edge[1]} unfinished in-transit material")

    # Reconstruct source and intermediate buffers independently.
    for stage in STAGES[:-1]:
        outgoing = [edge for edge in EDGES if edge[0] == stage]
        capacity = output_caps[stage]
        inventory = 0
        for t in range(horizon):
            sent = sum(depart[edge][t] for edge in outgoing)
            if sent > inventory:
                errors.append(f"{stage} dispatched material before it was processed")
                break
            inventory += process[stage][t] - sent
            if inventory < 0 or inventory > capacity:
                errors.append(f"{stage} output buffer capacity violated")
                break
        if inventory != 0:
            errors.append(f"{stage} output buffer is not empty at horizon")

    raw = quantity
    for value in process["stage1"]:
        raw -= value
        if raw < 0:
            errors.append("stage1 consumed more raw material than supplied")
            break
    if raw != 0:
        errors.append("raw material remains at horizon")

    for stage in STAGES[1:-1]:
        incoming = next(edge for edge in EDGES if edge[1] == stage)
        edge_record = next(
            item
            for item in instance["edges"]
            if (item["source"], item["target"]) == incoming
        )
        lag = math.ceil(edge_record["transfer_delay_minutes"] / slot_minutes)
        values = depart[incoming]
        arrivals = [values[t - lag] if t >= lag else 0 for t in range(horizon)]
        inventory = 0
        cap = input_caps[stage]
        for t in range(horizon):
            if inventory + arrivals[t] > cap:
                errors.append(f"{stage} input buffer capacity violated")
                break
            if process[stage][t] > inventory + arrivals[t]:
                errors.append(f"{stage} processed material before arrival")
                break
            inventory += arrivals[t] - process[stage][t]
        if inventory != 0:
            errors.append(f"{stage} input buffer is not empty at horizon")

    first_slots = result.get("first_processing_slot", {})
    if not isinstance(first_slots, dict) or set(first_slots) != set(STAGES):
        return False, ["first_processing_slot keys do not match the process stages"]
    if any(type(value) is not int or not 0 <= value < horizon for value in first_slots.values()):
        return False, ["first processing slots must be integer indices inside the horizon"]
    for stage in STAGES:
        observed = next(
            (t for t, value in enumerate(process[stage]) if value > 0), None
        )
        if observed is None or observed != first_slots.get(stage):
            errors.append(f"{stage} first processing slot is incorrect")
    iti_slots = math.ceil(
        instance["iti"].get("min_start_lag_minutes", 0) / slot_minutes
    )
    if first_slots.get("stage2", -1) < first_slots.get("stage1", horizon) + iti_slots:
        errors.append("stage2 violates ITI start-lag requirement")

    split = instance["split"]
    route_a = sum(depart[("stage2", "branch_a_stage3")])
    route_b = sum(depart[("stage2", "branch_b_stage3")])
    if route_a + route_b != quantity:
        errors.append("stage2 split does not conserve the lot")
    if total_a != route_a:
        errors.append("reported branch A total disagrees with departures")
    if total_b != route_b:
        errors.append("reported branch B total disagrees with departures")
    if not (
        split["branch_a_min_percent"] * quantity
        <= 100 * route_a
        <= split["branch_a_max_percent"] * quantity
    ):
        errors.append("branch A share violates configured bounds")
    if split["mode"] == "fixed" and 100 * route_a != split["branch_a_fixed_percent"] * quantity:
        errors.append("branch A share violates the fixed split ratio")

    if (sum(depart[("branch_a_stage3", "branch_a_stage4")]) != route_a
            or sum(depart[("branch_b_stage3", "branch_b_stage4")]) != route_b):
        errors.append("material crossed or was lost between route stages")
    if (sum(depart[("branch_a_stage4", "stage5")]) != route_a
            or sum(depart[("branch_b_stage4", "stage5")]) != route_b):
        errors.append("route output did not reach its matching stage-5 feeder")

    consumed = {"branch_a": [0] * horizon, "branch_b": [0] * horizon}
    stage5_by_branch = result.get("stage5_consumption_by_branch_kg_per_slot", {})
    consumption_targets = {
        "branch_a_stage4": consumed["branch_a"],
        "branch_b_stage4": consumed["branch_b"],
    }
    try:
        load_sparse_rows(
            stage5_by_branch,
            consumption_targets,
            set(consumption_targets),
            "stage-5 consumption",
        )
    except (KeyError, ValueError, TypeError, IndexError) as exc:
        return False, [f"invalid stage-5 consumption schedule: {exc}"]
    for t in range(horizon):
        if process["stage5"][t] != consumed["branch_a"][t] + consumed["branch_b"][t]:
            errors.append(f"stage-5 merged flow mismatch in slot {t}")
    for branch, edge, suffix in (
        ("branch_a", ("branch_a_stage4", "stage5"), "branch_a_stage4"),
        ("branch_b", ("branch_b_stage4", "stage5"), "branch_b_stage4"),
    ):
        edge_record = next(
            item
            for item in instance["edges"]
            if (item["source"], item["target"]) == edge
        )
        delay = math.ceil(edge_record["transfer_delay_minutes"] / slot_minutes)
        arrivals = [
            depart[edge][t - delay] if t >= delay else 0
            for t in range(horizon)
        ]
        inventory = 0
        cap = merge_caps[branch]
        for t in range(horizon):
            if inventory + arrivals[t] > cap:
                errors.append(f"stage5 {branch} buffer capacity violated")
                break
            if consumed[branch][t] > inventory + arrivals[t]:
                errors.append(f"stage5 consumed unavailable {branch} material")
                break
            inventory += arrivals[t] - consumed[branch][t]
        if inventory != 0:
            errors.append(f"stage5 {branch} inventory is not empty at horizon")

    first_stage5 = first_slots.get("stage5", horizon)
    startup_by_branch = {}
    for branch, edge in (
        ("branch_a", ("branch_a_stage4", "stage5")),
        ("branch_b", ("branch_b_stage4", "stage5")),
    ):
        edge_record = next(
            item
            for item in instance["edges"]
            if (item["source"], item["target"]) == edge
        )
        delay = math.ceil(edge_record["transfer_delay_minutes"] / slot_minutes)
        arrivals = [
            depart[edge][t - delay] if t >= delay else 0
            for t in range(horizon)
        ]
        inventory_before_first = 0
        for t in range(first_stage5):
            inventory_before_first += arrivals[t] - consumed[branch][t]
        startup_by_branch[branch] = inventory_before_first + (
            arrivals[first_stage5] if first_stage5 < horizon else 0
        )
        required = merge_minima[branch]
        if startup_by_branch[branch] < required:
            errors.append(f"stage5 started before minimum {branch} startup stock")
    if sum(startup_by_branch.values()) < max(1, startup_threshold):
        errors.append("stage5 started before total startup threshold")

    if sum(consumed["branch_a"]) + sum(consumed["branch_b"]) != quantity:
        errors.append("stage5 did not consume the full lot")
    if route_a != sum(consumed["branch_a"]) or route_b != sum(consumed["branch_b"]):
        errors.append("stage5 branch consumption violates mass conservation")
    blend = instance["merge"].get("blend_ratio")
    if blend:
        a_parts = int(blend["branch_a_parts"])
        b_parts = int(blend["branch_b_parts"])
        if a_parts * sum(consumed["branch_b"]) != b_parts * sum(
            consumed["branch_a"]
        ):
            errors.append("stage5 cumulative consumption violates blend ratio")
    completion_time = result.get("completion_time_minutes")
    if type(completion_time) is not int or type(result.get("objective")) is not int:
        return False, errors + ["completion time and objective must be integers"]
    if completion_time <= 0 or completion_time != result.get("objective", 0) * slot_minutes:
        errors.append("reported objective and completion time disagree")
    actual_finish_slot = max(
        (t + 1 for t, amount in enumerate(process["stage5"]) if amount > 0),
        default=0,
    )
    if actual_finish_slot != result.get("objective"):
        errors.append("reported completion slot disagrees with stage-5 processing")
    return not errors, errors
