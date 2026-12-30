<p align="center">
  <img src="docs/assets/fjsp-forge.svg" width="500" alt="FJSP-Forge">
</p>
<h3 align="center">Bilingual scheduling data, verified by CP-SAT.</h3>
<p align="center">
  <strong>English</strong> · <a href="README.zh-CN.md">简体中文</a> · <a href="docs/usage.md">Usage guide</a> · <a href="LICENSE">MIT license</a>
</p>

FJSP-Forge generates scheduling problems, standalone Python solvers and checked answers for **text-only fine-tuning and evaluation**. It produces Chinese and English conversations offline by default. No model weights or API key are required.

What does a five-minute break cost? In the [20 kg yarn example](docs/usage.md), the earliest finish is minute **55** without a break. Close the line from minute 20 to 25 and let machines resume: the lot finishes at **60**. If every machine must run uninterrupted once started, it finishes at **80**. The same lot teaches three different scheduling decisions.

## Quick start

Run these commands from the repository root in a fresh Python 3.12 environment. They generate four job shop problems, recompute the optima, preview one conversation and export training data.

```bash
python -m pip install -r requirements.txt
python scripts/generate.py FJSP --preset basic --num 4 --seed 313 --examples reports/shop
python scripts/validate_dataset.py --family FJSP --execute
python scripts/preview.py --input generated_data/FJSP/modeling --lang en --limit 1 --output reports/example.html
python scripts/mix_training.py --family FJSP --output reports/sft.jsonl
```

`--num` counts source draws, not conversation rows. The generator refuses to overwrite existing data by default. For another run, choose a new `--output-dir`, pass the same path as `--data-dir` to validation and mixing, and use fresh example and preview paths. Use `--dry-run` without `--examples` to check a run without publishing. See the [generator CLI](scripts/generate.py) or run `python scripts/generate.py --help`.

## Choose a production model

| Generator and configuration | When to use it | What the solver decides |
|---|---|---|
| [FJSP](generators/FJSP/README.md) | Jobs with ordered operations and alternative machines | Assign machines and schedule setups, fixtures and work around outages and due dates. |
| [YarnFlow](generators/YarnFlow/README.md) | One divisible lot on a seven-machine line | Process, transfer, split and merge material minute by minute without overfilling buffers. |
| [YarnNetwork](generators/YarnNetwork/README.md) | Multiple orders, variable branches or multiple feeds | Route and sequence orders on shared resources, allowing for yarn and color changes. |

```bash
python scripts/generate.py YarnFlow --num 1 --seed 20261217 --examples reports/yarn
python scripts/generate.py YarnNetwork --topology asymmetric --num-orders 2 --num 3 --seed 41
```

Each generator owns its production defaults. Supply overrides in a UTF-8 JSON file with `--config` or as an object with `--generator-params`. New schedules pause for breaks and resume with progress intact by default. YarnFlow can require restart time. Overlapping shop breaks and machine outages count only once. Both yarn models use a one-minute, 0.1 kg grid. See the [continuous flow model and worked example](docs/CONTINUOUS_FLOW_MODEL.md).

## What the model learns

A complete answer contains **a mathematical model, solver program, schedule and explanation**. The model submits a program first. The application checks its structure and inputs, rebuilds it from a trusted template and runs OR-Tools CP-SAT. The model then answers from the checked result. The [dialogue adapter](fjsp_forge/common/dialogue.py) does not execute arbitrary model-written Python. It can reject equivalent code that differs from the trusted program.

| Tasks | Supervision |
|---|---|
| `modeling`, `schedule` | Submit a program, read the tool response, then give all four sections or just the schedule JSON. |
| `physical_ir`, `clarification` | Extract production inputs or ask about missing and conflicting facts. |
| `data_repair`, `code_repair`, `schedule_repair` | Correct parameters, code or schedules with a full or local edit. Leave correct candidates alone. |
| `infeasibility` | Assess feasibility, explain conflicts and suggest supported relaxations. |

[Four optional analysis tasks](scripts/generate_analysis.py) compare counterfactuals, identify bottlenecks, evaluate upgrades and reschedule work in progress. They use checked FJSP or YarnFlow examples and inherit the source split. Rescheduling freezes the work and material movements that already happened.

**Normal schedules require matching, proven optima from two formulations.** An independent checker verifies timing, resource use and material balances. Different optimal schedules are valid. Proven infeasible sources produce diagnostic tasks only. Timeouts, unproven incumbents and invalid models are never treated as proofs of infeasibility.

## Split, export and evaluate

- The bank under `generated_data/` is organized by family, task, language and split. Translations, repair variants and break pairs stay in the same split. `--write-mode append` skips duplicates; `overwrite` replaces only the selected family. Keep legacy two-turn banks separate.
- The [mixer](scripts/mix_training.py) samples training rows only. Set weights by task, family, language and difficulty, or use an assistant-token budget. Train on the exported `messages`, never on the entire bank.
- `modeling` and `schedule` use `user → assistant → tool → assistant`. For models such as Qwen3.5-9B, [measure lengths with the actual chat template](scripts/measure_tokens.py). Supervise both assistant responses, mask the user and tool, and exclude overlong conversations rather than truncating answers.
- The [generalization suite](scripts/build_generalization_suite.py) varies numbers, scale, constraint combinations, calendars, wording, identifiers, fault types, deadline boundaries and topology. The [evaluator](scripts/evaluate_flow_predictions.py) scores equations, code and schedules separately. `--self-check` tests reference answers, not a trained model.
- HTML previews and Gantt charts are for human review only. Reports, temporary files, generated data and private settings stay local.

## Optional wording changes

Offline templates produce both languages. For FJSP and YarnFlow, use [.env.example](.env.example) to configure DeepSeek and explicitly select `--nl-mode auto` or `--nl-mode deepseek`. This sends production facts and text to an external service and may incur charges. Rewrites must pass factual checks. Automatic mode can fall back to a verified template; strict mode rejects failed rewrites. YarnNetwork uses templates only.

## Contributions and license

Issues and pull requests are welcome. Include a minimal configuration, seed and expected behavior, not credentials or private production data. To run the regression suite:

```bash
python -B -m unittest discover -s tests -q
```

Original project material is [MIT-licensed](LICENSE). Third-party materials retain their respective licenses:

- [OptMATH](https://github.com/OptSuite/OptMATH): generator interface, prompt templates and loader reference, [Apache 2.0](third_party/optmath/LICENSE).
- [Google OR-Tools](https://github.com/google/or-tools): the shop solver adapts the official flexible job shop example. Copyright 2010–2025 Google LLC, [Apache 2.0](third_party/or_tools/LICENSE).

Format and method references: [ORLM / OR-Instruct](https://github.com/Cardinal-Operations/ORLM), [Learn2Zinc](https://huggingface.co/datasets/skadio/learn2zinc-base), [Text2Zinc](https://huggingface.co/datasets/skadio/text2zinc), [llm_on_jssp](https://github.com/MLCS-Yonsei/llm_on_jssp).
