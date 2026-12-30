#!/usr/bin/env python3
"""Score held-out examples, a task bank, analysis rows or a generalization suite.

By default no execution is attempted. --execute accepts approved templates only
and runs a freshly rendered solver on the approved instance, never free code.
"""
from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fjsp_forge.common.config import DATA
from fjsp_forge.common.dataset_io import audit_family, parse_json as _strict_json, read_rows, unpack_id
from fjsp_forge.common.dialogue import assemble, validate_exchange
from fjsp_forge.common.evaluation import (
    ANALYSIS_TASKS, block as _block, canonical as _canonical, native, objective as _objective, score,
)
from fjsp_forge.common.training import LANGUAGES, TASKS as BANK_TASKS, physical_ir, render_modeling
from fjsp_forge.loader import FAMILIES

TASKS = ("modeling", "physical_ir", "schedule")
EVALUATION_TASKS = (*BANK_TASKS, *ANALYSIS_TASKS)
HELD_OUT = ("val", "test", "ood_test")


def _reference(example: dict, record_id: str, task: str, language: str) -> dict:
    family = example["family"]
    instance = example.get("instance")
    solution = example.get("solution")
    if not isinstance(instance, dict) or not isinstance(solution, dict) or solution.get("status") != "OPTIMAL":
        raise ValueError(f"{record_id}: expected an instance and a verified optimal reference")
    solution = native(family, {k: v for k, v in solution.items() if k != "solver_wall_time_seconds"})
    optimum = _objective(family, instance, solution)
    if optimum is None:
        raise ValueError(f"{record_id}: invalid reference schedule or objective")
    if task == "modeling":
        completion = render_modeling(family, instance, solution, language)
    elif task == "physical_ir":
        completion = _canonical(physical_ir(family, instance))
    else:
        completion = _canonical(solution)
    return {"id": record_id, "completion": completion, "metadata": {
        "task_family": task, "language": language, "family": family, "instance": instance,
        "tier": instance.get("tier", instance.get("difficulty", "unspecified")),
        "optimum": optimum, "secondary_optimum": solution.get("secondary_value"),
    }}


def load_examples(paths: list[Path], *, split: str, task: str, language: str, family: str = "YarnFlow") -> list[dict]:
    """Select held-out IDs only, including when given mixed recursive exports."""
    if split not in HELD_OUT or task not in TASKS or language not in LANGUAGES or family not in FAMILIES:
        raise ValueError("invalid family, held-out split, task or language")
    rows = []
    seen = set()
    for root in paths:
        for path in sorted(root.rglob("*.json")) if root.is_dir() else [root]:
            value = _strict_json(path.read_text(encoding="utf-8-sig"))
            if not isinstance(value, dict) or value.get("family") not in FAMILIES:
                raise ValueError(f"{path}: expected an exported source example")
            if value["family"] != family:
                continue
            source = value.get("id")
            if not isinstance(source, str) or not source.strip() or source in seen:
                raise ValueError(f"{path}: missing or duplicate example ID")
            seen.add(source)
            if value.get("split") not in ("train", *HELD_OUT):
                raise ValueError(f"{path}: missing or invalid split")
            if value["split"] != split:
                continue
            records = value.get("records")
            if not isinstance(records, dict) or not isinstance(records.get(language, {}), dict):
                raise ValueError(f"{path}: invalid record mapping")
            mapping = records.get(language, {})
            if task not in mapping:
                continue
            record_id = mapping[task]
            if not isinstance(record_id, str) or not record_id.strip():
                raise ValueError(f"{path}: expected a nonempty record ID")
            rows.append(_reference(value, record_id, task, language))
    if not rows or len({row["id"] for row in rows}) != len(rows):
        raise ValueError("empty or duplicate reference IDs for the selected held-out split, task and language")
    return rows


def load_bank(root, *, family, split, task, language):
    """Load by verified bank identity. Never infer targets from question wording."""
    if split not in HELD_OUT or family not in FAMILIES or task not in BANK_TASKS or language not in LANGUAGES:
        raise ValueError("invalid bank selection; choose a held-out split and a bank task")
    folder = root if root.name == family else root / family
    audit_family(folder)
    rows = []
    legacy_models = None
    for raw in read_rows(folder / task / language / f"{split}.jsonl"):
        group, key, variant = unpack_id(raw, family, task, language)
        labels, messages = raw["id"].split("."), raw["messages"]
        answer = assemble(messages) if task == "modeling" else messages[-1]["content"]
        meta = {"family": family, "language": language, "task_family": task, "variant": variant,
                "tier": labels[7] if len(labels) == 8 else "unspecified"}
        if task in ("modeling", "schedule"):
            if len(messages) == 4:
                x, result = validate_exchange(messages, family, task, language)
            else:
                from fjsp_forge.common.validation import _inputs
                if task == "schedule":
                    if legacy_models is None:
                        legacy_models = {unpack_id(r, family, "modeling", language)[:2]: assemble(r["messages"])
                                         for r in read_rows(folder / "modeling" / language / f"{split}.jsonl")}
                    model = legacy_models.get((group, key))
                    if not model or _canonical(_strict_json(_block(model, "json"))) != _canonical(_strict_json(answer)):
                        raise ValueError("legacy schedule lacks a matching verified modeling record; use --examples")
                else:
                    model = answer
                x = _inputs(family, _block(model, "python"))
                result = _strict_json(_block(model, "json"))
            ref = _reference({"family": family, "instance": x, "solution": result}, raw["id"], task, language)
            meta.update(instance=x, optimum=ref["metadata"]["optimum"], secondary_optimum=result.get("secondary_value"))
            if task == "modeling":
                answer = ref["completion"]
        elif task == "physical_ir":
            meta["instance"] = _strict_json(answer)
        rows.append({"id": raw["id"], "prompt": messages[0]["content"], "completion": answer, "metadata": meta})
    return rows


def load_analysis(path, *, family, task, split, language):
    if split not in HELD_OUT or task not in ANALYSIS_TASKS:
        raise ValueError("expected an analysis task on a held-out split")
    from fjsp_forge.analysis import read_analysis
    rows = []
    for raw in read_analysis(path, split=split):
        labels = raw["id"].split(".")
        if labels[0] == family and labels[3:5] == [task, language]:
            rows.append({"id": raw["id"], "prompt": raw["messages"][0]["content"], "completion": raw["messages"][-1]["content"],
                         "metadata": {"family": family, "task_family": task, "language": language,
                                      "tier": raw["difficulty"]}})
    return rows


def summarize(scores: list[dict]) -> dict:
    result = {"count": len(scores), "conditional_counts": {}}
    for key in sorted(set().union(*(s.keys() for s in scores))):
        values = [row[key] for row in scores if row.get(key) is not None]
        result[key] = round(statistics.mean(values), 6) if values else None
        if len(values) < len(scores):
            result["conditional_counts"][key] = len(values)
    return result


def evaluate(rows: list[dict], predictions: dict[str, str | list], *, execute=False, time_limit=None) -> dict:
    expected = {r["id"] for r in rows}
    if not rows or len(expected) != len(rows):
        raise ValueError("empty or duplicate reference IDs")
    families = {row["metadata"]["family"] for row in rows}
    tasks = {row["metadata"]["task_family"] for row in rows}
    languages = {row["metadata"]["language"] for row in rows}
    if len(families) != 1 or len(tasks) != 1 or len(languages) != 1:
        raise ValueError("evaluate one task family and one language at a time")
    if predictions.keys() - expected:
        raise ValueError("prediction IDs must belong to the selected held-out split, task and language")
    if execute and tasks != {"modeling"}:
        raise ValueError("--execute requires a modeling submission with a full program")
    if time_limit is not None and (not execute or not math.isfinite(time_limit) or time_limit <= 0):
        raise ValueError("--time-limit needs --execute and a positive finite timeout")
    groups = defaultdict(list)
    axes = defaultdict(list)
    variants = defaultdict(list)
    pairs = defaultdict(list)
    for row in rows:
        metrics = score(row, predictions.get(row["id"]), execute=execute, time_limit=time_limit)
        groups[row["metadata"]["tier"]].append(metrics)
        if "axis" in row["metadata"]:
            axes[row["metadata"]["axis"]].append(metrics)
            pairs[row["metadata"]["axis"], row["metadata"]["pair"]].append(metrics)
        if "variant" in row["metadata"]:
            variants[row["metadata"]["variant"]].append(metrics)
    by_axis = {k: summarize(group) for k, group in sorted(axes.items())}
    if pairs:
        metric = {"modeling": "joint_match", "schedule": "optimal", "physical_ir": "exact_ir",
                  "code_repair": "repair_success", "infeasibility": "diagnosis_correct"}[next(iter(tasks))]
        for name, summary in by_axis.items():
            checks = [len(group) == 2 and all(m[metric] for m in group)
                      for (axis, _), group in pairs.items() if axis == name]
            summary.update(pair_count=len(checks), pair_metric=metric,
                           pair_pass_rate=round(sum(checks) / len(checks), 6))
    return {"family": next(iter(families)), "task_family": next(iter(tasks)), "language": next(iter(languages)),
            "trusted_solver_replay": execute,
            "overall": summarize([item for group in groups.values() for item in group]),
            "by_axis": by_axis,
            "by_variant": {k: summarize(group) for k, group in sorted(variants.items())},
            "by_tier": {k: summarize(group) for k, group in sorted(groups.items())}}


def read_predictions(path: Path) -> dict[str, str | list]:
    predictions = {}
    with path.open(encoding="utf-8-sig") as stream:
        for line in stream:
            if not line.strip():
                continue
            obj = _strict_json(line)
            if (not isinstance(obj, dict) or not isinstance(obj.get("id"), str) or not obj["id"].strip()
                    or obj["id"] in predictions or ("messages" in obj) == ("completion" in obj)
                    or not (isinstance(obj.get("completion"), str) or isinstance(obj.get("messages"), list))):
                raise ValueError("every prediction needs a unique string id and either completion or messages")
            predictions[obj["id"]] = obj.get("completion", obj.get("messages"))
    return predictions


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--examples", type=Path, nargs="+", help="primary source examples only")
    inputs.add_argument("--bank", type=Path, help="task bank root, including repair, diagnosis and clarification")
    inputs.add_argument("--analysis", type=Path, help="verified analysis JSONL file")
    inputs.add_argument("--suite", type=Path, help="test-only generalization suite directory")
    parser.add_argument("--exclude-bank", type=Path, default=DATA, help="check suite isolation against this bank")
    parser.add_argument("--axis", help="select one suite axis only")
    parser.add_argument("--execute", action="store_true", help="replay trusted modeling submissions via CP-SAT")
    parser.add_argument("--time-limit", type=float, help="positive reference solver timeout with --execute")
    parser.add_argument("--family", choices=FAMILIES, default="YarnFlow")
    parser.add_argument("--split", choices=HELD_OUT, required=True)
    parser.add_argument("--task", choices=EVALUATION_TASKS, required=True)
    parser.add_argument("--language", choices=LANGUAGES, required=True)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--predictions", type=Path, help="JSONL with id and either completion or messages")
    source.add_argument("--self-check", action="store_true", help="score references only, no model involved")
    args = parser.parse_args(argv)
    try:
        selector = dict(family=args.family, split=args.split, task=args.task, language=args.language)
        if args.axis and not args.suite:
            raise ValueError("--axis requires --suite")
        if args.suite:
            from scripts.build_generalization_suite import load_suite
            rows = load_suite(args.suite, bank=args.exclude_bank, axis=args.axis, **selector)
        elif args.bank:
            rows = load_bank(args.bank, **selector)
        elif args.analysis:
            rows = load_analysis(args.analysis, **selector)
        else:
            rows = load_examples(args.examples, **selector)
        predictions = ({row["id"]: row["completion"] for row in rows} if args.self_check
                       else read_predictions(args.predictions))
        result = evaluate(rows, predictions, execute=args.execute, time_limit=args.time_limit)
    except (ValueError, OSError, KeyError, TypeError, RuntimeError) as exc:
        parser.error(str(exc))
    print(json.dumps({"reference_self_check": args.self_check, "task": args.task,
                      "split": args.split, "language": args.language, **result}, indent=2))


if __name__ == "__main__":
    main()
