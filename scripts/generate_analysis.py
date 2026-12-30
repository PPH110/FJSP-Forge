#!/usr/bin/env python3
"""Export CP-SAT intervention conversations for one existing examples split."""

import argparse
import json
import shutil
import sys
from collections import Counter
from pathlib import Path
from tempfile import SpooledTemporaryFile

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fjsp_forge.analysis import ANALYSIS_TASKS, FAMILIES, generate_analysis, source_identity
from fjsp_forge.analysis.engine import _machines, _upgrade
from fjsp_forge.common.config import DATA
from fjsp_forge.common.dataset_io import parse_json
from fjsp_forge.common.splitting import SPLITS, source_keys
from fjsp_forge.common.training import LANGUAGES, compact


def _sources(roots, family, split):
    selected, groups, seen = [], {}, set()
    for root in roots:
        files = sorted(root.rglob("*.json")) if root.is_dir() else [root]
        for path in files:
            sample = parse_json(path.read_text(encoding="utf-8-sig"))
            if not isinstance(sample, dict) or "family" not in sample:
                raise ValueError(f"Not an exported source example: {path}")
            if family and sample["family"] != family:
                continue
            name, group, key, _ = source_identity(sample)
            if groups.setdefault((name, group), sample["split"]) != sample["split"]:
                raise ValueError("Source siblings are present in different splits")
            if (name, key) in seen:
                raise ValueError(f"Duplicate example: {path}")
            seen.add((name, key))
            if sample["split"] == split:
                selected.append(path)
    if not selected:
        raise ValueError("No matching examples in the selected split")
    return selected, groups


def export(args):
    output = args.output.resolve()
    if (output.suffix != ".jsonl" or output.is_relative_to(DATA.resolve())
            or "generated_data" in {part.casefold() for part in output.parts}):
        raise ValueError("Use a new JSONL file outside generated_data")
    if args.output.exists() or args.output.is_symlink():
        raise FileExistsError("Output already exists; choose a new file")
    if args.limit is not None and args.limit <= 0:
        raise ValueError("Use a positive limit")
    selected, groups = _sources(args.examples, args.family, args.split)
    selected = selected[:args.limit]
    counts, effects = Counter(), Counter()
    output.parent.mkdir(parents=True, exist_ok=True)
    # Do not publish incomplete experiments if any solver returns an unknown result.
    with SpooledTemporaryFile(max_size=4 << 20, dir=output.parent) as stage:
        for path in selected:
            sample = parse_json(path.read_text(encoding="utf-8-sig"))
            family, group, _, _ = source_identity(sample)
            if groups.get((family, group)) != args.split or sample["split"] != args.split:
                raise ValueError("The source split changed during export")
            if set(args.tasks) & {"bottleneck_analysis", "improvement"}:
                for machine in _machines(family, sample["instance"]):
                    upgraded = _upgrade(family, sample["instance"], machine)
                    alternate, _ = source_keys(family, upgraded)
                    if groups.get((family, alternate), args.split) != args.split:
                        raise ValueError("An upgrade trial overlaps an example from a different split")
            rows = generate_analysis(sample, args.tasks, (args.language,) if args.language else LANGUAGES,
                                     cut=args.cut, duration=args.duration, machine=args.machine,
                                     time_limit=args.time_limit)
            for row in rows:
                task, language = row["id"].split(".")[3:5]
                counts[task] += 1
                result = parse_json(row["messages"][2]["content"])
                if "effect" in result and language == (args.language or LANGUAGES[0]):
                    effects[f"{task}:{result['effect']}"] += 1
                stage.write((compact(row) + "\n").encode("utf-8"))
        stage.seek(0)
        with output.open("xb") as out:
            shutil.copyfileobj(stage, out)
    return {"split": args.split, "sources": len(selected), "rows": sum(counts.values()),
            "by_task": dict(counts), "effects_per_source": dict(effects)}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--examples", type=Path, required=True, nargs="+", help="Files or directories from generate.py --examples")
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--split", choices=SPLITS, default="train")
    p.add_argument("--family", choices=FAMILIES)
    p.add_argument("--language", choices=LANGUAGES, help="Default: both languages")
    p.add_argument("--tasks", nargs="+", choices=ANALYSIS_TASKS, default=ANALYSIS_TASKS)
    p.add_argument("--cut", type=int, help="Event start and first replannable slot; default: halfway through the schedule")
    p.add_argument("--duration", type=int, default=5, help="Event length in source time units")
    p.add_argument("--machine", help="Only one machine goes down; omit for a shop-wide break")
    p.add_argument("--time-limit", type=float, default=30, help="Seconds per optimization")
    p.add_argument("--limit", type=int, help="Maximum number of source problems to process")
    try:
        result = export(p.parse_args(argv))
    except (ValueError, OSError, RuntimeError, KeyError, TypeError) as exc:
        p.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
