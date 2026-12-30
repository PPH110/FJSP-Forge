#!/usr/bin/env python3
"""Check the offline editor by default; use --online for an explicit API probe."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fjsp_forge.common.config import load_dotenv
from fjsp_forge.common.deepseek import DeepSeekClient, DeepSeekError
from third_party.optmath.backtranslation_prompts import get_prompts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--online", action="store_true", help="read the API configuration and send a paid test request")
    args = parser.parse_args(argv)
    if not args.online:
        prompts = get_prompts()
        if not all(name in prompts for name in ("generate", "criticize", "refinement")):
            print("Missing an OptMATH prompt.", file=sys.stderr)
            return 1
        print("Offline prompt check passed. Use --online to test the API.")
        return 0
    load_dotenv(ROOT / ".env")
    try:
        client = DeepSeekClient.from_env()
        if client is None:
            print("DEEPSEEK_API_KEY is not configured.", file=sys.stderr)
            return 2
        answer = client.complete(
            [
                {
                    "role": "user",
                    "content": "Reply with exactly: OK",
                }
            ],
            temperature=0,
            max_tokens=16,
        )
    except (DeepSeekError, ValueError) as exc:
        print(f"DeepSeek request failed: {exc}", file=sys.stderr)
        return 1
    if answer.strip() != "OK":
        print("Unexpected test response.", file=sys.stderr)
        return 1
    print("DeepSeek API check passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
