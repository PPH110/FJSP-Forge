# YarnFlow · Continuous yarn flow generator

[简体中文](README_zh.md) · [Project home](../../README.md) · [Usage guide](../../docs/usage.md) · [Mathematical model](../../docs/CONTINUOUS_FLOW_MODEL.md) · [Training examples](../../reports/training_examples/YarnFlow-English.html) · [Gantt chart](../../reports/schedule_charts/YarnFlow-20kg.svg)

Seven machines process one divisible lot of yarn without loss. Machine 2 can draw material before machine 1 finishes the lot. The two branches cannot exchange material and merge only at machine 5. The objective is to minimize the lot's completion time. For multiple orders, changeovers or variable routes, use [YarnNetwork](../YarnNetwork/README.md).

```text
stage1 → stage2 ┬→ branch_a_stage3 → branch_a_stage4 ┬→ stage5
                └→ branch_b_stage3 → branch_b_stage4 ┘
```

## Generate one instance or a batch

Import the [generator](Generator.py) from the repository root. `generate_instance()` returns a dictionary and updates `generator.instance`. Each call advances the random sequence without solving, writing files or contacting an external service.

```python
from generators.YarnFlow.Generator import Generator, generate_instances
from fjsp_forge.yarn_flow.modeling import solve_flow_instance, validate_flow_solution
from fjsp_forge.yarn_flow.texts import physical_ir

params = {"tier": "basic", "quantity_kg": 20, "iti_minutes": 10,
          "shift_calendar": [[20, 25]]}
generator = Generator(params, seed=20261217)
x = generator.generate_instance()
assert physical_ir(x)["horizon_slots"] is None
result = solve_flow_instance(x, time_limit_seconds=30)
print(result["status"])
if result["status"] == "OPTIMAL":
    assert validate_flow_solution(x, result) == (True, [])
    print(result["completion_time_minutes"])

batch = list(generate_instances(5, seed=42, parameters={"profile": "iid"}))
```

This lot finishes at **minute 60**. With the same seed, removing the break gives 55 minutes; keeping it and setting `pause_policy="non_interruptible"` gives 80 minutes.

If you omit `seed`, save `generator.seed` to reproduce the batch. To rebuild a single instance, pass its own `x["seed"]` to `default_flow_instance(instance_id, seed, ...)` along with the original tier, quantity, profile and overrides.

## Parameters and material flow

The grid uses **one-minute slots and 0.1 kg quanta**. Machine rates are **maximum throughput**, not fixed speeds. For example, a 30 kg/h machine can process 0.1 to 0.5 kg in an active minute, in 0.1 kg steps. Machine and dispatch limits must be positive multiples of 6 kg/h. Output becomes dispatchable in the next slot, so even zero-delay transport cannot deliver newly produced material in the same slot. Input capacity is checked after arrivals and before consumption.

| Parameter | Meaning |
|---|---|
| `tier` | Cycles through `basic` (equal split), `transfer` (transit delays), `buffered` (smaller buffers), `transport` (dispatch limits) and `blend` (cumulative 1:1 recipe) by default. Set one to fix the tier. |
| `profile` | `iid` cycles through 20, 30 and 40 kg by default. For held-out tests, `ood` uses 60 and 80 kg, adds 42 kg/h to sampled machine rates and defaults to 20-minute transfers. |
| `quantity_kg` | Set the lot size, cycle through `quantity_kg_choices` or sample from an inclusive `quantity_kg_range`. Equal splits and 1:1 recipes require an even number of quanta. |
| `stage_rates_kg_per_hour` | Override rate limits by machine key from the diagram, with a fixed value or inclusive range, e.g. `{"stage1": 30, "branch_a_stage3": [24, 36]}`. |
| `iti_minutes` | Minimum lag between the first positive processing slots on machines 1 and 2. It does not replace transit or material availability constraints. |
| `transfer_delay_minutes`, `transport_rate_kg_per_hour`, `transit_capacity_kg` | Set delay (rounded up to minutes), maximum dispatch rate and in-transit capacity for each edge. Use `edge_overrides` to change individual edges such as `stage1->stage2`. |
| `buffer_capacity_kg` | Input and output buffer sizes. Override by machine with `input_buffer_capacity_kg` and `output_buffer_capacity_kg`, or by branch at machine 5 with `merge_input_buffer_capacity_kg`. |
| `split_mode`, `blend_ratio` | `fixed` uses `branch_a_fixed_percent`; `bounded` uses `branch_a_min_percent` and `branch_a_max_percent`. A ratio such as `[3, 2]` applies to total consumption at machine 5, not to each minute. |
| `startup_threshold_kg`, `minimum_branch_startup_kg` | Before first consumption at machine 5, both the combined threshold and each branch minimum must be met. Restarts do not repeat this check. |
| `require_pipeline_overlap` | Default `True`: machine 1 must process material in machine 2's first active slot. Machine 1's final slot counts. |
| `require_parallel_branches` | Default `True`: the two stage 3 machines must overlap for at least one active minute. The same applies separately to the two stage 4 machines. |

For small lots with required pipeline overlap, the sampler may shorten default ITI and transfer delays. It does not shorten explicit `iti_minutes` or `transfer_delay_minutes`.

## Calendars and resources

- `shift_calendar` defines shop-wide breaks and `downtimes` defines individual machine outages. Combine them as a union of half-open `[start, end)` intervals. Random breaks, outages and setups are off by default. Set probabilities or supply explicit values; `[]` and `{}` disable breaks and outages, respectively.
- `pause_policy` defaults to `calendar_only`: processing pauses during closures. When a machine reopens, it performs any required restart and resumes immediately. `non_interruptible` forbids a run across a closure; `flexible` allows voluntary pauses. The legacy switch `machines_can_pause_between_slots=True` selects `flexible`.
- `release_time_minutes` controls raw material release and `machine_available_from` sets equipment availability. `setup_times` and `restart_times` specify consecutive open minutes immediately before first processing or resumption. Set `allow_anticipatory_setup=False` to require material before setup starts.
- `dispatch_during_downtime` allows existing stock to leave a closed machine by default. Even when disabled, material already in transit arrives on time. In `shared_resources`, `operators` limits concurrent setups and restarts; `transport_rate_kg_per_hour` caps combined dispatch across all edges.

## Search horizon, solving and training

With `horizon_slots` omitted, the solver estimates an initial search horizon and extends it as needed after an infeasible attempt, up to a safe bound. This estimate is not a due date: `physical_ir(x)` reports `None` for an automatic horizon. An explicit positive `horizon_slots` is a hard limit that cannot be extended. `deadline_minutes` is also binding; `due_date_minutes` only reports tardiness. `secondary_objective` defaults to `none`; `restarts` or `inventory` minimizes restart count or cumulative work in progress (including transit) among plans with minimum completion time.

The reference solver updates inventory minute by minute. The standalone program uses cumulative processing and dispatch. Their optimal values must agree, but their schedules may differ. The [checker](../../fjsp_forge/yarn_flow/validation.py) independently recomputes balances, stocks, transit, rates, splits, merges and calendars. A starter schedule is only a hint. Failure to build one or a solver timeout does not prove infeasibility. The training pipeline uses confirmed `INFEASIBLE` cases only for diagnosis.

`flow_prompt()` describes the process; the training entry point appends task instructions. `physical_ir()` extracts solver-ready inputs without seeds, sample IDs or answers. The English and Chinese solver programs differ only in comments. `parse_instance_from_code()` validates the literal input and, by default, checks the program structure without executing the supplied code.
