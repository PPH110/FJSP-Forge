# YarnNetwork · Multi-order yarn network generator

[简体中文](README_zh.md) · [Project home](../../README.md) · [Usage guide](../../docs/usage.md) · [Training examples](../../reports/training_examples/YarnNetwork-English.html) · [Gantt chart](../../reports/schedule_charts/YarnNetwork-two-orders.svg)

Schedule traceable yarn orders on an acyclic network with one finished-product sink. Orders share machines, buffers and transport capacity, but cannot borrow each other's material. For a single lot with a required start lag (ITI), parallel processing and startup thresholds at machine 5, use [YarnFlow](../YarnFlow/README.md). Those rules do not apply here.

## Solve two orders

Run from the repository root. In this example each order uses both routes, `S1 → S2 → S4` and `S1 → S3 → S4`. Each machine needs two working minutes to switch both yarn and color between the orders.

```python
from generators.YarnNetwork.Generator import Generator
from fjsp_forge.network import physical_ir, solve_checked, validate_solution

params = {
    "topology": "parallel",
    "branch_lengths": [1, 1],
    "rate_choices_kg_per_hour": [12],
    "orders": [
        {"id": "A", "quantity_kg": 0.4, "yarn": "Y1", "color": "blue", "due": 5, "weight": 3},
        {"id": "B", "quantity_kg": 0.4, "yarn": "Y2", "color": "red", "due": 7, "weight": 1},
    ],
    "shift_calendar": [[2, 4]],
    "objective": "weighted_tardiness",
}
x = Generator(params, seed=42).generate_instance()
result = solve_checked(physical_ir(x), time_limit=30)
print(result["status"], result["objective"])
if result["status"] == "OPTIMAL":
    assert validate_solution(x, result) == (True, [])
    print(result["completion_by_order"])
```

The optimal weighted tardiness is **6**: A finishes at minute 6 and B at minute 10, so `3 × (6 − 5) + 1 × (10 − 7) = 6`. The makespan is 10 minutes, not 6.

## Choose a topology

If `topology` is omitted, repeated calls to the same [generator](Generator.py) cycle through the six shapes below. For a reproducible sequence, reuse the configuration and `generator.seed`. Machines are named `S1`, `S2`, … in creation order.

| `topology` | Routing and size |
|---|---|
| `serial` | A chain of `num_stages` machines, including both ends (default 3). |
| `parallel` | Each order sends a positive amount down every branch. The branches need not run simultaneously. |
| `asymmetric` | As above, but the last branch has an extra machine by default. |
| `optional` | Each order selects one entire route at the split. Unused machines need no setup for that order. |
| `cascade` | Two successive splits and merges. `second_branch_lengths` sets the second set of routes. |
| `multi_raw` | Independent raw material sources feed a common sink. `raw_kg` specifies a positive quantity per source, not a per-minute recipe. |

For branched networks, `branch_lengths` counts machines inside each route, excluding the split and merge. Provide at least two positive lengths. If supplied, `num_branches` must match their count. In a split that uses all routes, each needs at least one 0.1 kg quantum per order.

## Orders, capacity and calendars

- **Orders.** The generator samples two orders by default. Set `num_orders` or supply `orders` with a `quantity_kg` for each order. Do not also set a global `quantity_kg` with explicit orders. `raw_kg` must sum to the order quantity; if omitted, the sampler divides quanta as evenly as possible among sources.
- **Flow.** The grid uses one-minute slots and 0.1 kg quanta. `stage_rates_kg_per_hour` and `transport_rate_kg_per_hour` are maximum rates, not mandatory speeds. Use positive multiples of 6 kg/h. `buffer_capacity_kg` sets buffer sizes. Override `transfer_delay_minutes`, `transport_rate_kg_per_hour` and `transit_capacity_kg` per edge with `edge_overrides`, keyed by names such as `S1->S2`.
- **Timing.** Output is available for dispatch next minute. Arrivals enter buffers before consumption. Transport continues through shop breaks (`shift_calendar`) and machine outages (`downtimes`). Both use `[start, end)` windows. `shift_calendar=[]` disables sampled breaks. `without_breaks(x)` copies the instance without global breaks, preserving individual outages.
- **Machine use.** Each order has one exclusive run per machine it uses. Setup and processing pause only for closures and resume in the next open minute. Setup may precede arrival but cannot start before `release`. `initial_minutes` applies to the first order on each machine. Subsequent changes add `yarn_minutes` for a different yarn and `color_minutes` for a different color.
- **Objective.** `makespan` minimizes the latest completion. `total_tardiness` and `weighted_tardiness` require a `due` date per order. The latter uses each order's positive integer `weight`. A `deadline` is a hard per-order limit for any objective.

## Search and verification

An omitted `horizon_slots` leaves the search horizon to the solver. It can expand even after finding a feasible horizon if a later finish could improve tardiness. A positive `horizon_slots` is a hard limit for all orders. `physical_ir()` retains these production constraints and omits the seed, sample ID and topology label.

[solve_checked()](../../fjsp_forge/network/execution.py) compares the inventory model with a standalone cumulative-flow program and replays both optimal schedules. It returns `OPTIMAL` or `INFEASIBLE`. An unproven status, including a timeout or model-size cutoff, raises `RuntimeError` rather than labeling the case infeasible. Start with small lots and few orders.

`processing` and `departures` store `[start_slot, quanta]` by order and machine or edge. For example, `[4, [2, 0, 1]]` represents 0.2, 0 and 0.1 kg in slots 4–6. Keep internal zeros; `[0, []]` means unused.
