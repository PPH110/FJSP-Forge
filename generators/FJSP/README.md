# FJSP Generator (OptMATH-style interface)

`Generator.py` exposes the OptMATH-style interface:

```python
generator = Generator(parameters=None, seed=20261215)
model = generator.generate_instance()   # cp_model.CpModel
objective = generator.solve()          # int | None
```

The returned model is an OR-Tools CP-SAT model. `metadata.json` follows the
OptMATH generator metadata convention (`subclass`, `math_formula`,
`natural_language_example`, `reference`, `reference_url`).

The instance schema extends the classic flexible job shop with
machine-dependent setup times, shared fixture capacities, machine availability
windows, a global shift calendar, and two objective modes:

- `makespan`: minimize the completion time of the last operation;
- `total_tardiness`: give each job a due date and minimize the sum of
  `max(0, last_operation_completion - due_date)`.

## Parameters

Parameters are passed as a dictionary; range values are `(min, max)` tuples.

| Parameter | Default | Meaning |
|---|---|---|
| `num_jobs` | `(3, 5)` | number of jobs |
| `num_machines` | `(3, 4)` | number of machines |
| `operations_per_job` | `(2, 4)` | operations per job |
| `processing_time_range` | `(1, 9)` | processing-time range |
| `setup_time_range` | `(0, 3)` | machine-dependent setup-time range (always present; at least one positive setup per instance) |
| `release_time_range` | `(0, 4)` | job release-time range |
| `due_date_slack_range` | `(0, 4)` | extra slack added to a job's minimum duration when a tardiness due date is sampled |
| `fixture_probability` | `0.35` | probability of shared fixture F1 |
| `fixture_second_copy_probability` | `0.35` | probability that F1 has capacity 2 instead of 1 |
| `downtime_probability` | `0.25` | probability of machine availability / downtime windows |
| `shift_calendar_probability` | `0.25` | probability of a global shift calendar |
| `tardiness_probability` | `0.40` | probability of the total-tardiness objective (otherwise makespan) |

`features` lists the active optional features, including `fixture`,
`multi_fixture`, `downtime`, `shift_calendar`, and `tardiness`.  The legacy
`variant` field is `basic` when no optional feature is active, otherwise the
features joined by `_`.

## Interface notes

- `generate_instance()` returns a `cp_model.CpModel` and stores details in
  `self.instance`.
- `solve()` solves that CP-SAT model and stores `self.status`, `self.objective`
  and `self.solve_time`. Its default time limit is 1800 seconds, matching the
  standalone program emitted in the target completion. The returned objective
  is the optimal makespan for makespan instances and the optimal total
  tardiness for tardiness instances.
- `to_optmath_instance()` returns an OptMATH-style payload with
  `subclass`, `mathematical_expression`, `lp_data`, `status`, `objective`,
  `objective_type`, and `solve_time`.
- Unlike the upstream OptMATH generators, this class does not return a
  `gurobipy.Model`; the Gurobi-specific parts are replaced for CP-SAT.
