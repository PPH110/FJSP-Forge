# Continuous yarn flow model

[简体中文](CONTINUOUS_FLOW_MODEL.zh-CN.md) · [Project overview](../README.md) · [Usage guide](usage.md)

**A downstream machine can start before the upstream machine finishes the entire lot.** FJSP-Forge tracks processing, dispatch, arrivals and inventory in **one-minute slots** and **0.1 kg quanta**. An optimum holds for this grid and the stated assumptions. It is not a continuous-time prediction for a particular factory.

- [YarnFlow](../generators/YarnFlow/README.md) models one lot on a five-stage, seven-machine line. The equations, 20 kg example and analytical benchmark below describe this model.
- [YarnNetwork](../generators/YarnNetwork/README.md) models one or more orders sharing machines on a variable network. The last section explains how its rules differ.

## The seven-machine line

```text
Raw yarn → M1 → M2 ┬→ M3-1 → M4-1 ┬→ M5 → Finished yarn
                   └→ M3-2 → M4-2 ┘
```

M2 must send material down both branches. Branch A pairs M3-1 with M4-1; branch B pairs M3-2 with M4-2. Material cannot switch branches between stages 3 and 4. M5 keeps separate input inventories but applies one processing limit to the combined intake.

Raw stock starts at the lot mass. All other inventories and in-transit quantities start at zero. Processing and transport are lossless. The material within a lot is homogeneous, so the cumulative flows admit a first-in, first-out interpretation without tracking individual strands.

## A 20 kg lot: why is 55 minutes optimal?

The first default draw with batch seed `20261217` gives a `basic` instance with seed `178596106`. The 20 kg lot splits equally, all transfer delays are zero, and there are no breaks, outages or setups. The table summarizes one optimal schedule, counting time from zero.

| Machine | Rate limit (kg/h) | Limit per minute (kg) | First processing (min) | Finish (min) | Total processed (kg) |
|---|---:|---:|---:|---:|---:|
| 1 | 54 | 0.9 | 0 | 41 | 20 |
| 2 | 42 | 0.7 | 10 | 51 | 20 |
| 3-1 | 54 | 0.9 | 11 | 53 | 10 |
| 3-2 | 54 | 0.9 | 11 | 51 | 10 |
| 4-1 | 42 | 0.7 | 12 | 54 | 10 |
| 4-2 | 48 | 0.8 | 12 | 52 | 10 |
| 5 | 30 | 0.5 | 15 | 55 | 20 |

A machine finishes at the right endpoint of its last positive processing slot. For example, M1 finishes with `[40,41)`. Other optimal schedules can differ in their minute-by-minute allocations and individual machine finish times.

In this schedule M2 starts at minute 10, when M1 has processed 5.2 kg and still has 14.8 kg to go. M1 continues until minute 41. Both stage-3 machines process material at minute 11, and both stage-4 machines do so at minute 12. At minute 15 each M5 feeder holds 1 kg. In that minute M5 consumes 0.4 kg from A and 0.1 kg from B. Starting with that slot, it processes a combined 0.5 kg/min for 40 consecutive minutes. Each branch supplies 10 kg in total, not necessarily half of each minute's intake.

### Lower bound on completion

The minimum start lag (ITI) between M1 and M2 is 10 minutes, so M2 cannot start before minute 10. M5 needs 1 kg in each feeder at startup, or 2 kg in total. At 0.7 kg/min, M2 needs at least this many processing slots:

$$
k=\left\lceil\frac{2}{0.7}\right\rceil=3.
$$

M2's output must pass through three handoffs before M5 can use it: 2→3, 3→4 and 4→5. Even with zero transfer delay, each handoff must wait for the current processing slot to end. Output from M2's first slot can reach M5 no earlier than minute 13; output from its third slot cannot arrive before minute 15. Thus

$$
S_5\ge 10+3+(3-1)=15,\qquad T\ge 15+\left\lceil\frac{20}{0.5}\right\rceil=55.
$$

The schedule above attains the bound, proving optimality.

### Changing the break policy

Keep the lot and rates fixed and change only the shop-wide break and pause policy. The [calendar regression tests](../tests/test_flow_calendar.py) check these three optima.

| `shift_calendar` | `pause_policy` | Earliest finish (min) | Reason |
|---|---|---:|---|
| `[]` | `calendar_only` | 55 | No interruption. |
| `[[20,25]]` | `calendar_only` | 60 | The line pauses for five minutes. Restarts take no time. |
| `[[20,25]]` | `non_interruptible` | 80 | Even at full rate, M1 needs at least 23 minutes. Its uninterrupted run cannot fit before the break, so the line cannot start before minute 25. |

### Solve and plot the example

Run these PowerShell commands from the repository root. Use fresh output paths and keep examples and plots outside the dataset. The generator builds the instance without a preexisting dataset.

```powershell
python scripts/generate.py YarnFlow --num 1 --seed 20261217 --tasks modeling --output-dir reports/flow-demo/bank --examples reports/flow-demo/examples
$example = (Get-ChildItem reports/flow-demo/examples -File -Filter '*.json').FullName
python scripts/render_flow_gantt.py --input $example --output reports/flow-demo/flow.svg --lang en
```

The [plotter](../scripts/render_flow_gantt.py) validates the schedule first. The last two rows break down M5's intake; they do not represent extra production. If calling `default_flow_instance("demo", 178596106)` directly, use the **instance seed**, not the batch seed.

## Slot boundaries and units

Slot $t$ is the half-open interval $[t\Delta,(t+1)\Delta)$. Events at a boundary follow these rules:

1. Only stock already in the output buffer can leave at the start of a slot.
2. Material dispatched in slot $t$ arrives at the start of slot $t+L_e$, where $L_e=\lceil\mathrm{delay}_e/\Delta\rceil$. With zero delay, existing stock can leave and arrive in the same slot.
3. An input buffer receives arrivals and must pass its capacity check **before** consumption. Consumption cannot free space for excess arrivals at that boundary. There is no zero-buffer pass-through mode.
4. New output enters the output buffer at the next slot boundary. It can leave no earlier than slot $t+1$ and cannot pass through several stages in the slot that produced it.

Let $\Delta$ be the slot length in minutes, $u$ the mass quantum in kg and $v$ the maximum throughput in kg/h. The processing or transport capacity in quanta per slot is

$$
R=\frac{v\Delta}{60u}.
$$

The only supported grid is $\Delta=1$, $u=0.1$, so $R=v/6$. Machine and transport rates must be positive multiples of 6 kg/h. The model neither rounds capacity up nor truncates it. A rate of 42 kg/h gives seven quanta per minute, or 0.7 kg. Rates of 18, 24 and 30 kg/h give 0.3, 0.4 and 0.5 kg/min respectively. Machines may run below capacity, but a positive processing slot must handle at least one quantum.

Lot mass, buffer capacities, startup stock, processed quantities and dispatches must all fit the 0.1 kg grid. A 20 kg lot contains 200 quanta; 1 kg of startup stock per feeder means 10 quanta each. A 20.2 kg lot can split evenly into 10.1 kg per branch. A 20.1 kg lot can split into 10.1 kg and 10.0 kg under 30%–70% bounds, but a fixed 50/50 split requires 10.05 kg per branch, which the generator rejects.

## Start lag and overlap

Let $S_s$ be the first slot in which machine $s$ processes a positive amount. ITI constrains only the difference between the starts of M1 and M2:

$$
S_2\ge S_1+\left\lceil\frac{\mathrm{ITI}}{\Delta}\right\rceil.
$$

ITI and the transfer delay on each edge convert to slots separately. Both the start lag and material availability must hold. ITI is neither residence time inside a machine nor a common lag between every pair of adjacent machines.

The two overlap requirements in `assumptions` default to true and can be turned off independently. Overlap means positive processing in the same minute, not merely having started or being in setup.

| Field | Requirement when enabled |
|---|---|
| `require_pipeline_overlap` | $q_{1,S_2}\ge 1$: M1 must still be processing when M2 starts. M1's last positive slot counts. |
| `require_parallel_branches` | For each $k=3,4$, at least one slot $t$ must satisfy both $q_{ka,t}\ge 1$ and $q_{kb,t}\ge 1$. The two stages can use different slots. |

## Material balances and merging

All masses below are integer counts of quanta. Write $q_{s,t}$ for processing, $d_{e,t}$ for dispatch on edge $e$ and $A_{e,t}$ for arrivals. Let $I_{s,t}$, $O_{s,t}$ and $W_{e,t}$ denote input, output and in-transit stock before the boundary events at $t$. Write $D_{s,t}$ for total dispatch from a machine and $B_{s,t}$ for stock available after arrivals but before consumption.

**Processing and dispatch.** Every machine has a processing limit. Each machine except M5 also has an output buffer, and dispatch cannot draw on the current slot's production:

$$
0\le q_{s,t}\le R_s,\qquad D_{s,t}=\sum_{e\in\mathrm{out}(s)}d_{e,t}\le O_{s,t}.
$$

$$
O_{s,t+1}=O_{s,t}+q_{s,t}-D_{s,t}.
$$

**Transport.** Dispatches at negative indices are zero. Each edge's transit capacity bounds the total mass not yet delivered. An optional transport rate separately limits dispatch per slot.

$$
A_{e,t}=d_{e,t-L_e},\qquad W_{e,t+1}=W_{e,t}+d_{e,t}-A_{e,t}.
$$

**Intermediate machines.** The following recurrence applies at stages 2, 3 and 4, with input capacity $K_s^{\mathrm{in}}$. M1 instead consumes a finite raw lot.

$$
B_{s,t}=I_{s,t}+\sum_{e\in\mathrm{in}(s)} A_{e,t},\qquad q_{s,t}\le B_{s,t}\le K_s^{\mathrm{in}}.
$$

$$
I_{s,t+1}=B_{s,t}-q_{s,t}.
$$

**Split and merge.** Let $Q$ be the lot mass, $Q_j$ the total mass M2 sends to branch $j$, and $c_{j,t}$ the amount M5 consumes from that branch. Apply the input recurrence separately to each feeder, replacing $q_{s,t}$ with $c_{j,t}$. Before M5 first processes material, each feeder must meet `minimum_branch_startup_kg` and their sum must meet `startup_threshold_kg`. Restarts do not repeat these startup checks, but consumption must always respect available stock.

$$
q_{5,t}=c_{a,t}+c_{b,t},\qquad \sum_t q_{1,t}=\sum_t q_{2,t}=\sum_t q_{5,t}=Q.
$$

$$
Q_a+Q_b=Q,\qquad Q_j=\sum_t q_{3j,t}=\sum_t q_{4j,t}=\sum_t c_{j,t}\quad (j\in\{a,b\}).
$$

The fixed split or percentage bounds apply to the whole lot. If the cumulative `blend_ratio` is $p_a:p_b$, then

$$
p_b\sum_t c_{a,t}=p_a\sum_t c_{b,t}.
$$

This is not a minute-by-minute recipe. All stock, including material in transit, must be nonnegative and within capacity. At completion, no raw stock, intermediate input or output stock, or material in transit may remain.

## Calendars, preparation and shared resources

`shift_calendar` lists shop-wide breaks; `downtimes` lists machine-specific outages. Each machine closes over the union of its half-open `[start,end)` intervals. No processing, setup or restart is allowed while closed. `release_time_minutes` limits the first processing time on M1; `machine_available_from` gives each machine's earliest availability.

| `pause_policy` | Rule between the first and last positive processing slots |
|---|---|
| `calendar_only` (default) | Only a closure can interrupt a run. If work remains, restart immediately on reopening and process as soon as the restart ends. A zero-duration restart means immediate processing. |
| `non_interruptible` | Every minute must have positive processing. The entire run must fit outside all closures. |
| `flexible` | Voluntary pauses are allowed, subject to restart, resource and material constraints when processing resumes. |

The legacy switch `machines_can_pause_between_slots=true` means `flexible`. A value of `false` does not by itself forbid interruptions due to closures. The default sampler draws no breaks or outages, so `calendar_only` gives continuous runs in those instances.

- `setup_times` specifies initial preparation; `restart_times` specifies preparation after each interruption. Both require consecutive available minutes on the machine, with no processing, immediately before the first or resumed processing slot. Unspecified durations are zero.
- Anticipatory setup is allowed by default. With `allow_anticipatory_setup=false`, M1 needs released raw material at setup start, intermediate machines need at least one input quantum, and M5 needs its startup stock.
- Material in transit arrives on time, and buffer limits still apply during closures. By default, existing stock may leave a closed machine. Setting `dispatch_during_downtime=false` blocks dispatch from a closed source only; it does not stop material already in transit.
- `shared_resources.operators` limits concurrent setups and restarts, each using one operator. `shared_resources.transport_rate_kg_per_hour` caps combined dispatch across all edges in a slot, in addition to the individual edge rates and transit capacities.

## Objective, due dates and planning horizon

The primary objective minimizes the finish time of M5, $T=1+\max\{t:q_{5,t}>0\}$. The default `secondary_objective` is `none`. Among schedules with the same optimal finish, one may minimize the number of resumptions (`restarts`) or accumulated work in progress (`inventory`). For a horizon of $H$ slots, the latter sums all end-of-slot intermediate and in-transit stock, excluding raw material and finished goods, in 0.1 kg-minutes:

$$
\sum_{t=0}^{H-1}\sum_{i=0}^{t}(q_{1,i}-q_{5,i}).
$$

- `due_date_minutes` is a soft due date. It only reports `max(0, T - due_date_minutes)` minutes of tardiness and does not change the objective.
- `deadline_minutes` is a hard completion limit. An explicit `horizon_slots=H` is also binding: only slots 0 through $H-1$ are available. If both are present, both must hold.
- Without a hard horizon, the generator may store an internal initial estimate, but `horizon_slots` in the [physical input](../fjsp_forge/yarn_flow/texts.py) is `null`. If the first window is proven infeasible and there is no horizon-independent contradiction, the solver expands the window within its time budget and safe upper bound. The initial estimate is not a business deadline, and a timeout does not prove infeasibility.

For example, in the non-interruptible 20 kg case with the break above, the [reference horizon calculation](../fjsp_forge/yarn_flow/calendar.py) starts at 65 minutes. Expansion finds the 80-minute optimum. Explicitly setting `horizon_slots=65` instead makes the problem infeasible under that hard limit.

## Two formulations and independent validation

The [reference model](../fjsp_forge/yarn_flow/modeling.py) updates inventory slot by slot. The [standalone program](../fjsp_forge/yarn_flow/program.py) uses cumulative processing and dispatch. The two CP-SAT formulations may return different schedules. An [independent checker](../fjsp_forge/yarn_flow/validation.py) replays minute-by-minute flows, buffers, delays, splits, merges, startup, calendars and resource use. It recomputes completion and any secondary objective. Replay checks feasibility and objective arithmetic; it does not prove optimality.

The [dataset pipeline](../fjsp_forge/pipeline.py) publishes a normal schedule only if both formulations prove `OPTIMAL`, agree on the primary and any enabled secondary objective, and pass schedule validation. A source confirmed `INFEASIBLE` by both is used only for infeasibility diagnosis. Neither `FEASIBLE` nor `UNKNOWN` proves optimality or infeasibility.

## 25 analytical benchmark cases

The [benchmark definitions](../generators/YarnFlow/benchmark.py) pair five common capacities with five processing durations to produce 25 test-only cases. These are not factory-reviewed examples. All machines have the same even capacity $C\in\{2,12,14,16,18\}$ quanta per minute. A machine at full rate needs $N\in\{50,60,70,80,90\}$ minutes to process the lot. Thus $Q=CN$ quanta, or $0.1CN$ kg.

Every edge has delay $L$ minutes and the ITI is $I$ minutes. Each buffer and transit capacity can hold the whole lot. There are no additional transport rate limits, closures or setups. The split is fixed at 50/50, and M5 needs at least 1 kg in each feeder at startup.

M2 cannot start before $s=\max(1+L,I)$. Since $N>s$, M1 is still running then. The two feeder minima require 20 quanta in total, or at least $k=\lceil20/C\rceil$ slots of M2 output. Three more handoffs of $1+L$ minutes each give $S_5\ge s+3(1+L)+k-1$. M5 needs at least $N$ further minutes, giving the following optimum:

$$
T^*=N+\max(1+L,I)+3(1+L)+\left\lceil\frac{20}{C}\right\rceil-1.
$$

**A schedule attaining the bound:** start M1 at minute 0 and M2 at minute $s$, each at full rate for $N$ minutes. Send $C/2$ quanta per minute to each branch. Each stage-3 and stage-4 machine starts on its first arrival and runs continuously at that rate. Once each feeder holds at least 10 quanta, M5 starts and consumes $C/2$ quanta from each branch per minute for $N$ minutes.

The 25 optima range from **72 to 184 minutes**. The [benchmark exporter](../scripts/build_flow_gold_benchmark.py) checks the analytical construction and both solver formulations before writing the English and Chinese test records. The formula does not apply to the unequal rates in the 20 kg example or to arbitrary factories.

## Five YarnFlow sampling tiers

These are defaults for standard `iid` lots. The tiers cover different constraints rather than accumulating every preceding restriction. Explicit parameters can override the defaults.

| Tier | Default constraints |
|---|---|
| `basic` | Equal split, zero transfer delays, lot-sized buffers and transit capacities. |
| `transfer` | Transfer delays of 0, 10 or 20 minutes. Either a fixed equal split or a 30%–70% share for A. |
| `buffered` | Transfer delays of 0 or 10 minutes. Each buffer and transit capacity is the smaller of the lot mass and 12 kg. |
| `transport` | Limited buffers plus a dispatch rate of 18, 24 or 30 kg/h on each edge. |
| `blend` | Limited buffers, a 30%–70% share for A and a cumulative 1:1 intake ratio at M5. Lossless flow and empty final buffers force equal branch totals. The `transport` limits do not apply by default. |

Each feeder's default startup minimum is 1 kg. The total startup threshold is zero for `basic` and the smaller of the lot mass and 6 kg otherwise. The `iid` defaults use 20, 30 or 40 kg, machine rates of 24–60 kg/h and ITI values of 10, 20 or 30 minutes. The `ood` defaults use 60 or 80 kg, 66–102 kg/h and a 20-minute delay on every edge. These instances go only to `ood_test`. With custom parameters, check that held-out inputs really lie outside the training distribution.

## Multiple orders and variable topology: YarnNetwork

[YarnNetwork](../generators/YarnNetwork/README.md) shares the time and mass grid, end-of-slot production rule and pre-consumption capacity check, but uses a separate `yarn-network` input format. It does not inherit the seven-machine line's ITI, two-feeder startup thresholds, cumulative blend ratio or three pause policies.

- **Routes.** The graph is acyclic with one finished-product sink. The generator supports `serial`, `parallel`, `asymmetric`, `optional`, `cascade` and `multi_raw`. For an order using a split, `one` selects exactly one outgoing edge; `all` sends positive mass along every outgoing edge without requiring equal shares or simultaneous processing. The amounts in `raw_kg` across all sources must sum to the order mass.
- **Shared capacity, separate stock.** Each order conserves its own mass and cannot borrow stock from another. A machine processes at most one order per minute. Input buffers, output buffers, per-edge dispatch limits and transit capacities are shared across orders. The [independent checker](../fjsp_forge/network/validation.py) reconstructs processing, dispatch and changeovers by order.
- **Preparation and calendars.** The first order on each machine needs `initial_minutes`. For consecutive orders, add `yarn_minutes` if the yarn changes and `color_minutes` if the color changes. Setup cannot begin before the order's release. Both setup and processing count available machine minutes, pausing during closures and resuming on reopening. Another order cannot interrupt a run on that machine. Transport can continue during closures.
- **Objectives.** Each order may have a hard `deadline`. Minimize `makespan`, `total_tardiness` or `weighted_tardiness`. The last two require a `due` date for each order. With tardiness objectives, `objective` may differ from `completion_time_minutes`. The [network solver](../fjsp_forge/network/solver.py) checks whether a longer horizon could improve tardiness rather than assuming the optimum in the first feasible window is globally optimal.

Neither model simulates sub-minute speed synchronization, yarn tension or elasticity, exact residence length, instantaneous mixing recipes, loss, scrap or rework. A shared transport rate does not schedule individual vehicles, and a setup operator limit is not a staff roster. Energy optimization and topology extraction from photographs are also outside these models.
