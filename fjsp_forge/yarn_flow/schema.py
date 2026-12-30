"""Yarn flow topology, physical input schema and grid validation."""
from __future__ import annotations

import math
from fractions import Fraction
from typing import Any

SCHEMA_VERSION = "yarn-flow"
LANGUAGES = ("en", "zh")
STAGES = (
    "stage1",
    "stage2",
    "branch_a_stage3",
    "branch_a_stage4",
    "branch_b_stage3",
    "branch_b_stage4",
    "stage5",
)
EDGES = (
    ("stage1", "stage2"),
    ("stage2", "branch_a_stage3"),
    ("stage2", "branch_b_stage3"),
    ("branch_a_stage3", "branch_a_stage4"),
    ("branch_b_stage3", "branch_b_stage4"),
    ("branch_a_stage4", "stage5"),
    ("branch_b_stage4", "stage5"),
)
STAGE_LABELS = {
    "stage1": {"en": "machine 1", "zh": "设备1"},
    "stage2": {"en": "machine 2", "zh": "设备2"},
    "branch_a_stage3": {"en": "machine 3-1", "zh": "设备3-1"},
    "branch_a_stage4": {"en": "machine 4-1", "zh": "设备4-1"},
    "branch_b_stage3": {"en": "machine 3-2", "zh": "设备3-2"},
    "branch_b_stage4": {"en": "machine 4-2", "zh": "设备4-2"},
    "stage5": {"en": "machine 5", "zh": "设备5"},
}


def _mass_units(kg: float | int, quantum_kg: float) -> int:
    if type(kg) not in (int, float):
        raise ValueError("mass must be numeric")
    if not math.isfinite(kg):
        raise ValueError("mass must be finite")
    units = Fraction(str(kg)) / Fraction(str(quantum_kg))
    if units.denominator != 1:
        raise ValueError(
            f"Mass {kg} kg is not exactly representable in "
            f"{quantum_kg} kg quanta"
        )
    return units.numerator


def _capacity_units_per_slot(
    rate_kg_per_hour: float | int, slot_minutes: int, quantum_kg: float
) -> int:
    if type(rate_kg_per_hour) not in (int, float) or not math.isfinite(rate_kg_per_hour):
        raise ValueError("rate must be finite")
    units = Fraction(str(rate_kg_per_hour)) * slot_minutes / 60 / Fraction(str(quantum_kg))
    if units < 1 or units.denominator != 1:
        raise ValueError(
            f"Rate {rate_kg_per_hour} kg/h is not exactly representable "
            f"as an integer number of {quantum_kg} kg quanta per "
            f"{slot_minutes}-minute slot"
        )
    return units.numerator


def validate_flow_instance(instance: dict[str, Any]) -> None:
    """Validate required topology, units, capacities, and exact grid scaling."""
    try:
        _validate_fields(instance)
    except (KeyError, TypeError, AttributeError, OverflowError) as exc:
        raise ValueError(f"missing or malformed yarn-flow field: {exc}") from exc


def _validate_calendar(x: dict) -> None:
    def tick(n, label, minimum=0):
        if type(n) is not int or n < minimum:
            raise ValueError(f"{label} must be an integer >= {minimum}")

    def intervals(items, label):
        if not isinstance(items, (list, tuple)):
            raise ValueError(f"{label} must be an array of intervals")
        for w in items:
            if not isinstance(w, (tuple, list)) or len(w) != 2:
                raise ValueError(f"{label} intervals need two integer endpoints")
            tick(w[0], label)
            tick(w[1], label, w[0] + 1)

    if x.get("pause_policy", "calendar_only") not in ("calendar_only", "non_interruptible", "flexible"):
        raise ValueError("invalid pause_policy")
    for field in ("auto_horizon", "allow_anticipatory_setup", "dispatch_during_downtime"):
        if field in x and type(x[field]) is not bool:
            raise ValueError(f"{field} must be boolean")
    for field in ("machine_available_from", "setup_times", "restart_times", "downtimes"):
        mapping = x.get(field, {})
        if not isinstance(mapping, dict) or set(mapping) - set(STAGES):
            raise ValueError(f"{field} must use known machine keys")
        for s, value in mapping.items():
            (intervals if field == "downtimes" else tick)(value, f"{field}.{s}")
    intervals(x.get("shift_calendar", []), "shift_calendar")
    tick(x.get("release_time_minutes", 0), "release_time_minutes")
    for field in ("due_date_minutes", "deadline_minutes"):
        if x.get(field) is not None:
            tick(x[field], field)
    shared = x.get("shared_resources", {})
    if not isinstance(shared, dict) or set(shared) - {"operators", "transport_rate_kg_per_hour"}:
        raise ValueError("invalid shared_resources")
    if shared.get("operators") is not None:
        tick(shared["operators"], "operators", 1)
    if shared.get("transport_rate_kg_per_hour") is not None:
        _capacity_units_per_slot(shared["transport_rate_kg_per_hour"], 1, 0.1)
    if x.get("secondary_objective", "none") not in ("none", "restarts", "inventory"):
        raise ValueError("invalid secondary_objective")


def _validate_fields(instance: dict[str, Any]) -> None:
    def known(record, allowed, label):
        if not isinstance(record, dict):
            raise ValueError(f"{label} must be an object")
        extra = record.keys() - allowed
        if extra:
            raise ValueError(f"unsupported {label} keys: {sorted(map(str, extra))}")

    def number(value: Any, field: str) -> float:
        # JSON booleans and strings must not turn into quantities via float().
        if type(value) not in (int, float):
            raise ValueError(f"{field} must be numeric")
        try:
            result = float(value)
        except OverflowError as exc:
            raise ValueError(f"{field} is too large") from exc
        if not math.isfinite(result):
            raise ValueError(f"{field} must be finite")
        return result

    if not isinstance(instance, dict):
        raise ValueError("instance must be an object")
    known(instance, {
        "schema_version", "instance_id", "seed", "tier", "profile", "metadata", "solution", "time_unit",
        "slot_minutes", "mass_unit", "mass_quantum_kg", "lot", "stages", "edges", "iti", "split", "merge",
        "assumptions", "objective", "horizon_slots", "auto_horizon", "_auto_bound", "shift_calendar",
        "downtimes", "pause_policy", "release_time_minutes", "machine_available_from", "setup_times",
        "restart_times", "allow_anticipatory_setup", "dispatch_during_downtime", "shared_resources",
        "due_date_minutes", "deadline_minutes", "secondary_objective",
    }, "instance")
    if instance.get("schema_version") != SCHEMA_VERSION:
        raise ValueError(f"schema_version must be {SCHEMA_VERSION!r}")
    if instance.get("time_unit") != "minute":
        raise ValueError("time_unit must be 'minute'")
    if instance.get("mass_unit") != "kg":
        raise ValueError("mass_unit must be 'kg'")
    slot_minutes = instance.get("slot_minutes")
    if type(slot_minutes) is not int:
        raise ValueError("slot_minutes must be an integer")
    quantum_kg = number(instance.get("mass_quantum_kg"), "mass_quantum_kg")
    if slot_minutes != 1 or quantum_kg != 0.1:
        raise ValueError("the yarn-flow grid requires 1-minute slots and 0.1 kg quanta")
    if instance.get("objective") != "minimize_completion_time":
        raise ValueError("only minimize_completion_time is currently supported")
    _validate_calendar(instance)
    if not isinstance(instance.get("assumptions"), dict):
        raise ValueError("assumptions must be an object")
    known(instance["assumptions"], {"machines_can_pause_between_slots", "require_pipeline_overlap",
                                    "require_parallel_branches", "lossless", "fifo", "batch_processing",
                                    "material_divisible_at_mass_quantum", "machine_rates_are_maximum_throughput_kg_per_hour",
                                    "setup_times"}, "assumptions")
    for field in ("machines_can_pause_between_slots", "require_pipeline_overlap", "require_parallel_branches"):
        if type(instance["assumptions"].get(field)) is not bool:
            raise ValueError(f"{field} must be an explicit boolean")
    if instance["assumptions"].get("lossless") is not True:
        raise ValueError("only explicitly lossless processing is supported")
    for key, expected in (("fifo", True), ("material_divisible_at_mass_quantum", True),
                          ("machine_rates_are_maximum_throughput_kg_per_hour", True),
                          ("setup_times", any(instance.get("setup_times", {}).values())), ("batch_processing", False)):
        if instance["assumptions"].get(key, expected) is not expected:
            raise ValueError(f"unsupported assumption: {key} must be {expected}")
    lot = instance["lot"]
    known(lot, {"id", "quantity_kg"}, "lot")
    quantity = _mass_units(number(lot["quantity_kg"], "quantity_kg"), quantum_kg)
    if quantity <= 0:
        raise ValueError("lot quantity must be positive")

    stages = instance["stages"]
    if not isinstance(stages, dict) or set(stages) != set(STAGES):
        raise ValueError(f"stages must contain exactly {STAGES}")
    for stage_id, stage in stages.items():
        known(stage, {"rate_kg_per_hour", "input_buffer_capacity_kg", "output_buffer_capacity_kg", "seed"}, stage_id)
        rate = number(stage["rate_kg_per_hour"], f"{stage_id} rate")
        if rate <= 0:
            raise ValueError(f"{stage_id} rate must be positive")
        capacity = _capacity_units_per_slot(rate, slot_minutes, quantum_kg)
        if capacity <= 0:
            raise ValueError(f"{stage_id} must have positive slot capacity")
        if stage_id not in {"stage1", "stage5"}:
            input_capacity = number(stage["input_buffer_capacity_kg"], f"{stage_id} input buffer")
            if input_capacity <= 0:
                raise ValueError(f"{stage_id} input buffer must be positive")
            _mass_units(input_capacity, quantum_kg)
        if stage_id != "stage5":
            output_capacity = number(stage["output_buffer_capacity_kg"], f"{stage_id} output buffer")
            if output_capacity <= 0:
                raise ValueError(f"{stage_id} output buffer must be positive")
            _mass_units(output_capacity, quantum_kg)

    edges = instance["edges"]
    edge_keys = {(edge["source"], edge["target"]) for edge in edges}
    if edge_keys != set(EDGES) or len(edges) != len(EDGES):
        raise ValueError("edges do not match the required five-stage topology")
    for edge in edges:
        known(edge, {"source", "target", "transfer_delay_minutes", "transit_capacity_kg",
                     "transport_rate_kg_per_hour"}, "edge")
        if number(edge["transfer_delay_minutes"], "transfer delay") < 0:
            raise ValueError("transfer delays cannot be negative")
        if number(edge["transit_capacity_kg"], "transit capacity") <= 0:
            raise ValueError("transit capacities must be positive")
        _mass_units(edge["transit_capacity_kg"], quantum_kg)
        transport_rate = edge.get("transport_rate_kg_per_hour")
        if transport_rate is not None:
            if number(transport_rate, "transport rate") <= 0:
                raise ValueError("transport rates must be positive")
            _capacity_units_per_slot(transport_rate, slot_minutes, quantum_kg)

    iti = instance["iti"]
    known(iti, {"from_stage", "to_stage", "mode", "min_start_lag_minutes", "meaning"}, "iti")
    if (iti.get("from_stage"), iti.get("to_stage")) != ("stage1", "stage2"):
        raise ValueError("ITI must describe the stage1-to-stage2 start lag")
    if iti.get("mode") != "not_before":
        raise ValueError("only the conservative ITI mode 'not_before' is supported")
    if number(iti.get("min_start_lag_minutes", 0), "ITI") < 0:
        raise ValueError("ITI cannot be negative")

    split = instance["split"]
    known(split, {"mode", "branch_a_min_percent", "branch_a_max_percent", "branch_a_fixed_percent"}, "split")
    minimum = split["branch_a_min_percent"]
    maximum = split["branch_a_max_percent"]
    if type(minimum) is not int or type(maximum) is not int:
        raise ValueError("branch share percentages must be integers")
    if not (0 <= minimum <= maximum <= 100):
        raise ValueError("branch A share bounds must satisfy 0 <= min <= max <= 100")
    if minimum == 0 or maximum == 100:
        raise ValueError("both branches must receive a positive guaranteed share")
    minimum_share_units = math.ceil(minimum * quantity / 100)
    maximum_share_units = math.floor(maximum * quantity / 100)
    if minimum_share_units > maximum_share_units:
        raise ValueError("lot mass grid cannot represent any branch share in these bounds")
    if split.get("mode") == "fixed":
        fixed = split["branch_a_fixed_percent"]
        if type(fixed) is not int:
            raise ValueError("fixed branch share must be an integer percent")
        if not minimum <= fixed <= maximum:
            raise ValueError("fixed branch share must be within its share bounds")
        if (fixed * quantity) % 100:
            raise ValueError("fixed branch split is not exactly representable in mass quanta")
    elif split.get("mode") != "bounded":
        raise ValueError("split.mode must be 'fixed' or 'bounded'")

    merge = instance["merge"]
    known(merge, {"startup_threshold_kg", "input_buffer_capacity_kg", "minimum_branch_startup_kg",
                  "blend_ratio", "meaning"}, "merge")
    for key in ("input_buffer_capacity_kg", "minimum_branch_startup_kg"):
        known(merge.get(key, {}), {"branch_a", "branch_b"}, key)
    threshold = number(merge.get("startup_threshold_kg", 0), "startup threshold")
    if threshold < 0:
        raise ValueError("startup threshold cannot be negative")
    _mass_units(threshold, quantum_kg)
    for branch in ("branch_a", "branch_b"):
        capacity = number(merge["input_buffer_capacity_kg"][branch], f"stage5 {branch} input buffer")
        if capacity <= 0:
            raise ValueError(f"stage5 {branch} input buffer must be positive")
        _mass_units(capacity, quantum_kg)
    for branch in ("branch_a", "branch_b"):
        minimum = number(merge.get("minimum_branch_startup_kg", {}).get(branch, 0),
                         f"{branch} startup mass")
        if minimum < 0:
            raise ValueError("minimum branch startup mass cannot be negative")
        _mass_units(minimum, quantum_kg)
    if merge.get("blend_ratio") is not None:
        ratio = merge["blend_ratio"]
        known(ratio, {"branch_a_parts", "branch_b_parts"}, "blend_ratio")
        if any(type(ratio[key]) is not int or ratio[key] <= 0 for key in ("branch_a_parts", "branch_b_parts")):
            raise ValueError("blend ratio parts must be positive integers")

    horizon = instance.get("horizon_slots")
    if horizon is None and "pause_policy" in instance and "horizon_slots" in instance:
        return
    if type(horizon) is not int or horizon <= 0:
        raise ValueError("horizon_slots must be a positive integer")


def _edge_map(instance: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    return {
        (edge["source"], edge["target"]): edge for edge in instance["edges"]
    }
