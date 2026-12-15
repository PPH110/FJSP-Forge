# Third-party notices

## OptMATH

- Repository: <https://github.com/OptSuite/OptMATH>
- License: Apache License 2.0
- Files: `third_party/optmath/backtranslation_prompts.py` (backtranslation
  prompt templates, including `GENERATE_PROMPT` and `CRITICIZE_PROMPT`) and
  `third_party/optmath/loader_upstream.py` (interface reference). License
  text: `third_party/optmath/LICENSE`.

This project adapts the OptMATH generator directory and class interface:
`generators/<Problem>/Generator.py` with
`Generator(parameters=None, seed=None)` and `generate_instance()`, plus
`metadata.json`. Because this project targets CP-SAT rather than Gurobi,
`generate_instance()` returns an OR-Tools `cp_model.CpModel`; the loader and
solver step are CP-SAT adaptations.

## Google OR-Tools

- Repository: <https://github.com/google/or-tools>
- Example: `examples/python/flexible_job_shop_sat.py` (branch `stable`)
- License: Apache License 2.0
- Upstream file, license and provenance: `third_party/or_tools/`

The CP-SAT FJSP model and the generated target programs are adapted from this
example. See `third_party/or_tools/PROVENANCE.md` for the source hash and the
list of extensions (release times, setup times, fixture capacities, machine
availability windows, global shift calendar, due dates/total-tardiness,
standalone diagnostics, validation and repair data).

## Google OR-Tools notice

> Copyright 2010-2025 Google LLC
> Licensed under the Apache License, Version 2.0.

## Format references

- ORLM / OR-Instruct: <https://github.com/Cardinal-Operations/ORLM> — the
  `Input - Natural Language Problem` / `Target - Mathematical Model and
  Program` layout follows the reference training-example format. No ORLM source
  code is copied here.
- OR-Tools CP-SAT API: <https://github.com/google/or-tools>

## Method inspiration (no code or data copied)

- Learn2Zinc / Text2Zinc / Learn2Zinc-Augmented
  (<https://huggingface.co/skadio>): inspiration for the
  "generate -> solve/verify -> keep only valid" workflow and for fault-repair
  task design. No rows from these datasets are included in the generated data.
- [llm_on_jssp](https://github.com/MLCS-Yonsei/llm_on_jssp): inspiration for
  multiple natural-language phrasing templates. Its training data is not used.
- OR-Instruct-Data-3K and IndustryOR: reviewed as possible external sources but
  not used in generated training data; their CC-BY-NC-4.0 terms and benchmark
  leakage risk make them unsuitable for commercial training here.
