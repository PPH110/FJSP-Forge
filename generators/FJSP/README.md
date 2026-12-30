# FJSP · Flexible job shop generator

[简体中文](README_zh.md) · [Project home](../../README.md) · [Usage guide](../../docs/usage.md) · [Training examples](../../reports/training_examples/FJSP-English.html) · [Gantt charts](../../reports/README.md)

Each job follows an ordered sequence of operations. Each operation runs on one eligible machine. The solver minimizes makespan or total tardiness subject to machine availability, fixture capacity, calendars and hard deadlines.

`DEFAULT_PARAMETERS` in the [generator](Generator.py) defines the defaults. Omitting `preset` uses the full configuration, not `basic`. Select `basic`, `intermediate` or `advanced` to apply a preset. Explicit overrides take precedence. Inspect `resolve_parameters()` or `generator.parameters` for the effective settings. Unknown fields raise an error.

## Generate and solve

Run this example from the repository root. `generate_instance()` returns an OR-Tools CP-SAT model and stores the JSON-ready instance in `generator.instance`. `physical_ir()` extracts just the scheduling inputs, without prompt style, solver output or seed.

```python
from generators.FJSP.Generator import Generator, without_breaks
from fjsp_forge.fjsp.modeling import solve_cp_model
from fjsp_forge.fjsp.schema import physical_ir

params = {
    "num_jobs": 4,
    "num_machines": 4,
    "operations_per_job": 3,
    "time_unit": "minute",
    "pause_policy": "calendar_only",
    "setup_probability": 0.6,
    "setup_time_range": [1, 4],
    "fixture_config": {
        "F1": {"capacity": 3, "operations": ["J1-O1", "J2-O1", "J3-O1", "J4-O1"]},
        "F2": {"capacity": 1, "operations": ["J1-O2"]},
    },
    "downtimes": {"M1": [[0, 3], [12, 15]], "M3": [[2, 6]]},
    "shift_calendar": [[8, 10], [18, 20]],
    "deadlines": {"J1": 60},
}
generator = Generator(params, seed=42)
model = generator.generate_instance()
inputs = physical_ir(generator.instance)
for label, case in [("baseline", without_breaks(inputs)), ("with breaks", inputs)]:
    status, value, seconds = solve_cp_model(case, time_limit=10)
    print(label, status, value)
```

This seed selects `total_tardiness`. The optimal total is **12 minutes without shop-wide breaks** and **24 minutes with them**. This adds up the minutes each job finishes past its due date. It is not the time the last job finishes.

Omit `seed` or pass `None` to draw a fresh seed, available as `generator.seed`. An integer seed and the same configuration reproduce the sampling sequence. The solver has a separate search seed; parallel searches may find different schedules with the same objective value.

## What happens when a machine closes?

Each machine uses the union of its own downtime and shop-wide breaks. Windows are half-open `[start, end)`, so overlapping closures count only once. `pause_policy` applies to both setup and processing:

| Policy | Behavior |
|---|---|
| `calendar_only` (new generator default) | Pause only for a closure. Keep progress and resume on the same machine as soon as it reopens. |
| `non_interruptible` | Fit setup and processing into one uninterrupted open interval. Legacy instances without a policy use this rule. |
| `flexible` | Allow voluntary pauses and let another job use the machine in the gap. All work must stay on the original machine. The schedule must include `segments`. |

For example, an operation requiring 10 working minutes starts at minute 5. With a break at `[8,13)`, the default policy gives work intervals `[5,8)` and `[13,20)`, so it finishes at minute 20. Any fixture stays reserved through the break.

## Parameters and production rules

- **Ranges and units.** Sampled counts and durations accept an integer or an inclusive pair. `time_unit` is `second`, `minute` (default) or `hour`. Changing the unit does not rescale values.
- **Size.** `num_jobs`, `num_machines` and `operations_per_job` set the number of jobs, machines and operations per job. `eligible_machines_per_operation` is capped at the machine count. `processing_time_range` excludes setup.
- **Setup.** Each operation–machine pair independently needs setup with probability `setup_probability`. Draw its duration from the positive part of `setup_time_range`; otherwise use zero. A zero upper bound disables setup. An instance may have no setups.
- **Releases and deadlines.** `release_time_range` sets the earliest start of each job, including setup. `tardiness_probability` selects total tardiness instead of makespan. A soft due date is the release plus the sum of each operation's fastest setup-plus-processing time, plus slack from `due_date_slack_range`. Hard `deadlines` apply to either objective.
- **Fixtures.** `fixture_probability` enables fixtures. `num_fixture_types` and `fixture_capacity_range` control types and simultaneous copies. `dedicated_fixture_probability` reserves a type for one operation. Shared types go to distinct jobs first, then to remaining operations with `fixture_assignment_probability`. An operation needs at most one type and holds one copy from setup through completion. Capacity limits concurrent use, not machine eligibility.
- **Machine downtime.** `downtime_probability` enables outages. `downtime_machine_ratio_range` gives the affected fraction, rounded up to a machine count. Each selected machine gets `downtime_windows_per_machine` outages of lengths from `downtime_duration_range`. An explicit `downtime_start_range` must allow the sampled starts to fit with at least one open tick between outages.
- **Shop-wide breaks.** `shift_calendar_probability` enables breaks. `break_count_range` counts breaks, not shifts. Each duration comes from `break_duration_range`. `working_period_range` specifies work before each break, measured from zero or the previous break's end. Otherwise placement uses the longest job route, parallel workload and bottleneck resources, not the sum of serial durations.
- **Manual inputs.** Non-`None` values of `fixture_config`, `downtimes` and `shift_calendar` replace the corresponding random settings. Use `{}`, `{}` and `[]`, respectively, to disable them. Refer only to jobs, operations and machines present even at the smallest sampled size.

## Paired cases and status

`without_breaks(instance)` copies the instance, removes only shop-wide breaks and updates labels. It keeps machine downtime and does not resample. Keep both cases in the same dataset split. Compare optimal values only when both statuses are `OPTIMAL`. Equal values do not mean a constraint can be dropped in general.

`OPTIMAL` means proven optimal, `FEASIBLE` means a solution was found without proof of optimality, and only `INFEASIBLE` proves there is no solution. Do not treat `UNKNOWN` or `MODEL_INVALID` as infeasibility. The independent [schedule checker](../../fjsp_forge/fjsp/modeling.py) `validate_schedule()` verifies operations, durations, machine and fixture occupancy, calendars, releases, deadlines and objective arithmetic. It does not prove optimality.
