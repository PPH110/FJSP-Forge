from __future__ import annotations

import hashlib
import json
import math
from functools import lru_cache

from fjsp_forge.yarn_flow.modeling import EDGES, STAGES, validate_flow_instance, validate_flow_solution
from .Generator import default_flow_instance


def _physical_key(instance: dict) -> str:
    """Match physical problems regardless of metadata, order or planning slack."""
    split = instance["split"]
    if split["mode"] == "fixed":
        shares = [split["branch_a_fixed_percent"]] * 2
    else:
        shares = [split["branch_a_min_percent"], split["branch_a_max_percent"]]
    fields = {
        "grid": [instance["slot_minutes"], instance["mass_quantum_kg"]],
        "lot": instance["lot"]["quantity_kg"],
        "rates_and_buffers": instance["stages"],
        "edges": sorted((e["source"], e["target"], e["transfer_delay_minutes"],
                         e["transit_capacity_kg"], e.get("transport_rate_kg_per_hour"))
                        for e in instance["edges"]),
        "lag": instance["iti"]["min_start_lag_minutes"],
        "split": shares,
        "merge": {k: v for k, v in instance["merge"].items() if k != "meaning"},
        "rules": [instance["assumptions"][k] for k in
                  ("machines_can_pause_between_slots", "require_pipeline_overlap", "require_parallel_branches")],
    }

    def normalize(value):
        # Integers and integral decimal numbers represent the same physical values.
        if isinstance(value, dict):
            return {k: normalize(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [normalize(v) for v in value]
        return int(value) if isinstance(value, float) and value.is_integer() else value

    canonical = json.dumps(normalize(fields), sort_keys=True, allow_nan=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


@lru_cache(maxsize=1)
def _gold_keys() -> frozenset[str]:
    return frozenset(case["source_instance_fingerprint"] for case in gold_cases())


def is_gold(instance: dict) -> bool:
    """Exclude analytically reserved YarnFlow inputs from generated datasets."""
    return _physical_key(instance) in _gold_keys()


def gold_analytical_witness(instance: dict) -> dict:
    """Give an independently checkable upper bound for the symmetric gold family."""
    validate_flow_instance(instance)
    if instance["slot_minutes"] != 1 or instance["mass_quantum_kg"] != 0.1:
        raise ValueError("gold requires 1-minute slots and 0.1 kg quanta")
    rates = {stage["rate_kg_per_hour"] for stage in instance["stages"].values()}
    if len(rates) != 1:
        raise ValueError("gold construction requires equal machine capacities")
    # One 0.1 kg quantum per minute is 6 kg/h. Validation enforces grid alignment.
    capacity = round(rates.pop() / 6)
    if capacity % 2:
        raise ValueError("gold construction requires even machine capacity")
    quantity = round(instance["lot"]["quantity_kg"] * 10)
    duration, remainder = divmod(quantity, capacity)
    if remainder:
        raise ValueError("gold lot must contain a whole number of full-rate minutes")
    delays = {edge["transfer_delay_minutes"] for edge in instance["edges"]}
    if len(delays) != 1:
        raise ValueError("gold construction requires identical edge delays")
    lag = math.ceil(delays.pop())
    start2 = max(1 + lag, math.ceil(instance["iti"]["min_start_lag_minutes"]))
    split_capacity = capacity // 2
    if instance["merge"]["minimum_branch_startup_kg"] != {"branch_a": 1, "branch_b": 1}:
        raise ValueError("gold construction requires a 1 kg startup stock per feeder")
    warmup = math.ceil(10 / split_capacity)
    start3 = start2 + 1 + lag
    start4 = start3 + 1 + lag
    first_feeders = start4 + 1 + lag
    start5 = first_feeders + warmup - 1
    completion = start5 + duration
    if instance["horizon_slots"] < completion:
        raise ValueError("gold completion lies beyond the planning horizon")
    if start2 >= duration:
        raise ValueError("gold construction does not overlap stage 1 and stage 2")

    def rows(start: int, quanta: int) -> list[dict]:
        return [{"slot": t, "kg": quanta / 10} for t in range(start, start + duration)]

    first = {
        "stage1": 0,
        "stage2": start2,
        "branch_a_stage3": start3,
        "branch_a_stage4": start4,
        "branch_b_stage3": start3,
        "branch_b_stage4": start4,
        "stage5": start5,
    }
    result = {
        "status": "FEASIBLE",
        "objective": completion,
        "completion_time_minutes": completion,
        "first_processing_slot": first,
        "processing_kg_per_slot": {
            stage: rows(first[stage], split_capacity if stage.startswith("branch_") else capacity)
            for stage in STAGES
        },
        "departures_kg_per_slot": {
            f"{s}->{t}": rows(first[s] + 1, capacity if s == "stage1" else split_capacity)
            for s, t in EDGES
        },
        "stage5_consumption_by_branch_kg_per_slot": {
            "branch_a_stage4": rows(start5, split_capacity),
            "branch_b_stage4": rows(start5, split_capacity),
        },
        "branch_a_total_kg": quantity / 20,
        "branch_b_total_kg": quantity / 20,
    }
    valid, errors = validate_flow_solution(instance, result)
    if not valid:
        raise ValueError(f"analytical gold construction is infeasible: {errors}")
    return result


def gold_cases() -> list[dict]:
    """Construct fresh, deterministic physical inputs without reading a dataset."""
    cases = []
    for capacity in (2, 12, 14, 16, 18):
        # The analytic full-rate construction needs n > startup lag, so
        # machine 1 is still processing at the start of machine 2.
        for periods in (5, 6, 7, 8, 9):
            index = len(cases)
            lag_minutes = (index % 3) * 10
            iti_minutes = 10 + lag_minutes + 10 * (index % 2)
            quantity = capacity * periods
            instance = default_flow_instance(
                f"gold_{index + 1:03d}", index + 1,
                tier="basic", slot_minutes=1, mass_quantum_kg=0.1, quantity_kg=quantity,
            )
            for stage in STAGES:
                instance["stages"][stage]["rate_kg_per_hour"] = capacity * 6
                if stage not in {"stage1", "stage5"}:
                    instance["stages"][stage]["input_buffer_capacity_kg"] = quantity
                if stage != "stage5":
                    instance["stages"][stage]["output_buffer_capacity_kg"] = quantity
            for edge in instance["edges"]:
                edge["transfer_delay_minutes"] = lag_minutes
                edge["transit_capacity_kg"] = quantity
                edge["transport_rate_kg_per_hour"] = None
            instance["iti"]["min_start_lag_minutes"] = iti_minutes
            instance["split"] = {
                "mode": "fixed", "branch_a_min_percent": 50,
                "branch_a_max_percent": 50, "branch_a_fixed_percent": 50,
            }
            instance["merge"]["startup_threshold_kg"] = 0
            instance["merge"]["minimum_branch_startup_kg"] = {"branch_a": 1, "branch_b": 1}
            instance["merge"]["input_buffer_capacity_kg"] = {"branch_a": quantity, "branch_b": quantity}
            # The fixed planning horizon includes slack; it is not the optimum.
            duration = periods * 10
            instance.pop("auto_horizon", None)
            instance.pop("_auto_bound", None)
            instance["horizon_slots"] = duration + max(10 + lag_minutes, iti_minutes) + 3 * (10 + lag_minutes) + 20
            start2 = max(1 + lag_minutes, iti_minutes)
            feeder_fill = math.ceil(20 / capacity)
            expected = duration + start2 + 3 * (1 + lag_minutes) + feeder_fill - 1
            if gold_analytical_witness(instance)["objective"] != expected:
                raise ValueError(f"Gold construction misses lower bound for {instance['instance_id']}")
            cases.append({
                "id": instance["instance_id"], "instance": instance,
                "source_instance_fingerprint": _physical_key(instance),
                "expected_completion_slots": expected,
                "expected_completion_minutes": expected,
                "oracle": {
                    "type": "analytic_lower_bound_and_matching_construction",
                    "lower_bound": (
                        "Let L be the identical edge delay in whole minutes, I the "
                        "ITI start lag in minutes, C the common integer throughput "
                        "in 0.1-kg quanta per minute, N=Q/(0.1*C) the whole-lot "
                        "processing duration in minutes. Stage 2 starts no earlier "
                        "than max(1+L,I). The two feeder minima require 20 quanta "
                        "in total, hence at least k=ceil(20/C) slots of stage-2 output "
                        "under any allocation. Each output needs three further "
                        "handoffs of 1+L minutes before reaching stage 5. Counting "
                        "the first arrival as slot one, stage 5 cannot start before "
                        "S=max(1+L,I)+3*(1+L)+k-1. Its own rate requires N minutes, "
                        "giving completion >= S+N."
                    ),
                    "construction": (
                        "Run stage 1 and 2 for N minutes at C quanta/min. Allocate "
                        "C/2 quanta/min to each route and run each paired stage at "
                        "that route rate. Start stage 5 at S, by which time each feeder "
                        "has at least 1 kg. Consume both routes at C/2 quanta/min. "
                        "Every stage remains continuous, both parallel overlaps hold, "
                        "and the ample original lot-sized buffers permit the schedule. "
                        "It finishes at S+N and attains the lower bound."
                    ),
                    "slot_minutes": 1,
                    "mass_quantum_kg": 0.1,
                    "branch_startup_each_kg": 1,
                    "capacity_quanta_per_slot": capacity,
                    "duration_slots": duration,
                    "feeder_fill_slots": feeder_fill,
                    "human_reviewed": False,
                },
                "split": "gold_test_only",
            })
    if len({case["source_instance_fingerprint"] for case in cases}) != 25:
        raise ValueError("the benchmark must contain 25 different physical inputs")
    return cases
