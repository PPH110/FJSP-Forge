# FJSP-Forge

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**Synthetic flexible job-shop scheduling (FJSP) data generator for math-model and CP-SAT training data.**

FJSP-Forge generates bilingual natural-language → mathematical-model/CP-SAT-code training samples for flexible job-shop scheduling. It combines OptMATH-style generator interfaces with an OR-Tools CP-SAT modeling core, solver-based verification, controlled paraphrasing, grouped train/validation splits, and fault-repair training data.

- Repository: <https://github.com/PPH110/FJSP-Forge>
- Owner: [PPH110](https://github.com/PPH110)
- License: MIT for original project material; third-party reference material retains its original license (see [License and attribution](#license-and-attribution)).

## Features

- **FJSP with realistic constraints**: machine-dependent setup times, shared-fixture capacities, machine availability/downtime windows, a global shift calendar, release times, and job due dates.
- **Two objectives**: minimize makespan, or minimize total tardiness.
- **Bilingual NL generation**: Chinese and English prompts for every instance.
- **Solver-verified targets**: every embedded CP-SAT program is executed; the reported objective must match the internal reference optimum.
- **DeepSeek integration**: OptMATH `GENERATE_PROMPT` and `CRITICIZE_PROMPT` are used for LLM-generated descriptions, with deterministic validation, retries, and template fallback.
- **Question diversity**: 8 manufacturing scenarios, 3 English and 3 Chinese phrasing styles, and controlled synonym replacement.
- **Fault-repair datasets**: natural language + faulty model/code → corrected model/code + repair diagnosis and method.
- **Leakage-safe splits**: grouped train/validation splits by instance, by scenario, or by scenario/size/feature combination.
- **Readable Markdown exports** of both main and repair datasets.
- **Reproducibility and safe writes**: auto-generated random seeds, explicit overwrite/append mode, ID continuation, and independent validators.

## Repository layout

```text
FJSP-Forge/
├─ generators/FJSP/                 # Instance generator (OptMATH-style interface)
├─ optmath_cpsat/                   # CP-SAT modeling, NL prompts, verification, repairs
├─ scripts/                         # Generation, validation, export, split, repair tools
├─ third_party/                     # OptMATH / OR-Tools reference files and licenses
├─ data/                            # Main EN/ZH training records (JSONL + messages + stats)
├─ data_deepseek_pilot/             # One all-feature DeepSeek + CRITICIZE example instance
├─ data_splits/                     # Grouped train/val splits for main and repair data
├─ correction_data/                 # Fault-repair EN/ZH training records
├─ readable/                        # Readable Markdown of main data
├─ readable_correction/             # Readable Markdown of repair data
├─ readable_deepseek_pilot/         # Readable Markdown of the DeepSeek pilot
├─ LICENSE
├─ THIRD_PARTY_NOTICES.md
├─ requirements.txt
└─ README.md
```

## Quick start

```bash
git clone https://github.com/PPH110/FJSP-Forge.git
cd FJSP-Forge

python -m venv .venv
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
# macOS/Linux:        source .venv/bin/activate
pip install -r requirements.txt
```

Dependencies are listed in `requirements.txt` (`ortools`, `jinja2`).

### Optional: DeepSeek

Copy `.env.example` to `.env` and fill in a DeepSeek API key:

```text
DEEPSEEK_API_KEY=sk-your-key
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_MODEL=deepseek-flash
```

Then check connectivity:

```bash
python scripts/check_deepseek.py
```

DeepSeek is only needed for `--nl-mode deepseek` or `--nl-mode auto`; template mode works fully offline.

## Defaults in `scripts/generate_fjsp_dataset.py`

The entrypoint exposes a small configuration block at the top of the file:

```python
EXPECTED_INSTANCES_PER_LANGUAGE = 100
APPEND = False
RANDOM_SEED = secrets.randbelow(2**31 - 1) + 1
```

- `EXPECTED_INSTANCES_PER_LANGUAGE`: number of instances per language. Each instance produces one English and one Chinese record, so the total record count is about twice this value.
- `APPEND`: `False` overwrites existing data; `True` appends to an existing dataset.
- `RANDOM_SEED`: generated automatically on every run. The seed actually used is printed in the `Configuration:` line and stored in `metadata.dataset_seed`.
- To reproduce a previous run, pass its printed seed via `--seed`.
- CLI options `--num`, `--seed`, and `--write-mode` override these defaults.

## Generating data

Template mode (no API key required, random seed automatic):

```bash
python scripts/generate_fjsp_dataset.py --num 100 --nl-mode template
```

DeepSeek mode (requires `DEEPSEEK_API_KEY`):

```bash
python scripts/generate_fjsp_dataset.py \
  --num 100 --nl-mode deepseek \
  --output-dir data_deepseek_100
```

Auto mode uses DeepSeek when a key is available and otherwise falls back to templates:

```bash
python scripts/generate_fjsp_dataset.py --num 100 --nl-mode auto
```

Force all optional features for a single smoke-test instance (JSON argument quoting may vary by shell):

```bash
python scripts/generate_fjsp_dataset.py \
  --num 1 --nl-mode template \
  --generator-params '{"shift_calendar_probability":1.0,"fixture_probability":1.0,"fixture_second_copy_probability":1.0,"tardiness_probability":1.0,"downtime_probability":1.0}'
```

### Overwrite vs. append

- Default: overwrite existing JSONL, messages, preview, and stats files.
- Append mode preserves existing records and appends new records to `fjsp_cpsat_train.jsonl`.
- Set `APPEND = True` in `generate_fjsp_dataset.py`, or pass `--write-mode append` on the command line.
- Append mode requires paired EN/ZH files and continues the existing numeric IDs. `messages.jsonl`, `preview.md`, and `stats.json` are rebuilt from the combined dataset.
- Appending with a `--seed` already present in the existing dataset is rejected to avoid regenerating the same instances. With the default auto-generated seed this is extremely unlikely.
- Append only updates the main data files; rerun split, readable, and repair-data scripts if those derived outputs need refreshing.

## Output format

Each language directory contains:

```text
data/en/fjsp_cpsat_train.jsonl
data/en/fjsp_cpsat_train.messages.jsonl
data/en/preview.md
data/en/stats.json
```

(and the mirrored `data/zh/` files.)

Each main record has:

```json
{
  "id": "fjsp_cpsat_en_0001",
  "prompt": "Input - Natural Language Problem:\n\n...",
  "completion": "Target - Mathematical Model and Program:\n\n...",
  "metadata": {}
}
```

The completion contains a mathematical model and a standalone OR-Tools CP-SAT program. The program prints:

```text
Status: OPTIMAL
ObjectiveType: makespan | total_tardiness
ObjectiveValue: <optimal objective>
Makespan: <makespan of the reported optimal schedule>
```

Important metadata fields include:

- `objective_type`, `optimal_objective`, `optimal_makespan`
- `variant`, `features`, `context_en`, `context_zh`, `question_style`
- `num_jobs`, `num_machines`, `num_operations`, `fixture_capacities`
- `num_downtime_windows`, `num_shift_calendar_windows`
- `nl_source`, `nl_validation`, `deepseek_model`
- `instance_seed`, `dataset_seed`
- `paraphrase.canonical_question`, `paraphrase.replacements`

The mathematical model and CP-SAT code in `completion` are shared between English and Chinese records; the language difference is in the natural-language problem statement.

### Included datasets

The checked-in `data/` was generated in template mode with 100 instances per language:

- 200 main records total (100 English + 100 Chinese)
- 69 makespan instances and 31 total-tardiness instances
- 26 fixture instances, 7 multi-fixture instances, 18 downtime instances, 28 shift-calendar instances
- setup times are active on every instance
- fixture capacity 1 on 19 fixture instances and capacity 2 on 7

`data_deepseek_pilot/` contains one all-feature instance generated with a real DeepSeek call (`nl_source=deepseek`, `nl_validation=deepseek-critic`).

Exact counts are recorded in `data/stats.json` and each language's `stats.json`.

## Validation

Main data:

```bash
python scripts/validate_dataset.py --data-dir data
```

The validator fails fast on the first invalid record and exits with a non-zero status. It checks:

- prompt/completion headers;
- target program execution and `Status: OPTIMAL`;
- objective type, objective value, and (for makespan instances) makespan;
- prompt consistency with the instance data, including identifiers, numbers, setup/fixture/availability/shift/release/due/tardiness/makespan checks.

A successful run ends with:

```text
VALIDATION RESULT: PASS - all 200 records passed every check.
```

That line means all records were actually executed and passed every check, not merely that validation finished.

Repair data:

```bash
python scripts/validate_correction_dataset.py --data-dir correction_data
```

It checks candidate and corrected programs, objectives, metadata, headers, and repair-advice sections for all repair records.

## Readable Markdown

```bash
python scripts/export_readable.py --data-dir data --output-dir readable
```

This creates:

- `readable/en/index.md`, `readable/en/all.md`, `readable/en/samples/*.md`
- `readable/zh/...`

Repair data can be exported separately:

```bash
python scripts/export_readable_correction.py \
  --data-dir correction_data --output-dir readable_correction
```

Readable files use `$...$` / `$$...$$` math syntax and avoid raw HTML. Training JSONL keeps the original LaTeX notation.

## Train / validation splits

Group by instance (the default, keeps English, Chinese, paraphrases, and repair variants of the same instance together):

```bash
python scripts/make_splits.py \
  --data-dir data --output-dir data_splits/main/instance \
  --group-by instance --val-ratio 0.1 --seed 20261215
```

Group by scenario, size, and feature variant:

```bash
python scripts/make_splits.py \
  --data-dir data --output-dir data_splits/main/size_scenario \
  --group-by size_scenario --val-ratio 0.1 --seed 20261215
```

The splitter also supports `--group-by scenario`, and can split repair data with a different `--file-name`:

```bash
python scripts/make_splits.py \
  --data-dir correction_data --output-dir data_splits/correction/instance \
  --file-name fjsp_correction_train.jsonl \
  --group-by instance --val-ratio 0.1 --seed 20261215
```

Each split directory contains `train/{en,zh}/`, `val/{en,zh}/`, messages JSONL, and a `split_manifest.json` recording groups, counts, and IDs. With the included 100 instances, the checked-in splits are 90 train / 10 validation instances.

## Fault-repair data

Generate repair data from the main dataset:

```bash
python scripts/generate_correction_dataset.py \
  --data-dir data --output-dir correction_data \
  --faults-per-instance 2 --seed 20261215
```

A repair record has the following structure:

```text
Input - Natural Language Problem:
<original question>

Input - Candidate (Faulty) Mathematical Model and Program:
<faulty model + program>

Target - Corrected Mathematical Model and Program:
<correct model + program>

## Repair Advice and Method:        # Chinese records use "## 修复建议与方法："
<diagnosis + repair method>
```

The generator currently injects 14 fault types:

- omitted fixture requirements;
- incorrect fixture capacity;
- ignored machine availability/downtime;
- ignored shift calendar;
- omitted setup times;
- ignored release times;
- incorrect objective (makespan ↔ total tardiness);
- removed eligible machine;
- altered processing time, setup time, release time, or due date;
- omitted fixture requirement on a single operation.

The checked-in `correction_data/` has 200 English + 200 Chinese records, covering all 14 fault types. The included splits are 180 train / 20 validation records per language. Candidate programs are runnable and solve the mutated instance/target; the repair target restores the original problem.

## Modeling scope

Current implementation boundaries:

- setup times are fixed per operation/machine pair, not sequence-dependent;
- the shift calendar is global and shared by all machines;
- fixtures use one type (`F1`) with capacity 1 or 2;
- due dates are used only for total-tardiness instances;
- repair data covers structural/data/objective faults in runnable programs rather than syntax errors.

## Third-party references and method inspiration

The generator follows the OptMATH generator/interface convention and uses its `GENERATE_PROMPT` / `CRITICIZE_PROMPT` templates. The CP-SAT FJSP modeling pattern is adapted from the Google OR-Tools `flexible_job_shop_sat.py` example. Original third-party files and licenses are preserved under `third_party/`; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and the provenance files under `third_party/`.

Method-level inspiration (no code or dataset rows copied):

- [llm_on_jssp](https://github.com/MLCS-Yonsei/llm_on_jssp) — multiple NL phrasing templates.
- [Learn2Zinc](https://huggingface.co/datasets/skadio/learn2zinc-base) / [Learn2Zinc-Augmented](https://huggingface.co/datasets/skadio/learn2zinc-augmented) — generate → verify → keep valid samples and repair-task design.
- [Text2Zinc](https://huggingface.co/datasets/skadio/text2zinc) — general modeling benchmark perspective.
- OR-Instruct-Data-3K and IndustryOR were reviewed but not used in generated training data.

## License and attribution

- Original code, documentation, and project-authored data in this repository are released under the **MIT License**; see [LICENSE](LICENSE).
- Third-party reference material under `third_party/` retains its original license. In particular, OptMATH and Google OR-Tools material is Apache-2.0; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md), [OptMATH provenance](third_party/optmath/PROVENANCE.md), and [OR-Tools provenance](third_party/or_tools/PROVENANCE.md).
- Portions of the generated target programs are adapted from the OR-Tools FJSP example and retain its attribution notice in the generated code.

This project is not affiliated with or endorsed by the OptMATH or OR-Tools maintainers.
