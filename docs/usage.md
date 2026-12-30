# FJSP-Forge usage guide

[简体中文](第三轮使用说明.md) · [Project overview](../README.md) · [Continuous flow model](CONTINUOUS_FLOW_MODEL.md)

This guide uses text-only supervised fine-tuning (SFT) for Qwen3.5-9B to show how to generate, verify, mix and evaluate scheduling conversations. For both modeling and scheduling, **the model submits a program, CP-SAT solves it, and the model answers from the verified result of that run.** The model never has to guess a schedule.

## 1. Choose a generator

| Generator and guide | Use it for | Parameter definitions |
|---|---|---|
| [FJSP](../generators/FJSP/README.md) | Jobs with ordered operations, eligible machines, fixtures, calendars and due dates | [Shop generator](../generators/FJSP/Generator.py) |
| [YarnFlow](../generators/YarnFlow/README.md) | One lot, five stages, seven machines, two branches, ITI, splitting, merging and shared resources | [Seven-machine generator](../generators/YarnFlow/Generator.py) |
| [YarnNetwork](../generators/YarnNetwork/README.md) | Serial lines, variable branches, route selection, multiple raw materials, orders and yarn or color changes | [Multi-order generator](../generators/YarnNetwork/Generator.py) |

Use `YarnFlow` for the seven-machine line. `YarnNetwork` is a separate model: it does not inherit the ITI constraint, mandatory parallelism or machine 5's two-branch startup requirements. Both yarn models use **one-minute slots and 0.1 kg mass quanta**. Throughput limits are in kg/h and must be positive multiples of 6.

### First run

Run the following commands in order from the repository root with the [project dependencies](../requirements.txt) installed. On Windows, you can replace `python` with `.\.venv\Scripts\python.exe`. Each generator writes its own family to the same new task bank. The remaining commands recompute the optima, preview a conversation and export a training set.

```powershell
python scripts/generate.py FJSP --preset basic --num 4 --seed 313 --output-dir .tmp/trial-bank --examples reports/trial-shop
python scripts/generate.py YarnFlow --num 1 --seed 20261217 --output-dir .tmp/trial-bank --examples reports/trial-yarn
python scripts/generate.py YarnNetwork --topology asymmetric --num-orders 2 --num 3 --seed 41 --output-dir .tmp/trial-bank --examples reports/trial-network
python scripts/validate_dataset.py --data-dir .tmp/trial-bank --execute
python scripts/preview.py --input .tmp/trial-bank/YarnFlow/modeling --lang en --limit 1 --output reports/trial-preview.html
python scripts/mix_training.py --data-dir .tmp/trial-bank --output reports/trial-sft.jsonl
```

Open `reports/trial-preview.html` to inspect an English modeling conversation. To preview Chinese instead, change `--lang en` to `--lang zh` and choose a new output file. The mixed training set is `reports/trial-sft.jsonl`; each line contains only `messages`.

- **Output paths:** Use fresh paths for another trial. `--examples` writes each instance with a proven optimum, its solution and a record index to a new directory outside the bank. `--dry-run` does not publish the bank and cannot be combined with `--examples`, `--report` or `--resume`.
- **Record counts:** `--num` counts source draws, not conversations. The default is eight tasks, with both full and local variants for three repair tasks. That gives `(8 + 3) × 2 = 22` records across both languages per physical problem with a proven optimum. Break pairing and deduplication can change the number of problems. A proven infeasible source yields only one diagnosis in each language. Timeouts, unproven optima and model errors are not evidence of infeasibility.
- **Solver replay:** `validate_dataset.py --execute` extracts the physical inputs from `modeling` records or `schedule` records that include a solver program. It recomputes each problem's optimum once. A `physical_ir` record alone lacks the program needed for replay. Repair and diagnosis tasks have separate checks during generation.

**Legacy banks:** You can still read and replay older FJSP banks with complete modeling records. Current record IDs include difficulty, so you cannot append them to a legacy bank. Old schedule-only records lack programs and cannot be converted directly to tool conversations. For training, regenerate into a new `--output-dir` and use that same bank root as `--data-dir` when mixing and validating.

## 2. Calendars and yarn parameters

The interval `[8,13)` means that work stops at minute 8 and resumes at minute 13, a five-minute interruption. Each machine uses the union of line-wide breaks and its own outages, counting overlaps only once. New `FJSP` and `YarnFlow` instances default to `pause_policy=calendar_only`: keep completed work and resume at the next available slot, allowing for a restart first if specified in `YarnFlow`. Use `non_interruptible` for runs that cannot span a closure. Only `flexible` allows voluntary pauses. Legacy FJSP inputs without a policy are non-interruptible.

For example, a shop operation starts at minute 5 and needs 10 working minutes. With a break at `[8,13)`, it works during `[5,8)` and `[13,20)` and finishes at minute 20. Setup also counts only working time. The fixture stays reserved until completion. Gantt charts show the working segments, excluding breaks from productive time.

### Reproduce the 20 kg calendar comparison

Save this UTF-8 JSON as `reports/yarn-calendar.json`. Create the `reports` directory first if you skipped the first run. `--config` overrides only the specified parameters; there is no need to copy all defaults.

```json
{
  "tier": "basic",
  "quantity_kg": 20,
  "iti_minutes": 10,
  "shift_calendar": [[20, 25]],
  "pause_policy": "calendar_only"
}
```

```powershell
python scripts/generate.py YarnFlow --seed 20261217 --num 1 --config reports/yarn-calendar.json --output-dir .tmp/calendar-bank --examples reports/calendar-cases
```

By default, the generator also solves a control case with only the line-wide break removed. Compare `instance.shift_calendar` and `solution.completion_time_minutes` in the JSON files in `reports/calendar-cases`: **55 minutes without a break and 60 minutes with pause and resume**. If both cases have identical effective closures, only the original is kept. Use `--no-paired-breaks` to disable pairing.

Save a copy as `reports/yarn-continuous.json`, changing only `pause_policy` to `non_interruptible`. Then run:

```powershell
python scripts/generate.py YarnFlow --seed 20261217 --num 1 --config reports/yarn-continuous.json --no-paired-breaks --output-dir .tmp/continuous-bank --examples reports/continuous-cases
```

The **minimum completion time is now 80 minutes**. These numbers apply to this seed and configuration. A break does not necessarily extend the makespan by its own duration.

### Generate more varied seven-machine problems

By default, `YarnFlow` does not randomly add outages, breaks or setups. To include them, set the probabilities or supply explicit intervals. Save this small-scale trial configuration as `reports/yarn-extended.json`:

```json
{
  "quantity_kg_choices": [4, 6, 8],
  "iti_minutes_range": [1, 4],
  "transfer_delay_minutes_choices": [0, 1, 2],
  "minimum_branch_startup_kg": {"branch_a": 0.2, "branch_b": 0.2},
  "startup_threshold_kg": 0.6,
  "release_time_range": [0, 3],
  "setup_probability": 0.4,
  "setup_time_range": [1, 2],
  "shift_calendar_probability": 0.6,
  "break_count_range": [1, 2],
  "break_duration_range": [1, 3],
  "downtime_probability": 0.4,
  "downtime_windows_per_machine": 1,
  "downtime_duration_range": [1, 3],
  "shared_resources": {"operators": 2, "transport_rate_kg_per_hour": 96}
}
```

```powershell
python scripts/generate.py YarnFlow --seed 3 --num 1 --config reports/yarn-extended.json --output-dir .tmp/extended-bank --examples reports/extended-cases
```

| Parameters | Meaning |
|---|---|
| `release_time_minutes`, `machine_available_from` | Earliest raw material release and earliest availability of each machine. Both are distinct from ITI. |
| `setup_times`, `restart_times` | Initial setup and restart minutes by machine. Each must occupy consecutive available minutes immediately before processing starts or resumes. |
| `allow_anticipatory_setup` | Whether setup may precede material availability. If disabled, raw material or incoming stock must be available at setup start. Machine 5 must also meet its startup stock thresholds. |
| `shift_calendar`, `downtimes` | Line-wide breaks and machine-specific outages, e.g. `{"stage2":[[8,12]]}` for `downtimes`. Manual values replace sampling; `[]` and `{}` respectively disable the corresponding events. |
| `dispatch_during_downtime` | By default, independent transport may dispatch existing stock during closures. If disabled, a closed source cannot dispatch. In-transit material still arrives on time, and storage limits still apply. |
| `shared_resources` | Each machine needs one operator during setup or restart. The shared transport limit caps total dispatch across all edges each minute. |
| `stage_rates_kg_per_hour`, `edge_overrides` | Set a rate or range by machine. Override delay, dispatch rate and transit capacity by connection, e.g. `stage1->stage2`. |
| `branch_a_fixed_percent`, `branch_a_min_percent`, `branch_a_max_percent`, `blend_ratio` | Set the split or a cumulative lot ratio such as `[3,2]`. Quantities must fit the mass grid. A cumulative ratio does not enforce a recipe each minute. |
| `due_date_minutes`, `deadline_minutes`, `horizon_slots` | A soft due date only reports tardiness. Hard deadlines and explicit horizons are binding. The automatic search horizon does not appear as a user deadline in prompts or training inputs. |
| `secondary_objective` | Defaults to `none`. With `restarts` or `inventory`, first minimize completion time, then restart count or cumulative work-in-process inventory, including in-transit stock, in units of 0.1 kg·min. |

Machine keys are `stage1`, `stage2`, `branch_a_stage3`, `branch_a_stage4`, `branch_b_stage3`, `branch_b_stage4` and `stage5`. Machine 2 can start before machine 1 finishes. ITI sets the minimum lag between their first positive processing slots; it does not replace material availability constraints. Arrivals enter the buffer before consumption. Output from one slot can be dispatched no earlier than the next. Machine 5 checks startup inventory only at its first start, not on restart.

## 3. Multiple orders, changeovers and variable topology

`YarnNetwork` supports six topologies: `serial` for a line, `parallel` for multiple branches, `asymmetric` for unequal branch lengths, `optional` for one route per order, `cascade` for two successive split–merge stages and `multi_raw` for cumulative merging of multiple inputs. The generator cycles through them if no topology is specified. Save this example as `reports/network-orders.json`:

```json
{
  "topology": "asymmetric",
  "branch_lengths": [1, 2, 1],
  "orders": [
    {"id":"A", "quantity_kg":0.6, "yarn":"Y1", "color":"blue", "release":0, "due":7, "weight":5},
    {"id":"B", "quantity_kg":0.8, "yarn":"Y2", "color":"red", "release":1, "due":9, "weight":2}
  ],
  "shift_calendar": [[3,5]],
  "initial_minutes": 1,
  "yarn_minutes": 1,
  "color_minutes": 1,
  "objective": "weighted_tardiness"
}
```

```powershell
python scripts/generate.py YarnNetwork --seed 41 --num 1 --config reports/network-orders.json --no-paired-breaks --output-dir .tmp/orders-bank --examples reports/orders-cases
```

In one optimal solution, A finishes at minute 7 and B at minute 12. Weighted total tardiness is `5 × 0 + 2 × (12 − 9) = 6`. Each order can have a soft due date `due` and a hard `deadline`. The objective can be `makespan`, `total_tardiness` or `weighted_tardiness`.

Machines are named `S1`, `S2`, and so on. For multiple raw materials, specify the feed from each source machine in `raw_kg`; the sum must equal the order quantity. Orders share machine, transport, buffer and in-transit capacities but keep separate material accounts. Between consecutive orders, yarn and color change times add up. Setup cannot precede release but may precede material arrival. Only calendar closures interrupt setup and processing. Independent transport continues.

**Scope:** The network is acyclic with one finished-product sink. Each order has at most one run on each machine; a calendar pause does not split that run. Branches need not run simultaneously. The model does not enforce second-level synchronization, tension control or a recipe per slot. Start with small lots to check the process and feasibility, then measure solve times before scaling up. Exceeding the network search budget gives an unproven status, not an optimality or infeasibility certificate.

## 4. Connect a model to the solver

Both `modeling` and `schedule` use four messages. For `modeling`, the first assistant turn contains the mathematical model, standalone Python code and a `solve_cpsat` call. After the tool runs, the second turn gives only the schedule and a short explanation. For `schedule`, omit the mathematical model and return only schedule JSON in the final turn. The other six base tasks use two messages each. All roles and content are text; the model does not receive Gantt charts.

```text
user       Production requirements and output format
assistant  Mathematical model (modeling only), program and tool call
tool       Verified result from the CP-SAT run
assistant  Answer based on that result
```

Use the [dialogue API](../fjsp_forge/common/dialogue.py) with your inference framework. The function below takes the problem statement `prompt`, approved physical inputs `approved_instance` and a model callback `generate`. The callback receives the full message list and returns the next assistant text. `assemble` combines the two modeling answers for display. If the solver proves infeasibility, the adapter returns a diagnosis without asking the model for a schedule.

```python
from fjsp_forge.common.dialogue import complete_with_solver, assemble

def solve_yarn(prompt, approved_instance, generate):
    turns = complete_with_solver(
        prompt, "YarnFlow", "en", generate, expected=approved_instance,
        task="modeling", time_limit=120,
    )
    return assemble(turns)
```

You can also submit the first assistant turn or a standalone program from the command line. `--expected` accepts approved physical JSON or the matching exported example. To try this without a model, run the following Python snippet from the repository root after the first run:

```python
import json
from pathlib import Path

source = Path(".tmp/trial-bank/YarnFlow/modeling/en/train.jsonl")
with source.open(encoding="utf-8") as stream:
    row = json.loads(next(stream))
key = row["id"].split(".")[2]
example = json.loads(Path(f"reports/trial-yarn/{key}.json").read_text(encoding="utf-8"))
with open("first-turn.txt", "x", encoding="utf-8") as f:
    f.write(row["messages"][1]["content"])
with open("approved-instance.json", "x", encoding="utf-8") as f:
    json.dump(example["instance"], f, ensure_ascii=False)
```

```powershell
python scripts/solve_submission.py YarnFlow --input first-turn.txt --expected approved-instance.json
```

The runner checks inputs and program structure, then rebuilds and executes code from a trusted project template. It never runs arbitrary Python submitted by the model. It may reject mathematically equivalent programs that differ from the template. The CLI returns just one `tool` message. Append it to the conversation before requesting the final answer. Multiple optimal schedules may exist, but the model must preserve **the schedule returned by this run**. `--time-limit` is the reference solver's budget in seconds, not a wall-clock cap on the entire pipeline.

`YarnFlow` encodes processing, dispatch and branch consumption as `[first slot, integer quantum vector]`. For example, `[10,[5,0,3]]` means 0.5, 0 and 0.3 kg in successive minutes starting at minute 10. Keep internal zeros; removing them shifts work earlier. Use `expand_solution` from the [schedule codec](../fjsp_forge/common/codec.py) to restore a seven-machine schedule. `YarnNetwork` uses compact vectors natively. Full and local schedule repairs use the same candidate format.

## 5. Rescheduling and generalization

### Compare outages and single-machine upgrades

The four analysis tasks below use exported `--examples` from `FJSP` or `YarnFlow` only. Each analysis conversation has four messages and calls `analyze_cpsat`. Select the split explicitly. Never train on held-out data.

```powershell
python scripts/generate_analysis.py --examples reports/trial-yarn --split train --cut 20 --duration 5 --limit 1 --output reports/trial-analysis.jsonl
```

| Task | What it measures |
|---|---|
| `counterfactual` | Assume the new closure was known before production. Replan from scratch and compare with the original schedule. |
| `rescheduling` | Freeze work executed before the cut and replan from that point. For yarn, also check stocks, in-transit material and arrivals due at the boundary. |
| `bottleneck_analysis` | Change one machine at a time, solve each trial and report its marginal benefit. |
| `improvement` | Allow no investment. If an upgrade helps, choose one with the largest benefit and provide a verified schedule. |

The example adds a line-wide break at `[20,25)`. Add `--machine stage2` to close only machine 2. For rescheduling, `--cut` must be greater than zero and earlier than the original completion time. The four possible effects are: the original schedule remains feasible with the same primary optimum, replanning is needed but the primary optimum is unchanged, the primary optimum changes, or infeasibility is proven.

The shop upgrade reduces the processing time of every eligible operation on the selected machine by one time unit, down to a minimum of one, without changing setup time. The seven-machine trial raises that machine's rate limit by 6 kg/h. These results compare the specified changes; they do not establish a unique plant bottleneck.

### Build and check a generalization suite

```powershell
python scripts/build_generalization_suite.py --bank .tmp/trial-bank --output-dir reports/trial-suite
python scripts/evaluate_flow_predictions.py --suite reports/trial-suite --exclude-bank .tmp/trial-bank --split ood_test --family YarnFlow --task modeling --language en --self-check
```

The full suite covers nine axes: numeric values, scale, constraint combinations, calendars, wording, identifiers, fault types, deadline boundaries and topology. Check for overlapping source groups against the same bank at build and evaluation time. If there is an overlap, rebuild with a different `--seed`. Give the model only the prompts from `prompts.jsonl`; keep `references.jsonl` for the scorer.

The second command checks only English `YarnFlow` modeling cases. **`--self-check` tests the scorer, not a model.** For real predictions, replace it with `--predictions predictions.jsonl`. Each line needs a unique `id` and either a `messages` array or a `completion` string, not both. Evaluate one family, split, task and language at a time. Prediction IDs must belong to that subset.

Instead of `--suite`, use `--bank` for bank tasks, `--analysis` for analysis tasks or `--examples` for exported modeling, physical input and scheduling cases. The scorer's `--execute` option works only for `modeling` and replays trusted template programs only. Formulas and explanations are compared conservatively with references; this is not a proof of mathematical equivalence.

## 6. Checks before fine-tuning Qwen3.5-9B

Default task weights are 35% full modeling, 20% physical input extraction, 12% schedule only, 8% input repair, 8% code repair, 7% schedule repair, 5% diagnosis and 5% clarification. The other default preferences are 40:60 shop to yarn, 70:30 Chinese to English and 40:40:20 basic to intermediate to advanced. If both yarn families are present, they divide the yarn share equally. Availability and the combinations present in the bank limit these preferences. **Check the actual counts in the export report.**

Use `--count` for a conversation count or `--token-budget` for a cap on supervised assistant tokens. The two options are mutually exclusive and both sample without replacement. Missing training examples for a positive default task weight or a positive explicit weight cause an error. In small count-based samples, rounding can give a category zero rows.

```powershell
python scripts/measure_tokens.py --input reports/trial-sft.jsonl --tokenizer-local "PATH_TO_QWEN" --max-length 16384
python scripts/mix_training.py --data-dir .tmp/trial-bank --tokenizer-local "PATH_TO_QWEN" --max-length 16384 --token-budget 200000 --output reports/trial-budget.jsonl
```

Replace `PATH_TO_QWEN` with a local tokenizer directory. This requires the optional `transformers` package and a compatible chat template that preserves tool messages. The first command measures lengths and right-truncation risk without modifying the data. The second resamples the bank and excludes entire conversations longer than 16,384 tokens rather than truncating answers. Whole conversations may leave some budget unused. If a task's quota cannot fit even its shortest eligible example, mixing fails.

Use [encode_for_sft](../fjsp_forge/common/lengths.py) or an equivalent implementation. Keep labels for both assistant answers and their end markers. Set labels for the user, tool and role prefixes to `-100`. Do not train only on the final answer or teach the model to generate the tool response itself.

Pass JSON weights with `--weights`, `--family-weights`, `--language-weights` and `--difficulty-weights`. To include analysis, supply both `--analysis` and a positive weight for at least one analysis task. The Python API avoids shell-specific JSON quoting:

```python
from pathlib import Path
from scripts.mix_training import mix

report = {}
rows = mix(Path('.tmp/trial-bank'), analysis=Path('reports/trial-analysis.jsonl'),
           weights={'modeling': 1, 'counterfactual': 1, 'rescheduling': 1}, report=report)
print(report['rows'])
```

**Train only on `messages` from the mixed export**, not on a recursive scan of the bank. With `--write-mode append`, the generator uses existing group counts to fill held-out and no-error control quotas without moving published rows. Languages, variants and tasks from the same source stay in one split. Before merging independently generated banks, check for duplicate problems and cross-split overlap across all of them.

Offline templates are the default. Optional DeepSeek rewriting is available only for `FJSP` and `YarnFlow`, requires explicit activation and sends problem text and physical inputs to an external service. The production rules are synthetic assumptions. Have process engineers review them before operational use.
