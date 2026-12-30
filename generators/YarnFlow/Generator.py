"""Generate five-stage continuous yarn-flow inputs independently of the solver pipeline."""
from __future__ import annotations

from collections.abc import Iterator, Mapping
import copy
import math
import random
from secrets import randbits
from typing import Any

from fjsp_forge.yarn_flow.calendar import explicit_horizon
from fjsp_forge.yarn_flow.modeling import (
    EDGES, SCHEMA_VERSION, STAGES, _capacity_units_per_slot, _mass_units, tighten_starter_horizon,
    validate_flow_instance,
)

CURRICULUM_TIERS = ("basic", "transfer", "buffered", "transport", "blend")
_QUANTITIES_KG = {"iid": (20, 30, 40), "ood": (60, 80)}
_EDGES = tuple(f"{s}->{t}" for s, t in EDGES)
_BRANCHES = ("branch_a", "branch_b")

# Each optional physical override takes priority over the tier/profile defaults.
# None selects the stratified sampler for that field; zero overrides are kept.
DEFAULT_PARAMETERS = {
    # Choose a tier, or cycle through all five in batches.
    "tier": None,
    # OOD uses larger lots, faster machines and longer transfer delays.
    "profile": "iid",
    # Positive lot mass in kg, exactly divisible by 0.1 kg.
    "quantity_kg": None,
    # Cycle a custom list or draw on the mass grid from inclusive endpoints.
    "quantity_kg_choices": None,
    "quantity_kg_range": None,
    # One-minute slots and one-tenth-kg quanta define the supported grid.
    "time_unit": "minute",
    "slot_minutes": 1,
    "mass_quantum_kg": 0.1,
    # Only an explicit hard horizon enters the task. The internal search horizon is private.
    "horizon_slots": None,
    # Candidate rates (before OOD uplift); overrides by machine accept a scalar
    # or an inclusive [low, high] range in multiples of 6 kg/h.
    "stage_rate_choices_kg_per_hour": (24, 30, 36, 42, 48, 54, 60),
    "ood_rate_boost_kg_per_hour": 42,
    "stage_rates_kg_per_hour": None,
    # Minimum difference in minutes between first processing on machines 1 and 2.
    "iti_minutes": None,
    "iti_minutes_choices": (10, 20, 30),
    "iti_minutes_range": None,
    # Optional uniform transit delay and dispatch limit, distinct from ITI.
    "transfer_delay_minutes": None,
    "transfer_delay_minutes_choices": None,
    "ood_transfer_delay_minutes": 20,
    "transport_rate_kg_per_hour": None,
    "transport_rate_choices_kg_per_hour": (18, 24, 30),
    # Edge-specific overrides take precedence over uniform settings, e.g.
    # {"stage1->stage2": {"transfer_delay_minutes": 0, "transit_capacity_kg": 3}}.
    "edge_overrides": {},
    # Per-edge transit capacity and per-machine buffer size, in kg.
    "transit_capacity_kg": None,
    "buffer_capacity_kg": None,
    "limited_capacity_kg": 12,
    "input_buffer_capacity_kg": {},  # Intermediate stage keys only.
    "output_buffer_capacity_kg": {},  # All stages except stage5.
    "merge_input_buffer_capacity_kg": {},  # Keyed by branch_a and branch_b.
    # Split percentages refer to cumulative route A mass, not individual slots.
    "split_mode": None,  # fixed, bounded or the tier-specific default.
    "branch_a_min_percent": 30,
    "branch_a_max_percent": 70,
    "branch_a_fixed_percent": None,  # Explicit values select a fixed split.
    # Integer cumulative consumption ratio [A, B] or {branch_a_parts, branch_b_parts}.
    "blend_ratio": None,
    # Minimum stage-5 starting inventory in kg: both the combined threshold and
    # each individual feeder minimum must be met before the first consumption.
    "startup_threshold_kg": None,
    "minimum_branch_startup_kg": 1,  # Scalar or one threshold for each feeder.
    # Control continuity, the machine-1/2 overlap and parallel pairs separately.
    "pause_policy": "calendar_only",  # Also non_interruptible or flexible.
    "machines_can_pause_between_slots": False,  # Legacy alias for flexible.
    "require_pipeline_overlap": True,
    "require_parallel_branches": True,
    # A release limits first processing. Non-anticipatory setup also needs material.
    "release_time_minutes": None,
    "release_time_range": 0,
    "machine_available_from": {},
    "allow_anticipatory_setup": True,
    "setup_probability": 0.0,  # Independent per machine, before first processing.
    "setup_time_range": (1, 3),
    "setup_times": None,  # A map replaces the sampler; omitted machines require no setup.
    "restart_time_range": 0,  # Per-machine duration after each interrupted run.
    "restart_times": None,
    # Outages close only selected machines. Intervals are always [start, end).
    "downtime_probability": 0.0,
    "downtime_machine_ratio_range": (0.2, 0.8),
    "downtime_windows_per_machine": (1, 3),
    "downtime_duration_range": (1, 10),
    "downtime_start_range": None,
    "downtimes": None,
    # Breaks close every machine. A manual empty list explicitly disables them.
    "shift_calendar_probability": 0.0,
    "break_count_range": (1, 4),
    "break_duration_range": (1, 5),
    "working_period_range": None,
    "shift_calendar": None,
    # In-transit material always advances. Dispatch can be blocked at its source.
    "dispatch_during_downtime": True,
    # Shared operators for setup/restarts and total dispatch capacity across all edges.
    "shared_resources": {},  # {"operators": 2, "transport_rate_kg_per_hour": 90}
    "due_date_minutes": None,  # Soft due date, used only to report tardiness.
    "deadline_minutes": None,  # Hard limit on stage 5 completion.
    "secondary_objective": "none",  # Lexicographic tie-break: restarts or inventory.
}


def _bounds(value, name, minimum=0):
    limits = value if isinstance(value, (list, tuple)) else (value, value)
    if (len(limits) != 2 or any(type(n) is not int for n in limits)
            or not minimum <= limits[0] <= limits[1]):
        raise ValueError(f"{name} requires integer bounds {minimum} <= low <= high")
    return tuple(limits)


def _mapping(value, allowed, name):
    if not isinstance(value, Mapping) or set(value) - set(allowed):
        raise ValueError(f"{name} must map keys from {allowed}")
    return dict(value)


def _positive_mass(value, name):
    units = _mass_units(value, 0.1)
    if units < 1:
        raise ValueError(f"{name} must be positive")
    return units


def _validate_sampling(p):
    for key in ("stage_rate_choices_kg_per_hour", "transport_rate_choices_kg_per_hour",
                "iti_minutes_choices", "quantity_kg_choices", "transfer_delay_minutes_choices"):
        choices = p[key]
        if choices is None and key in ("quantity_kg_choices", "transfer_delay_minutes_choices"):
            continue
        if not isinstance(choices, (tuple, list)) or not choices:
            raise ValueError(f"{key} must contain at least one value")
        for v in choices:
            if "kg_per_hour" in key:
                _capacity_units_per_slot(v, 1, 0.1)
            elif key == "quantity_kg_choices":
                _positive_mass(v, key)
            elif type(v) not in (int, float) or not math.isfinite(v) or v < 0:
                raise ValueError(f"{key} must contain finite nonnegative times")
    if p["quantity_kg_range"] is not None:
        limits = p["quantity_kg_range"]
        if (not isinstance(limits, (list, tuple)) or len(limits) != 2
                or _positive_mass(limits[0], "quantity_kg_range") > _positive_mass(limits[1], "quantity_kg_range")):
            raise ValueError("quantity_kg_range must be an ordered pair of masses")
    if p["quantity_kg_range"] is not None and p["quantity_kg_choices"] is not None:
        raise ValueError("choose either quantity_kg_range or quantity_kg_choices")
    for key in ("release_time_range", "setup_time_range", "restart_time_range", "break_count_range",
                "iti_minutes_range", "downtime_start_range", "working_period_range",
                "downtime_windows_per_machine", "downtime_duration_range", "break_duration_range"):
        if p[key] is None and key in ("iti_minutes_range", "downtime_start_range", "working_period_range"):
            continue
        positive = key in ("working_period_range", "downtime_windows_per_machine",
                           "downtime_duration_range", "break_duration_range")
        _bounds(p[key], key, int(positive))
    for key in ("downtime_probability", "shift_calendar_probability", "setup_probability"):
        if type(p[key]) not in (int, float) or not 0 <= p[key] <= 1:
            raise ValueError(f"{key} must be a probability in [0,1]")
    for key in ("release_time_minutes", "due_date_minutes", "deadline_minutes"):
        if p[key] is not None and (type(p[key]) is not int or p[key] < 0):
            raise ValueError(f"{key} must be a nonnegative integer or None")
    for key in ("branch_a_min_percent", "branch_a_max_percent", "branch_a_fixed_percent"):
        if p[key] is None and key == "branch_a_fixed_percent":
            continue
        if type(p[key]) is not int or not 0 < p[key] < 100:
            raise ValueError(f"{key} requires a percentage between 1 and 99")
    if p["branch_a_min_percent"] > p["branch_a_max_percent"]:
        raise ValueError("branch A lower share must not exceed its upper share")
    ratio = p["downtime_machine_ratio_range"]
    ratio = ratio if isinstance(ratio, (tuple, list)) else (ratio, ratio)
    if (len(ratio) != 2 or any(type(n) not in (int, float) for n in ratio)
            or not 0 < ratio[0] <= ratio[1] <= 1):
        raise ValueError("downtime_machine_ratio_range must satisfy 0 < low <= high <= 1")
    p["downtime_machine_ratio_range"] = tuple(ratio)
    boost = p["ood_rate_boost_kg_per_hour"]
    if type(boost) is not int or boost < 0 or boost % 6:
        raise ValueError("OOD rate boost must be a nonnegative multiple of 6 kg/h")
    _positive_mass(p["limited_capacity_kg"], "limited_capacity_kg")


def _parameters(parameters: Mapping | None) -> dict:
    if parameters is not None and not isinstance(parameters, Mapping):
        raise ValueError("YarnFlow parameters must be a mapping")
    values = copy.deepcopy({**DEFAULT_PARAMETERS, **(parameters or {})})
    unknown = set(values) - set(DEFAULT_PARAMETERS)
    if unknown:
        raise ValueError(f"unknown YarnFlow parameters: {sorted(unknown)}")
    if values["profile"] not in ("iid", "ood"):
        raise ValueError("profile must be 'iid' or 'ood'")
    if values["tier"] is not None and values["tier"] not in CURRICULUM_TIERS:
        raise ValueError(f"tier must be one of {CURRICULUM_TIERS}")
    if values["horizon_slots"] is not None and (
        type(values["horizon_slots"]) is not int or values["horizon_slots"] < 1
    ):
        raise ValueError("horizon_slots must be a positive integer or None")
    if (values["time_unit"] != "minute" or type(values["slot_minutes"]) is not int
            or values["slot_minutes"] != 1 or values["mass_quantum_kg"] != 0.1):
        raise ValueError("YarnFlow requires 1-minute slots and 0.1 kg quanta")
    for name in ("machines_can_pause_between_slots", "require_pipeline_overlap", "require_parallel_branches",
                 "allow_anticipatory_setup", "dispatch_during_downtime"):
        if type(values[name]) is not bool:
            raise ValueError(f"{name} must be an explicit boolean")
    if values["pause_policy"] not in ("calendar_only", "non_interruptible", "flexible"):
        raise ValueError("unknown pause_policy")
    if values["machines_can_pause_between_slots"]:
        if "pause_policy" in (parameters or {}) and values["pause_policy"] != "flexible":
            raise ValueError("legacy pause switch conflicts with pause_policy")
        values["pause_policy"] = "flexible"
    values["machines_can_pause_between_slots"] = values["pause_policy"] == "flexible"
    if values["secondary_objective"] not in ("none", "restarts", "inventory"):
        raise ValueError("unknown secondary_objective")
    _validate_sampling(values)
    fields = {"stage_rates_kg_per_hour": STAGES, "machine_available_from": STAGES, "setup_times": STAGES,
              "restart_times": STAGES, "downtimes": STAGES, "input_buffer_capacity_kg": STAGES[1:-1],
              "output_buffer_capacity_kg": STAGES[:-1], "merge_input_buffer_capacity_kg": _BRANCHES,
              "edge_overrides": _EDGES, "shared_resources": ("operators", "transport_rate_kg_per_hour")}
    for name, allowed in fields.items():
        if values[name] is None and DEFAULT_PARAMETERS[name] is None:
            continue
        values[name] = _mapping(values[name], allowed, name)
    for spec in values["edge_overrides"].values():
        _mapping(spec, ("transfer_delay_minutes", "transit_capacity_kg", "transport_rate_kg_per_hour"),
                 "edge_overrides")
    for rate in (values["stage_rates_kg_per_hour"] or {}).values():
        limits = _bounds(rate, "stage rate", 6) if isinstance(rate, (tuple, list)) else (rate,)
        for value in limits:
            _capacity_units_per_slot(value, 1, 0.1)
    for name in ("setup_times", "restart_times", "machine_available_from"):
        if values[name] is not None:
            if any(type(v) is not int or v < 0 for v in values[name].values()):
                raise ValueError(f"{name} must map machines to nonnegative integer minutes")
            values[name] = {s: v for s, v in values[name].items() if v}
    values["shared_resources"] = {k: v for k, v in values["shared_resources"].items() if v is not None}
    minima = values["minimum_branch_startup_kg"]
    if isinstance(minima, Mapping):
        if set(minima) != set(_BRANCHES):
            raise ValueError("both branch_a and branch_b startup minima are required")
    if values["split_mode"] not in (None, "fixed", "bounded"):
        raise ValueError("split_mode must be fixed or bounded")
    if values["branch_a_fixed_percent"] is not None:
        if values["split_mode"] == "bounded":
            raise ValueError("a bounded split cannot also have a fixed percentage")
        values["split_mode"] = "fixed"
    ratio = values["blend_ratio"]
    if isinstance(ratio, (list, tuple)) and len(ratio) == 2:
        values["blend_ratio"] = ratio = dict(zip(("branch_a_parts", "branch_b_parts"), ratio))
    if ratio is not None and (not isinstance(ratio, dict) or set(ratio) != {"branch_a_parts", "branch_b_parts"}
                              or any(type(v) is not int or v < 1 for v in ratio.values())):
        raise ValueError("blend_ratio requires two positive integer parts")
    return values


def _seed(seed: int | None) -> int:
    if seed is None:
        return randbits(63)
    if type(seed) is not int:
        raise ValueError("seed must be an integer or None")
    return seed


def without_breaks(instance: dict) -> dict:
    """Rebuild only the search bound, not the user constraints or random draws."""
    validate_flow_instance(instance)
    paired = copy.deepcopy(instance)
    paired["shift_calendar"] = []
    if explicit_horizon(instance) is not None:
        return paired
    paired.pop("auto_horizon", None)
    paired.pop("_auto_bound", None)
    paired["horizon_slots"] = 1
    return tighten_starter_horizon(paired)


class Generator:
    """Stateful source sampler. Reuse the object to advance its random stream."""

    without_breaks = staticmethod(without_breaks)

    def __init__(self, parameters: Mapping | None = None, seed: int | None = None):
        self.parameters = _parameters(parameters)
        self.seed = _seed(seed)
        self.rng = random.Random(self.seed)
        self.instance: dict[str, Any] | None = None
        self._index = 0

    def generate_instance(self) -> dict[str, Any]:
        """Sample one physical instance, without solving or writing any files."""
        p = self.parameters
        profile = p["profile"]
        tiers = (p["tier"],) if p["tier"] else CURRICULUM_TIERS
        tier = tiers[self._index % len(tiers)]
        batches = p["quantity_kg_choices"] or _QUANTITIES_KG[profile]
        mass = p["quantity_kg"]
        if mass is None and p["quantity_kg_range"] is None:
            batch = self._index // len(tiers) if profile == "iid" else self._index
            mass = batches[batch % len(batches)]
        seed = self.rng.randrange(1, 2**31 - 1)
        self._index += 1
        self.instance = None
        self.instance = _build_instance(
            f"flow_{profile}_{self._index:04d}", seed, dict(p, tier=tier, quantity_kg=mass)
        )
        return self.instance


def generate_instances(
    count: int, seed: int | None = None, parameters: Mapping | None = None
) -> Iterator[dict[str, Any]]:
    """Yield a deterministic source sequence for an explicit dataset seed."""
    if type(count) is not int or count < 1:
        raise ValueError("count must be a positive integer")
    generator = Generator(parameters, seed)
    for _ in range(count):
        yield generator.generate_instance()


def default_flow_instance(
    instance_id: str,
    seed: int,
    *,
    tier: str = "basic",
    slot_minutes: int = 1,
    quantity_kg: int | float | None = None,
    mass_quantum_kg: float | None = None,
    profile: str = "iid",
    **overrides: Any,
) -> dict[str, Any]:
    """Reproduce one source using its individual seed, not a dataset seed."""
    if not isinstance(instance_id, str) or not instance_id.strip():
        raise ValueError("instance_id must be a nonempty string")
    p = _parameters(dict(overrides, tier=tier, profile=profile, slot_minutes=slot_minutes,
                         mass_quantum_kg=0.1 if mass_quantum_kg is None else mass_quantum_kg,
                         quantity_kg=quantity_kg))
    if quantity_kg is None and p["quantity_kg_range"] is None:
        p["quantity_kg"] = (p["quantity_kg_choices"] or _QUANTITIES_KG[profile])[0]
    return _build_instance(instance_id, _seed(seed), p)


def _split_and_blend(p, seed):
    mode = p["split_mode"]
    if mode is None:
        fixed = p["tier"] == "basic" or (p["tier"] != "blend" and seed % 3 == 0)
        if p["blend_ratio"] or (p["branch_a_min_percent"], p["branch_a_max_percent"]) != (30, 70):
            fixed = False
        mode = "fixed" if fixed else "bounded"
    split = {"mode": mode, "branch_a_min_percent": p["branch_a_min_percent"],
             "branch_a_max_percent": p["branch_a_max_percent"],
             "branch_a_fixed_percent": p["branch_a_fixed_percent"] or 50}
    blend = copy.deepcopy(p["blend_ratio"])
    if blend is None and p["tier"] == "blend":
        blend = {"branch_a_parts": 1, "branch_b_parts": 1}
    return split, blend


def _sample_mass(p, seed, split, blend):
    if p["quantity_kg"] is not None:
        return p["quantity_kg"]
    low, high = (_mass_units(v, 0.1) for v in p["quantity_kg_range"])
    step = 1
    if split["mode"] == "fixed":
        step = 100 // math.gcd(100, split["branch_a_fixed_percent"])
    if blend:
        a, b = blend["branch_a_parts"], blend["branch_b_parts"]
        step = math.lcm(step, (a + b) // math.gcd(a, b))
    first, last = (low + step - 1) // step, high // step
    if first > last:
        raise ValueError("quantity_kg_range contains no lot compatible with split and blend precision")
    return random.Random(f"lot:{seed}").randint(first, last) * step / 10


def _calendar_inputs(p, seed, span):
    """Independent draws keep all other facts stable in paired scenarios."""
    def sample(rng, name):
        return rng.randint(*_bounds(p[name], name))

    release = p["release_time_minutes"]
    if release is None:
        release = sample(random.Random(f"release:{seed}"), "release_time_range")
    setup = p["setup_times"]
    if setup is None:
        rng = random.Random(f"setup:{seed}")
        lo, hi = _bounds(p["setup_time_range"], "setup_time_range")
        setup = {s: rng.randint(max(1, lo), hi) for s in STAGES if hi and rng.random() < p["setup_probability"]}
    restarts = p["restart_times"]
    if restarts is None:
        rng = random.Random(f"restart:{seed}")
        restarts = {s: v for s in STAGES if (v := sample(rng, "restart_time_range"))}
    breaks = p["shift_calendar"]
    if breaks is None:
        breaks = []
        rng = random.Random(f"breaks:{seed}")
        if rng.random() < p["shift_calendar_probability"]:
            count = sample(rng, "break_count_range")
            cursor = 0 if p["working_period_range"] is not None else release
            for _ in range(count):
                work = (sample(rng, "working_period_range") if p["working_period_range"] is not None
                        else max(1, round(span * rng.uniform(0.75, 1.25) / (count + 1))))
                start = cursor + work
                cursor = start + sample(rng, "break_duration_range")
                breaks.append([start, cursor])
    outages = p["downtimes"]
    if outages is None:
        outages = {}
        rng = random.Random(f"down:{seed}")
        if rng.random() < p["downtime_probability"]:
            fraction = rng.uniform(*p["downtime_machine_ratio_range"])
            for s in rng.sample(STAGES, math.ceil(fraction * len(STAGES))):
                count = sample(rng, "downtime_windows_per_machine")
                lengths = [sample(rng, "downtime_duration_range") for _ in range(count)]
                reserved = sum(lengths[:-1]) + count - 1
                bounds = p["downtime_start_range"]
                low, high = ((release, release + max(reserved, span * 4 // 5)) if bounds is None
                             else _bounds(bounds, "downtime_start_range"))
                if high - low < reserved:
                    raise ValueError("downtime_start_range cannot fit the sampled maintenance windows")
                starts = sorted(rng.randint(low, high - reserved) for _ in lengths)
                offset = 0
                outages[s] = []
                for left, duration in zip(starts, lengths):
                    outages[s].append([left + offset, left + offset + duration])
                    offset += duration + 1
    base = {k: p[k] for k in ("machine_available_from", "pause_policy", "allow_anticipatory_setup",
                              "dispatch_during_downtime", "due_date_minutes", "deadline_minutes",
                              "secondary_objective", "shared_resources")}
    return copy.deepcopy(dict(base, release_time_minutes=release, shift_calendar=breaks,
                              downtimes=outages, setup_times=setup, restart_times=restarts))


def _build_instance(instance_id: str, seed: int, params: dict) -> dict[str, Any]:
    """Sample physical facts and retain any automatic search estimate only internally."""
    tier, profile = params["tier"], params["profile"]
    split, blend = _split_and_blend(params, seed)
    quantity_kg = _sample_mass(params, seed, split, blend)
    slot_minutes, mass_quantum_kg = params["slot_minutes"], params["mass_quantum_kg"]
    rng = random.Random(seed)
    if type(quantity_kg) not in (int, float) or not math.isfinite(quantity_kg) or quantity_kg <= 0:
        raise ValueError("lot mass must be a positive finite number")
    quanta = _mass_units(quantity_kg, mass_quantum_kg)
    rates = params["stage_rates_kg_per_hour"] or {}
    boost = params["ood_rate_boost_kg_per_hour"] if profile == "ood" else 0
    stages = {}
    for s in STAGES:
        rate = rates.get(s, rng.choice(params["stage_rate_choices_kg_per_hour"]) + boost)
        if isinstance(rate, (tuple, list)):
            rate = random.Random(f"rate:{seed}:{s}").randrange(rate[0], rate[1] + 1, 6)
        stages[s] = {"rate_kg_per_hour": rate}
    # Sample the whole delay table so tier changes do not shift the ITI stream.
    transfer_delay_by_tier = {
        "basic": [0, 0, 0, 0, 0, 0, 0],
        "transfer": [rng.choice((0, 10, 20)) for _ in EDGES],
        "buffered": [rng.choice((0, 10)) for _ in EDGES],
        "transport": [rng.choice((0, 10)) for _ in EDGES],
        "blend": [rng.choice((0, 10)) for _ in EDGES],
    }
    delays = transfer_delay_by_tier[tier]
    if profile == "ood":
        delays = [params["ood_transfer_delay_minutes"]] * len(EDGES)
    # A small custom lot may not last until a default 20-minute transfer
    # completes. Scale only implicit delays to fit the balanced witness.
    max_lag = max(1, (quanta - 1) // 2)
    if params["require_pipeline_overlap"]:
        delays = [min(delay, max_lag - 1) for delay in delays]
    if params["transfer_delay_minutes_choices"] is not None:
        delay_rng = random.Random(f"delay:{seed}")
        delays = [delay_rng.choice(params["transfer_delay_minutes_choices"]) for _ in EDGES]
    if params["transfer_delay_minutes"] is not None:
        delays = [params["transfer_delay_minutes"]] * len(EDGES)
    default_capacity = (quantity_kg if tier in {"basic", "transfer"}
                        else min(quantity_kg, params["limited_capacity_kg"]))
    transit_capacity = params["transit_capacity_kg"]
    if transit_capacity is None:
        transit_capacity = default_capacity
    edges = []
    for (source, target), delay in zip(EDGES, delays):
        transport_rate = params["transport_rate_kg_per_hour"]
        if transport_rate is None and tier == "transport":
            transport_rate = rng.choice(params["transport_rate_choices_kg_per_hour"])
        edges.append(
            {
                "source": source,
                "target": target,
                "transfer_delay_minutes": delay,
                "transport_rate_kg_per_hour": transport_rate,
                "transit_capacity_kg": transit_capacity,
                **params["edge_overrides"].get(f"{source}->{target}", {}),
            }
        )
    iti_minutes = params["iti_minutes"]
    if iti_minutes is None:
        iti_minutes = rng.choice(params["iti_minutes_choices"])
        if params["iti_minutes_range"] is not None:
            iti_minutes = rng.randint(*_bounds(params["iti_minutes_range"], "iti_minutes_range"))
        elif params["require_pipeline_overlap"] and tuple(params["iti_minutes_choices"]) == DEFAULT_PARAMETERS["iti_minutes_choices"]:
            iti_minutes = min(iti_minutes, max_lag)
    stage_buffer = params["buffer_capacity_kg"]
    if stage_buffer is None:
        stage_buffer = default_capacity
    threshold = params["startup_threshold_kg"]
    if threshold is None:
        threshold = 0 if tier == "basic" else min(quantity_kg, 6)
    minima = params["minimum_branch_startup_kg"]
    span = max(math.ceil(quanta * 6 / stages[s]["rate_kg_per_hour"]) for s in ("stage1", "stage2", "stage5"))
    calendar = _calendar_inputs(params, seed, span)
    instance = {
        **calendar,
        "schema_version": SCHEMA_VERSION,
        "instance_id": instance_id,
        "seed": seed,
        "tier": tier,
        "time_unit": params["time_unit"],
        "slot_minutes": slot_minutes,
        "mass_unit": "kg",
        "mass_quantum_kg": float(mass_quantum_kg),
        "lot": {"id": "LOT1", "quantity_kg": quantity_kg},
        "stages": {
            stage: {
                **values,
                **(
                    {"input_buffer_capacity_kg": params["input_buffer_capacity_kg"].get(stage, stage_buffer)}
                    if stage not in {"stage1", "stage5"}
                    else {}
                ),
                **(
                    {"output_buffer_capacity_kg": params["output_buffer_capacity_kg"].get(stage, stage_buffer)}
                    if stage != "stage5"
                    else {}
                ),
            }
            for stage, values in stages.items()
        },
        "edges": edges,
        "iti": {
            "from_stage": "stage1",
            "to_stage": "stage2",
            "min_start_lag_minutes": iti_minutes,
            "mode": "not_before",
        },
        "split": split,
        "merge": {
            "startup_threshold_kg": threshold,
            "input_buffer_capacity_kg": {k: params["merge_input_buffer_capacity_kg"].get(k, stage_buffer)
                                         for k in _BRANCHES},
            "minimum_branch_startup_kg": dict(minima) if isinstance(minima, Mapping) else dict.fromkeys(_BRANCHES, minima),
            "blend_ratio": blend,
        },
        "assumptions": {
            "lossless": True,
            "fifo": True,
            "material_divisible_at_mass_quantum": True,
            "machine_rates_are_maximum_throughput_kg_per_hour": True,
            "machines_can_pause_between_slots": params["machines_can_pause_between_slots"],
            "require_pipeline_overlap": params["require_pipeline_overlap"],
            "require_parallel_branches": params["require_parallel_branches"],
            "setup_times": bool(calendar["setup_times"]),
            "batch_processing": False,
        },
        "objective": "minimize_completion_time",
        "horizon_slots": params["horizon_slots"] or 1,
    }
    validate_flow_instance(instance)
    instance["shift_calendar"] = [list(w) for w in instance["shift_calendar"]]
    instance["downtimes"] = {s: [list(w) for w in windows] for s, windows in instance["downtimes"].items() if windows}
    if params["horizon_slots"] is not None:
        # Do not enlarge a user-specified planning window to force feasibility.
        return instance
    return tighten_starter_horizon(instance)
