#!/usr/bin/env python3
"""Measure SFT length and assistant-only truncation, excluding tool results from loss."""

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fjsp_forge.common.lengths import load_local_tokenizer, measure
from fjsp_forge.common.visuals import write_artifact


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True,
                        help="Measure stored two-turn or tool conversations; use the mixed export for SFT lengths")
    parser.add_argument("--tokenizer-local", type=Path, required=True, help="Local tokenizer with chat template")
    parser.add_argument("--max-length", type=int, default=8192, help="Right truncation threshold (default: 8192)")
    parser.add_argument("--output", type=Path, help="Optional new report.json outside generated_data")
    args = parser.parse_args(argv)
    try:
        tokenizer = load_local_tokenizer(args.tokenizer_local)
        report = measure(args.input, tokenizer, args.max_length)
        content = json.dumps(report, ensure_ascii=False, indent=2)
        if args.output:
            write_artifact(args.output, content, (".json",))
        print(content)
    except (ValueError, OSError, TypeError, KeyError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
