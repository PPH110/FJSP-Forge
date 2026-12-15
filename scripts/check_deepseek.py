#!/usr/bin/env python3
"""Test the configured DeepSeek API before generating a large dataset."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from optmath_cpsat.config import load_dotenv
from optmath_cpsat.deepseek import DeepSeekClient, DeepSeekError


def main() -> int:
    load_dotenv(ROOT / ".env")
    client = DeepSeekClient.from_env()
    if client is None:
        print(
            "DEEPSEEK_API_KEY is not configured. Put it in "
            f"{ROOT / '.env'} or set the environment variable.",
            file=sys.stderr,
        )
        return 2
    try:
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
    except DeepSeekError as exc:
        print(f"DeepSeek request failed: {exc}", file=sys.stderr)
        return 1
    print(f"model: {client.model}")
    print(f"base_url: {client.base_url}")
    print(f"response: {answer.strip()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
