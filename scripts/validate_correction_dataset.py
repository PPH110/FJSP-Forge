#!/usr/bin/env python3
"""Validate fault-repair JSONL datasets.

Checks that every candidate program in the prompt and every corrected program
in the target are executable, that the corrected program reaches OPTIMAL and
matches the metadata objective, and that the required sections are present.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from optmath_cpsat.corrections import FAULT_TYPES
from optmath_cpsat.modeling import CODE_BLOCK_RE, run_generated_program


INPUT_HEADER = "Input - Natural Language Problem:"
TARGET_HEADER = "Target - Corrected Mathematical Model and Program:"
CANDIDATE_HEADER = "Input - Candidate (Faulty) Mathematical Model and Program:"
ADVICE_HEADERS = ("## Repair Advice and Method:", "## 修复建议与方法：")


def code_blocks(text: str) -> list[str]:
    return CODE_BLOCK_RE.findall(text)


def validate_file(path: Path) -> tuple[int, dict[str, int]]:
    count = 0
    fault_seen: dict[str, int] = {}
    with path.open("r", encoding="utf-8") as file:
        for line_number, line in enumerate(file, start=1):
            if not line.strip():
                continue
            record = json.loads(line)
            record_id = record.get("id", f"line-{line_number}")
            metadata = record.get("metadata", {})
            prompt = record.get("prompt", "")
            completion = record.get("completion", "")

            if not prompt.startswith(INPUT_HEADER):
                raise SystemExit(f"{record_id}: bad prompt header")
            if CANDIDATE_HEADER not in prompt:
                raise SystemExit(f"{record_id}: missing candidate header")
            if not completion.startswith(TARGET_HEADER):
                raise SystemExit(f"{record_id}: bad completion header")
            if not any(header in completion for header in ADVICE_HEADERS):
                raise SystemExit(f"{record_id}: missing repair-advice section")

            candidate_codes = code_blocks(prompt)
            correct_codes = code_blocks(completion)
            if len(candidate_codes) != 1:
                raise SystemExit(
                    f"{record_id}: expected one candidate code block, "
                    f"found {len(candidate_codes)}"
                )
            if len(correct_codes) != 1:
                raise SystemExit(
                    f"{record_id}: expected one corrected code block, "
                    f"found {len(correct_codes)}"
                )
            candidate_code = candidate_codes[0]
            correct_code = correct_codes[0]
            if candidate_code == correct_code:
                raise SystemExit(
                    f"{record_id}: candidate and corrected programs are identical"
                )

            fault_type = metadata.get("fault_type")
            if fault_type not in FAULT_TYPES:
                raise SystemExit(
                    f"{record_id}: unknown fault_type {fault_type!r}"
                )
            fault_seen[fault_type] = fault_seen.get(fault_type, 0) + 1
            if metadata.get("language") not in {"en", "zh"}:
                raise SystemExit(
                    f"{record_id}: invalid language "
                    f"{metadata.get('language')!r}"
                )

            candidate_result = run_generated_program(
                candidate_code, f"{record_id}:candidate"
            )
            if (
                candidate_result["status"]
                != metadata.get("candidate_program_status")
            ):
                raise SystemExit(
                    f"{record_id}: candidate status "
                    f"{candidate_result['status']} != "
                    f"{metadata.get('candidate_program_status')}"
                )
            if (
                candidate_result["objective_type"]
                != metadata.get("candidate_objective_type")
            ):
                raise SystemExit(
                    f"{record_id}: candidate objective type "
                    f"{candidate_result['objective_type']} != "
                    f"{metadata.get('candidate_objective_type')}"
                )
            if metadata.get("candidate_objective_value") is not None and (
                candidate_result["objective_value"]
                != metadata.get("candidate_objective_value")
            ):
                raise SystemExit(
                    f"{record_id}: candidate objective "
                    f"{candidate_result['objective_value']} != "
                    f"{metadata.get('candidate_objective_value')}"
                )

            correct_result = run_generated_program(
                correct_code, f"{record_id}:corrected"
            )
            if correct_result["status"] != "OPTIMAL":
                raise SystemExit(
                    f"{record_id}: corrected program status "
                    f"{correct_result['status']} != OPTIMAL"
                )
            if correct_result["objective_type"] != metadata.get(
                "objective_type"
            ):
                raise SystemExit(
                    f"{record_id}: corrected objective type "
                    f"{correct_result['objective_type']} != "
                    f"{metadata.get('objective_type')}"
                )
            if correct_result["objective_value"] != metadata.get(
                "correct_objective_value"
            ):
                raise SystemExit(
                    f"{record_id}: corrected objective "
                    f"{correct_result['objective_value']} != "
                    f"{metadata.get('correct_objective_value')}"
                )
            count += 1
    return count, fault_seen


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Validate fault-repair JSONL datasets."
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=ROOT / "correction_data",
        help="directory containing en/ and zh/ correction files",
    )
    parser.add_argument(
        "--file-name",
        default="fjsp_correction_train.jsonl",
        help="input JSONL file name inside each language directory",
    )
    args = parser.parse_args()

    total = 0
    all_faults: dict[str, int] = {}
    for language in ("en", "zh"):
        path = args.data_dir / language / args.file_name
        if not path.exists():
            raise SystemExit(f"Dataset not found: {path}")
        count, fault_seen = validate_file(path)
        for fault_type, value in fault_seen.items():
            all_faults[fault_type] = all_faults.get(fault_type, 0) + value
        print(f"PASS - {count} correction records passed every check: {path}")
        total += count
    print(
        f"VALIDATION RESULT: PASS - all {total} correction records passed "
        "every check."
    )
    print(
        "Fault coverage: "
        + ", ".join(
            f"{fault_type}={count}"
            for fault_type, count in sorted(all_faults.items())
        )
    )


if __name__ == "__main__":
    main()
