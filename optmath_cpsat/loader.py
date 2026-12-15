"""Dynamic generator loader adapted from OptMATH.

Source: OptSuite/OptMATH, optmath/generators/loader.py (Apache-2.0).
The loader convention is unchanged: each generator is a directory containing
one Python file with a ``Generator`` class and a ``metadata.json`` file.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from typing import Any, Dict, List, Tuple


def load_generators_from_dir(
    base_dir: str | Path,
) -> List[Tuple[Any, Dict[str, Any], Path]]:
    """Scan a directory and load all Generator classes and metadata."""
    base = Path(base_dir)
    if not base.exists() or not base.is_dir():
        return []

    results: List[Tuple[Any, Dict[str, Any], Path]] = []
    for item in sorted(base.iterdir()):
        if not item.is_dir():
            continue
        py_file = None
        metadata_file = item / "metadata.json"
        for candidate in item.iterdir():
            if candidate.suffix == ".py" and not candidate.name.startswith("__"):
                py_file = candidate
                break
        if py_file is None or not metadata_file.exists():
            continue

        try:
            Generator = _load_generator_class(py_file)
            with metadata_file.open("r", encoding="utf-8") as file:
                metadata = json.load(file)
            results.append((Generator, metadata, item))
        except Exception:
            # Match OptMATH's behavior: invalid generator folders are skipped.
            continue
    return results


def _load_generator_class(py_path: Path) -> type:
    """Dynamically load the Generator class from a Python file."""
    spec = importlib.util.spec_from_file_location("generator_module", py_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot import {py_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if not hasattr(module, "Generator"):
        raise ValueError(f"Module {py_path} has no Generator class")
    return module.Generator
