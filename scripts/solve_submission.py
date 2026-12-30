#!/usr/bin/env python3
"""Run a checked CP-SAT tool call and return one tool message on stdout."""

import argparse
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fjsp_forge.common.dataset_io import parse_json
from fjsp_forge.common.dialogue import receipt, run_submission, submission
from fjsp_forge.common.training import compact
from fjsp_forge.loader import FAMILIES


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("family", choices=FAMILIES)
    parser.add_argument("--input", type=Path, required=True, help="Generated program or first assistant turn")
    parser.add_argument("--expected", type=Path, required=True, help="Approved physical JSON or exported example")
    parser.add_argument("--time-limit", type=float)
    args = parser.parse_args(argv)
    try:
        text = args.input.read_text(encoding="utf-8-sig")
        code = submission(text, args.family) if "<tool_call>" in text else text
        x = parse_json(args.expected.read_text(encoding="utf-8-sig"))
        if not isinstance(x, dict):
            raise ValueError("Invalid approved input")
        result = run_submission(args.family, code, expected=x.get("instance", x), time_limit=args.time_limit)
    except (ValueError, TypeError, RuntimeError, OSError) as exc:
        parser.error(str(exc))
    print(compact(receipt(args.family, result)))


if __name__ == "__main__":
    main()
