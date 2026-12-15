# Provenance: Google OR-Tools flexible job shop example

- Upstream repository: <https://github.com/google/or-tools>
- Upstream path: `examples/python/flexible_job_shop_sat.py`
- Upstream branch: `stable`
- Retrieved: 2026-12-15
- License: Apache License 2.0 (see `LICENSE` in this directory)
- SHA-256 of the copied file: `ed9484f61c0d8064204b3aad32958a0e4e6eaeb377abe58a3b85f8681034c44f`

## How it is used

`flexible_job_shop_sat.py` is included unmodified as the upstream reference.
The project adapts its CP-SAT modeling pattern in
`optmath_cpsat/modeling.py`; generated target programs carry a short
attribution comment back to the upstream example.

The adapted core pattern is:

- one primary interval per operation;
- one optional interval per eligible machine, linked to the primary interval;
- `AddExactlyOne` over alternatives;
- `AddNoOverlap` per machine;
- makespan as the maximum job completion time.

The adaptation in this project adds:

- job release times;
- machine-dependent setup times (operation duration = setup + processing);
- shared fixtures with capacity one or greater (`AddNoOverlap` for capacity one,
  `AddCumulative` otherwise);
- fixed machine-availability/downtime intervals;
- a global shift calendar applied as shared fixed intervals on every machine;
- due dates and a total-tardiness objective in addition to makespan;
- standalone output lines `Status`, `ObjectiveType`, `ObjectiveValue`,
  `Makespan`;
- independent target-program execution/validation and a fault-injection repair
  dataset generator;
- synthetic instance generation, bilingual templating, DeepSeek backtranslation
  (OptMATH prompts), synonym paraphrasing, dataset splitting, and readable
  Markdown export.

The upstream intermediate-solution callback is not used. The adapted model and
target-code rendering live in `optmath_cpsat/modeling.py`; the mathematical
model text and prompts are in `optmath_cpsat/texts.py`; the generation pipeline
is in `optmath_cpsat/pipeline.py`.
