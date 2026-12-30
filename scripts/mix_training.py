#!/usr/bin/env python3
"""Export verified text-only SFT conversations by row or assistant-token quotas."""
import argparse
import json
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fjsp_forge.common.config import DATA
from fjsp_forge.common.dataset_io import audit_family, inventory, parse_json, read_rows
from fjsp_forge.common.dialogue import training_messages
from fjsp_forge.common.lengths import chat_lengths, load_local_tokenizer
from fjsp_forge.common.sampling import WEIGHTS, allocate, breakdown, checked_weights
from fjsp_forge.common.splitting import DIFFICULTIES, difficulty
from fjsp_forge.common.training import LANGUAGES, TASKS, compact
from fjsp_forge.loader import FAMILIES


def _bank_rows(root, families, languages, tasks, analysis):
    """Only admit train rows. Keep source lineage for external analysis checks."""
    assignments = {}
    for family in families:
        folder = root / family
        if not folder.is_dir():
            continue
        if folder.resolve() != folder.absolute():
            raise ValueError("Cannot mix from a redirected family")
        groups, _, _ = audit_family(folder, verify=True)
        assignments[family] = groups
        rows, levels = [], {}
        for path, task, lang, split in inventory(folder):
            if split != "train" or lang not in languages or (task not in tasks and task != "physical_ir"):
                continue
            for row in read_rows(path):
                parts = row["id"].split(".")
                if len(parts) == 8:
                    levels[parts[2]] = parts[7]
                elif task == "physical_ir" and parts[2] not in levels:
                    levels[parts[2]] = difficulty(family, parse_json(row["messages"][-1]["content"]))
                if task in tasks:
                    rows.append(row)
        for row in rows:
            key = row["id"].split(".")[2]
            yield row, levels.get(key, "unspecified")
    if analysis is not None:
        from fjsp_forge.analysis import read_analysis, related_groups
        for row in read_analysis(Path(analysis), split="train"):
            family, _, _, task, lang, *rest = row["id"].split(".")
            if family not in families or lang not in languages or task not in tasks:
                continue
            splits = assignments.get(family, {})
            if row["split"] != "train" or any(splits.get(group, "train") != "train" for group in related_groups(row)):
                raise ValueError("Analysis source or trial variant overlaps a held-out split")
            level = rest[2] if len(rest) == 3 else row["difficulty"]
            if level not in DIFFICULTIES or level != row["difficulty"] or len(row["messages"]) != 4:
                raise ValueError("Expected an analysis tool exchange with matching difficulty")
            yield {"id": row["id"], "messages": row["messages"]}, level


def mix(root, *, count=None, seed=42, weights=None, languages=LANGUAGES, families=FAMILIES,
        family_weights=None, language_weights=None, difficulty_weights=None, token_budget=None,
        tokenizer=None, max_length=None, analysis=None, report=None):
    """Return training-ready messages; IDs identify source records, never training inputs."""
    if count is not None and token_budget is not None:
        raise ValueError("Choose a row count or an assistant-token budget, not both")
    for name, value in (("count", count), ("token budget", token_budget), ("max length", max_length)):
        if value is not None and (type(value) is not int or value < 1):
            raise ValueError(f"Expected a positive integer {name}")
    if type(seed) is not int or not languages or not families or set(languages) - set(LANGUAGES) or set(families) - set(FAMILIES):
        raise ValueError("Expected an integer seed, supported families and languages")
    if tokenizer is None and (token_budget is not None or max_length is not None):
        raise ValueError("A local chat tokenizer is required for --token-budget and --max-length")

    tasks = tuple(TASKS)
    if analysis is not None:
        from fjsp_forge.analysis import ANALYSIS_TASKS
        tasks += tuple(ANALYSIS_TASKS)
        if not isinstance(weights, dict) or not any(weights.get(k) for k in ANALYSIS_TASKS):
            raise ValueError("--analysis requires a positive analysis task in --weights")
    requested = {"task": checked_weights("task", WEIGHTS if weights is None else weights, tasks)}
    for axis, distribution, choices in (("family", family_weights, families),
                                         ("language", language_weights, languages),
                                         ("difficulty", difficulty_weights, DIFFICULTIES)):
        if distribution is not None:
            requested[axis] = checked_weights(axis, distribution, choices)
    report = {} if report is None else report
    report.clear()
    report.update(seed=seed, excluded_over_length=0, max_length=max_length)
    keys, rows, costs, lengths, seen = [], [], [], [], set()
    source = _bank_rows(Path(root).resolve(), families, languages, requested["task"], analysis)
    for row, level in source:
        family, _, _, task, lang, *_ = row["id"].split(".")
        if any(axis in requested and value not in requested[axis] for axis, value in
               (("family", family), ("language", lang), ("difficulty", level))):
            continue
        if row["id"] in seen:
            raise ValueError(f"Duplicate training row: {row['id']}")
        seen.add(row["id"])
        if tokenizer is not None:
            # The solver exchange changes both the total length and the loss budget.
            _, answer, total = chat_lengths(tokenizer, training_messages(row))
            if max_length is not None and total > max_length:
                report["excluded_over_length"] += 1
                continue
            costs.append(answer)
            lengths.append(total)
        rows.append(row)
        keys.append((task, family, lang, level))

    ones = [1] * len(rows)
    indexes = allocate(keys, costs if token_budget is not None else ones, requested,
                       count=count, token_budget=token_budget, seed=seed, report=report)
    chosen = [{"id": rows[i]["id"], "messages": training_messages(rows[i])} for i in indexes]
    report["rows"] = breakdown(keys, indexes, ones)
    report["count"] = len(chosen)
    report["source_groups"] = len({tuple(r["id"].split(".")[:2]) for r in chosen})
    if tokenizer is not None:
        report["assistant_tokens"] = breakdown(keys, indexes, costs)
        report["loss_tokens"] = sum(costs[i] for i in indexes)
        report["context_tokens"] = sum(lengths[i] for i in indexes)
    return chosen


def _weights(value):
    obj = parse_json(value)
    if not isinstance(obj, dict):
        raise argparse.ArgumentTypeError("Weights must be a JSON object")
    return obj


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=DATA)
    parser.add_argument("--output", type=Path, required=True, help="New JSONL file outside the source bank")
    budget = parser.add_mutually_exclusive_group()
    budget.add_argument("--count", type=int, help="Exact conversation count, no replacement")
    budget.add_argument("--token-budget", type=int, help="Assistant-token cap apportioned by task and explicit weights")
    parser.add_argument("--tokenizer-local", type=Path, help="Local tokenizer with a tool-aware chat template")
    parser.add_argument("--max-length", type=int, help="Exclude overlong chats whole; never truncate answers")
    parser.add_argument("--analysis", type=Path, help="Optional verified analysis JSONL, with explicit task weights")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--weights", type=_weights, help="Required task shares as JSON; defaults to all eight tasks")
    for dimension, choices in (("family", FAMILIES), ("language", LANGUAGES), ("difficulty", DIFFICULTIES)):
        group = parser.add_mutually_exclusive_group()
        group.add_argument("--" + dimension, choices=choices)
        group.add_argument(f"--{dimension}-weights", type=_weights, help="Strict shares as a JSON object")
    args = parser.parse_args(argv)
    if args.output.suffix != ".jsonl" or any(args.output.resolve().is_relative_to(folder.resolve())
                                             for folder in (args.data_dir, DATA)):
        parser.error("Use a new JSONL outside the task bank")
    report = {}
    try:
        tokenizer = load_local_tokenizer(args.tokenizer_local) if args.tokenizer_local else None
        rows = mix(args.data_dir, count=args.count, seed=args.seed, weights=args.weights,
                   languages=(args.language,) if args.language else LANGUAGES,
                   families=(args.family,) if args.family else FAMILIES,
                   family_weights=args.family_weights, language_weights=args.language_weights,
                   difficulty_weights={args.difficulty: 1} if args.difficulty else args.difficulty_weights,
                   token_budget=args.token_budget, max_length=args.max_length, tokenizer=tokenizer,
                   analysis=args.analysis, report=report)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8", newline="\n") as stream:
            for row in rows:
                stream.write(compact({"messages": row["messages"]}) + "\n")
        print(json.dumps(report, indent=2))
    except (ValueError, TypeError, KeyError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
