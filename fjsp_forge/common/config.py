"""Project paths and optional API configuration, never scheduling parameters."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "generated_data"
REPORTS = ROOT / "reports"


def load_dotenv(path: str | Path) -> None:
    """Load simple key-value pairs without replacing external settings."""
    path = Path(path)
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip().removeprefix("export ")
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = (s.strip() for s in line.split("=", 1))
        if len(value) >= 2 and value[0] in "\"'" and value[0] == value[-1]:
            value = value[1:-1]
        if key and not os.environ.get(key):
            os.environ[key] = value
