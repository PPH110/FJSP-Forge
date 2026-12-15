#!/usr/bin/env python3
"""Validate the embedded CP-SAT programs in the generated EN/ZH datasets."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from optmath_cpsat.modeling import run_generated_program
from optmath_cpsat.backtranslation import validate_question
from optmath_cpsat.corrections import parse_instance_from_code


CODE_BLOCK_RE = re.compile(r"```python\n(.*?)\n```", re.DOTALL)
INPUT_HEADER = "Input - Natural Language Problem:"


def validate_file(path: Path) -> int:
    count = 0
    with path.open("r", encoding="utf-8") as file:
        for line_number, line in enumerate(file, start=1):
            if not line.strip():
                continue
            record = json.loads(line)
            record_id = record.get("id", f"line-{line_number}")
            if not record.get("prompt", "").startswith(
                INPUT_HEADER
            ):
                raise SystemExit(f"{record_id}: bad prompt header")
            if not record.get("completion", "").startswith(
                "Target - Mathematical Model and Program:"
            ):
                raise SystemExit(f"{record_id}: bad completion header")
            match = CODE_BLOCK_RE.search(record["completion"])
            if match is None:
                raise SystemExit(f"{record_id}: no Python code block")
            code = match.group(1)
            parsed = run_generated_program(code, record_id)
            metadata = record["metadata"]
            if parsed["status"] != "OPTIMAL":
                raise SystemExit(
                    f"{record_id}: expected OPTIMAL, got {parsed['status']}"
                )
            expected_type = metadata.get("objective_type", "makespan")
            actual_type = parsed["objective_type"] or "makespan"
            if actual_type != expected_type:
                raise SystemExit(
                    f"{record_id}: objective type {actual_type} != "
                    f"{expected_type}"
                )
            expected_objective = metadata.get(
                "optimal_objective", metadata.get("optimal_makespan")
            )
            actual_objective = (
                parsed["objective_value"]
                if parsed["objective_type"] is not None
                else parsed["makespan"]
            )
            if actual_objective != expected_objective:
                raise SystemExit(
                    f"{record_id}: objective {actual_objective} != "
                    f"{expected_objective}"
                )
            if expected_type == "makespan":
                expected_makespan = metadata.get(
                    "optimal_makespan", expected_objective
                )
                if parsed["makespan"] != expected_makespan:
                    raise SystemExit(
                        f"{record_id}: makespan {parsed['makespan']} != "
                        f"{expected_makespan}"
                    )
            if parsed["makespan"] is None:
                raise SystemExit(
                    f"{record_id}: target program did not report a makespan"
                )
            instance = parse_instance_from_code(code)
            language = metadata.get("language", path.parent.name)
            prompt_body = record["prompt"][len(INPUT_HEADER) :].lstrip("\n")
            prompt_ok, prompt_issues = validate_question(
                prompt_body, instance, language
            )
            if not prompt_ok:
                raise SystemExit(
                    f"{record_id}: prompt consistency check failed: "
                    + "; ".join(prompt_issues[:8])
                )
            count += 1
    return count


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=ROOT / "data",
        help="directory containing en/ and zh/ datasets",
    )
    args = parser.parse_args()
    total = 0
    for language in ("en", "zh"):
        path = args.data_dir / language / "fjsp_cpsat_train.jsonl"
        if not path.exists():
            raise SystemExit(f"Dataset not found: {path}")
        count = validate_file(path)
        print(f"PASS - {count} records passed every check: {path}")
        total += count
    print(
        f"VALIDATION RESULT: PASS - all {total} records passed every check."
    )


if __name__ == "__main__":
    main()
