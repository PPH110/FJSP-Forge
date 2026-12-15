#!/usr/bin/env python3
"""Create leakage-safe train/validation splits for FJSP JSONL datasets.

All records belonging to the same instance (English and Chinese versions, plus
any paraphrases) always stay in the same split.  Alternatively, groups can be
defined by scenario and instance size so that whole groups are held out.
"""

from __future__ import annotations

import argparse
import json
import random
from collections import defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
LANGUAGES = ("en", "zh")


def read_jsonl(path: Path) -> list[dict]:
    records = []
    with path.open("r", encoding="utf-8") as file:
        for line_number, line in enumerate(file, start=1):
            if not line.strip():
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise SystemExit(
                    f"{path}:{line_number}: invalid JSON: {exc}"
                ) from exc
    return records


def write_jsonl(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as file:
        for record in records:
            file.write(json.dumps(record, ensure_ascii=False) + "\n")


def write_messages_jsonl(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as file:
        for record in records:
            message_record = {
                "id": record["id"],
                "messages": [
                    {"role": "user", "content": record["prompt"]},
                    {"role": "assistant", "content": record["completion"]},
                ],
                "metadata": record["metadata"],
            }
            file.write(json.dumps(message_record, ensure_ascii=False) + "\n")


def messages_path_for(path: Path) -> Path:
    if path.suffix == ".jsonl":
        return path.with_name(path.stem + ".messages.jsonl")
    return path.with_name(path.name + ".messages.jsonl")


def group_key_for(metadata: dict, group_by: str) -> str:
    if group_by == "instance":
        return str(metadata.get("instance_id") or metadata.get("id") or "")
    if group_by == "scenario":
        return str(metadata.get("context_en") or metadata.get("context_zh") or "")
    if group_by == "size_scenario":
        parts = [
            str(metadata.get("context_en") or metadata.get("context_zh") or ""),
            f"J{metadata.get('num_jobs', '?')}",
            f"M{metadata.get('num_machines', '?')}",
            f"O{metadata.get('num_operations', '?')}",
            str(metadata.get("variant") or ""),
        ]
        return "|".join(parts)
    raise ValueError(f"Unsupported group_by: {group_by}")


def instance_key_for(record: dict) -> str:
    metadata = record.get("metadata", {})
    return str(metadata.get("instance_id") or record.get("id", ""))


def build_group_assignment(
    groups: dict[str, list[str]],
    val_ratio: float,
    seed: int,
) -> tuple[set[str], dict]:
    """Return the set of validation group keys and split stats."""
    total_instances = sum(len(instances) for instances in groups.values())
    target_val = (
        max(1, round(total_instances * val_ratio)) if val_ratio > 0 else 0
    )
    if target_val >= total_instances and total_instances > 0:
        target_val = total_instances - 1

    group_keys = sorted(groups)
    random.Random(seed).shuffle(group_keys)

    val_groups: set[str] = set()
    val_instances = 0
    for group_key in group_keys:
        if val_instances >= target_val:
            break
        val_groups.add(group_key)
        val_instances += len(groups[group_key])
    if target_val > 0 and not val_groups and group_keys:
        val_groups.add(group_keys[0])
        val_instances = len(groups[group_keys[0]])
    if val_groups and len(val_groups) == len(group_keys) and len(group_keys) > 1:
        # Always leave at least one group for training.
        removed = random.Random(seed + 1).choice(sorted(val_groups))
        val_groups.remove(removed)
        val_instances -= len(groups[removed])

    return val_groups, {
        "total_instances": total_instances,
        "target_val_instances": target_val,
        "actual_val_instances": val_instances,
        "num_groups": len(groups),
        "num_val_groups": len(val_groups),
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Create grouping-based train/val splits for FJSP data."
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=ROOT / "data",
        help="directory containing en/ and zh/ JSONL files",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=ROOT / "data_splits",
        help="output directory for train/ and val/",
    )
    parser.add_argument(
        "--group-by",
        choices=["instance", "size_scenario", "scenario"],
        default="instance",
        help=(
            "grouping key: instance (all EN/ZH/paraphrases of an instance), "
            "size_scenario (scenario + size + feature variant), or scenario"
        ),
    )
    parser.add_argument(
        "--val-ratio",
        type=float,
        default=0.1,
        help="target fraction of instances assigned to validation",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=20261215,
        help="deterministic shuffle seed",
    )
    parser.add_argument(
        "--file-name",
        default="fjsp_cpsat_train.jsonl",
        help="input JSONL file name inside each language directory",
    )
    args = parser.parse_args()

    if not 0.0 <= args.val_ratio < 1.0:
        raise SystemExit("--val-ratio must be in [0, 1)")
    if not args.file_name.endswith(".jsonl"):
        raise SystemExit("--file-name must end with .jsonl")

    records_by_language: dict[str, list[dict]] = {}
    by_instance: dict[str, dict[str, list[dict]]] = defaultdict(
        lambda: defaultdict(list)
    )
    group_by_instance: dict[str, str] = {}
    for language in LANGUAGES:
        path = args.data_dir / language / args.file_name
        if not path.exists():
            raise SystemExit(f"Dataset not found: {path}")
        records = read_jsonl(path)
        records_by_language[language] = records
        for record in records:
            instance_id = instance_key_for(record)
            if not instance_id:
                raise SystemExit(f"{path}: record without instance_id: {record.get('id')}")
            by_instance[instance_id][language].append(record)
            group_key = group_key_for(
                record.get("metadata", {}), args.group_by
            )
            if not group_key:
                raise SystemExit(
                    f"{path}: could not compute group key for {instance_id}"
                )
            previous_group = group_by_instance.get(instance_id)
            if previous_group is None:
                group_by_instance[instance_id] = group_key
            elif previous_group != group_key:
                raise SystemExit(
                    f"Instance {instance_id} has inconsistent group keys: "
                    f"{previous_group!r} vs {group_key!r}"
                )

    for instance_id, language_records in sorted(by_instance.items()):
        if set(language_records) != set(LANGUAGES):
            raise SystemExit(
                f"Instance {instance_id} does not have both EN and ZH records"
            )

    groups: dict[str, list[str]] = defaultdict(list)
    for instance_id, group_key in group_by_instance.items():
        groups[group_key].append(instance_id)

    val_groups, split_stats = build_group_assignment(
        groups, args.val_ratio, args.seed
    )
    if args.val_ratio > 0 and not val_groups:
        raise SystemExit("No validation groups selected")

    split_for_instance = {
        instance_id: (
            "val" if group_by_instance[instance_id] in val_groups else "train"
        )
        for instance_id in by_instance
    }

    output_files: dict[str, dict[str, str]] = {"train": {}, "val": {}}
    split_record_counts: dict[str, dict[str, int]] = {
        "train": {},
        "val": {},
    }
    split_instance_counts = {"train": 0, "val": 0}
    for split_name in ("train", "val"):
        for language in LANGUAGES:
            split_records = []
            for record in records_by_language[language]:
                instance_id = instance_key_for(record)
                if split_for_instance[instance_id] != split_name:
                    continue
                copied = json.loads(json.dumps(record, ensure_ascii=False))
                copied.setdefault("metadata", {})["split"] = split_name
                copied["metadata"]["split_group"] = group_by_instance[instance_id]
                split_records.append(copied)
            output_path = (
                args.output_dir / split_name / language / args.file_name
            )
            write_jsonl(output_path, split_records)
            message_path = messages_path_for(output_path)
            write_messages_jsonl(message_path, split_records)
            output_files[split_name][language] = str(output_path)
            split_record_counts[split_name][language] = len(split_records)
        split_instance_counts[split_name] = len(
            {
                instance_key_for(record)
                for language in LANGUAGES
                for record in records_by_language[language]
                if split_for_instance[instance_key_for(record)] == split_name
            }
        )

    for split_name in ("train", "val"):
        train_instances = {
            instance_id
            for instance_id, split in split_for_instance.items()
            if split == split_name
        }
        train_groups = {
            group_by_instance[instance_id] for instance_id in train_instances
        }
        other_split = "val" if split_name == "train" else "train"
        other_groups = {
            group_by_instance[instance_id]
            for instance_id, split in split_for_instance.items()
            if split == other_split
        }
        overlap = train_groups & other_groups
        if overlap:
            raise SystemExit(
                f"Group leakage detected between train and val: {sorted(overlap)[:5]}"
            )

    manifest = {
        "data_dir": Path(args.data_dir).as_posix(),
        "output_dir": Path(args.output_dir).as_posix(),
        "file_name": args.file_name,
        "group_by": args.group_by,
        "val_ratio": args.val_ratio,
        "seed": args.seed,
        "split_stats": split_stats,
        "split_instance_counts": split_instance_counts,
        "split_record_counts": split_record_counts,
        "output_files": output_files,
        "groups": {
            group_key: {
                "split": "val" if group_key in val_groups else "train",
                "instances": sorted(instances),
            }
            for group_key, instances in sorted(groups.items())
        },
    }
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "split_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        f"Split {split_stats['total_instances']} instances by {args.group_by}: "
        f"{split_instance_counts['train']} train / "
        f"{split_instance_counts['val']} val instances"
    )
    print(
        f"Records: train={split_record_counts['train']} "
        f"val={split_record_counts['val']}"
    )
    print(f"Manifest: {args.output_dir / 'split_manifest.json'}")


if __name__ == "__main__":
    main()
