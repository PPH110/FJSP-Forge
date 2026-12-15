# Provenance: OptMATH

- Upstream repository: <https://github.com/OptSuite/OptMATH>
- Retrieved: 2026-12-15
- License: Apache License 2.0 (see `LICENSE`)

## Files

| Local file | Upstream path | SHA-256 |
|---|---|---|
| `backtranslation_prompts.py` | `optmath/backtranslation/prompts.py` | `d7bbaac8a4bbb2948bea3132311e78f3afc61966333b17deaab4a7e8dfcee860` |
| `loader_upstream.py` | `optmath/generators/loader.py` | `112ee5bf7fd0c27c9bbcdd6daf4613d75ff0e945a3a576ef679b1393fa095bbf` |

`backtranslation_prompts.py` is used directly for the DeepSeek
"math/data -> natural language" prompt (`GENERATE_PROMPT`) and for the
post-generation consistency check (`CRITICIZE_PROMPT`).
`loader_upstream.py` is retained as the upstream reference for the generator
directory convention (one subdirectory per problem class, containing
`Generator.py` and `metadata.json`). The loader used by this project is a
CP-SAT adaptation in `optmath_cpsat/loader.py`.

## Adaptation

OptMATH's public instance pump is Gurobi-based. This project keeps the
generator directory, `Generator(parameters, seed)` class, `generate_instance`
entry point, and `metadata.json` conventions, but replaces the Gurobi-specific
model/solver plumbing with OR-Tools CP-SAT.
