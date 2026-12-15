"""OptMATH-style FJSP generation pipeline (CP-SAT + DeepSeek optional)."""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import ortools

from .backtranslation import generate_question, validate_question
from .config import load_dotenv
from .deepseek import DEFAULT_BASE_URL, DEFAULT_MODEL, DeepSeekClient
from .loader import load_generators_from_dir
from .modeling import (
    DEFAULT_TIME_LIMIT,
    build_python_code,
    run_generated_program,
)
from .paraphrase import apply_synonym_replacement
from .texts import (
    TARGET_HEADER,
    build_mathematical_model,
    build_prompt,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]
LANGUAGES = ("en", "zh")
MODELING_SOURCE = (
    "Adapted from google/or-tools "
    "examples/python/flexible_job_shop_sat.py (Apache-2.0)"
)
FORMAT_REFERENCE = "ORLM / OR-Instruct prompt-completion layout"
TRAIN_FILE_NAME = "fjsp_cpsat_train.jsonl"
INSTANCE_ID_RE = re.compile(r"^fjsp_cpsat_(\d+)$")
RECORD_ID_RE = re.compile(r"^fjsp_cpsat_(en|zh)_(\d+)$")


@dataclass
class GeneratedInstance:
    instance_id: str
    instance_seed: int
    objective: int
    objective_type: str
    makespan: int
    variant: str
    instance: dict
    target_code: str
    target_completion: str
    generator_metadata: dict = field(default_factory=dict)


def load_generator():
    generators = load_generators_from_dir(PROJECT_ROOT / "generators")
    if not generators:
        raise FileNotFoundError(
            f"No OptMATH-style generator found under {PROJECT_ROOT / 'generators'}"
        )
    return generators[0]


def generate_instances(
    count: int,
    seed: int,
    generator_params: dict | None = None,
    max_attempts: int = 200,
    verbose: bool = True,
    instance_start_index: int = 1,
) -> list[GeneratedInstance]:
    Generator, metadata, _ = load_generator()
    rng = random.Random(seed)
    results: list[GeneratedInstance] = []
    failed_instances = 0

    while len(results) < count:
        index = instance_start_index + len(results)
        instance_id = f"fjsp_cpsat_{index:04d}"
        accepted = False
        for _ in range(max_attempts):
            instance_seed = rng.randint(1, 2**31 - 1)
            generator = Generator(
                parameters=generator_params, seed=instance_seed
            )
            generator.generate_instance()
            objective = generator.solve()
            if generator.status != "OPTIMAL" or objective is None:
                failed_instances += 1
                continue

            instance = generator.instance
            code = build_python_code(instance)
            parsed = run_generated_program(code, instance_id)
            objective_type = instance.get("objective", "makespan")
            if parsed["status"] != "OPTIMAL":
                failed_instances += 1
                continue
            if parsed["objective_type"] != objective_type:
                failed_instances += 1
                continue
            if parsed["objective_value"] != objective:
                failed_instances += 1
                continue
            if parsed["makespan"] is None:
                failed_instances += 1
                continue
            if (
                objective_type == "makespan"
                and parsed["makespan"] != objective
            ):
                failed_instances += 1
                continue

            completion = (
                f"{TARGET_HEADER}\n\n"
                f"{build_mathematical_model(instance)}\n\n"
                "## Program using CP-SAT solver:\n"
                f"```python\n{code}\n```"
            )
            results.append(
                GeneratedInstance(
                    instance_id=instance_id,
                    instance_seed=instance_seed,
                    objective=objective,
                    objective_type=objective_type,
                    makespan=parsed["makespan"],
                    variant=generator.instance["variant"],
                    instance=instance,
                    target_code=code,
                    target_completion=completion,
                    generator_metadata=metadata,
                )
            )
            accepted = True
            break
        if not accepted:
            raise RuntimeError(
                f"Unable to generate a valid instance {instance_id} "
                f"after {max_attempts} attempts"
            )
        if verbose and (len(results) % 10 == 0 or len(results) == count):
            print(f"  generated {len(results)}/{count} instances")

    if failed_instances and verbose:
        print(f"  skipped {failed_instances} failed solver attempts")
    return results


def _description_worker(
    task: tuple[GeneratedInstance, str, DeepSeekClient | None, str, int, bool]
) -> tuple[str, str, str, str, str]:
    instance_record, language, client, mode, max_attempts, use_critic = task
    text, source, validation = generate_question(
        instance_record.instance,
        language,
        client=client,
        mode=mode,
        max_attempts=max_attempts,
        use_critic=use_critic,
    )
    return instance_record.instance_id, language, text, source, validation


def generate_descriptions(
    instances: list[GeneratedInstance],
    client: DeepSeekClient | None,
    mode: str,
    max_attempts: int = 3,
    workers: int = 4,
    use_critic: bool = True,
    verbose: bool = True,
) -> dict[str, dict[str, tuple[str, str, str]]]:
    tasks = [
        (instance_record, language, client, mode, max_attempts, use_critic)
        for instance_record in instances
        for language in LANGUAGES
    ]
    use_deepseek = client is not None and mode in {"auto", "deepseek"}
    if use_deepseek and workers > 1:
        with ThreadPoolExecutor(max_workers=workers) as executor:
            results = list(executor.map(_description_worker, tasks))
    else:
        results = [_description_worker(task) for task in tasks]

    descriptions: dict[str, dict[str, tuple[str, str, str]]] = {}
    for instance_id, language, text, source, validation in results:
        descriptions.setdefault(instance_id, {})[language] = (
            text,
            source,
            validation,
        )
    if verbose:
        counts: dict[str, int] = {}
        for by_language in descriptions.values():
            for _, source, _ in by_language.values():
                counts[source] = counts.get(source, 0) + 1
        print(f"  description sources: {counts}")
    return descriptions


def build_records(
    instances: list[GeneratedInstance],
    descriptions: dict[str, dict[str, tuple[str, str, str]]],
    seed: int,
    synonyms_min: int,
    synonyms_max: int,
    deepseek_model: str | None,
    record_start_index: int = 1,
) -> dict[str, list[dict]]:
    records_by_language: dict[str, list[dict]] = {
        language: [] for language in LANGUAGES
    }
    for offset, instance_record in enumerate(instances):
        index = record_start_index + offset
        instance = instance_record.instance
        for language in LANGUAGES:
            canonical, source, validation = descriptions[
                instance_record.instance_id
            ][language]
            rng = random.Random(
                f"{seed}:{instance_record.instance_id}:{language}"
            )
            question, replacements = apply_synonym_replacement(
                canonical,
                language,
                rng,
                count_min=synonyms_min,
                count_max=synonyms_max,
            )
            prompt_ok, prompt_issues = validate_question(
                question, instance, language
            )
            if not prompt_ok:
                raise ValueError(
                    f"{instance_record.instance_id}/{language}: "
                    "prompt failed consistency checks: "
                    + "; ".join(prompt_issues[:8])
                )
            record_id = f"fjsp_cpsat_{language}_{index:04d}"
            metadata = {
                "id": record_id,
                "instance_id": instance_record.instance_id,
                "language": language,
                "solver": "CP-SAT",
                "ortools_version": ortools.__version__,
                "solver_time_limit_seconds": DEFAULT_TIME_LIMIT,
                "solver_status": "OPTIMAL",
                "objective_type": instance_record.objective_type,
                "optimal_objective": instance_record.objective,
                "optimal_makespan": instance_record.makespan,
                "nl_source": source,
                "nl_validation": validation,
                "deepseek_model": (
                    deepseek_model if source == "deepseek" else None
                ),
                "variant": instance_record.variant,
                "features": instance.get("features", []),
                "context_en": instance["context_en"],
                "context_zh": instance["context_zh"],
                "question_style": instance.get("question_style", {}),
                "num_jobs": len(instance["jobs"]),
                "num_machines": len(instance["machines"]),
                "num_operations": sum(
                    len(job["operations"]) for job in instance["jobs"]
                ),
                "num_fixtures": len(instance["fixtures"]),
                "fixture_capacities": instance.get("fixture_capacities", {}),
                "num_downtime_windows": sum(
                    len(windows) for windows in instance["downtimes"].values()
                ),
                "num_shift_calendar_windows": len(
                    instance.get("shift_calendar", [])
                ),
                "instance_seed": instance_record.instance_seed,
                "dataset_seed": seed,
                "generator": "generators/FJSP/Generator.py",
                "generator_interface": "OptMATH Generator(parameters, seed) + generate_instance()",
                "generator_subclass": instance_record.generator_metadata.get(
                    "subclass", ""
                ),
                "modeling_source": MODELING_SOURCE,
                "format_reference": FORMAT_REFERENCE,
                "paraphrase": {
                    "count": len(replacements),
                    "replacements": replacements,
                    "canonical_question": canonical,
                },
            }
            record = {
                "id": record_id,
                "prompt": build_prompt(question),
                "completion": instance_record.target_completion,
                "metadata": metadata,
            }
            records_by_language[language].append(record)
    return records_by_language


def _sizes(values: list[int]) -> dict:
    return {"min": min(values), "max": max(values), "avg": round(sum(values) / len(values), 2)}


def _language_stats(
    records: list[dict],
    language: str,
    seed: int,
    nl_mode: str,
    synonyms_min: int,
    synonyms_max: int,
) -> dict:
    sources: dict[str, int] = {}
    validations: dict[str, int] = {}
    variants: dict[str, int] = {}
    contexts: dict[str, int] = {}
    question_styles: dict[str, int] = {}
    objectives: dict[str, int] = {}
    features: dict[str, int] = {}
    fixture_capacities: dict[str, int] = {}
    for record in records:
        source = record["metadata"]["nl_source"]
        sources[source] = sources.get(source, 0) + 1
        validation = record["metadata"].get("nl_validation", "")
        validations[validation] = validations.get(validation, 0) + 1
        variant = record["metadata"]["variant"]
        variants[variant] = variants.get(variant, 0) + 1
        context_key = "context_en" if language == "en" else "context_zh"
        context = record["metadata"].get(context_key, "")
        contexts[context] = contexts.get(context, 0) + 1
        style = record["metadata"].get("question_style", {}).get(language)
        if style is not None:
            style_key = str(style)
            question_styles[style_key] = question_styles.get(style_key, 0) + 1
        objective_type = record["metadata"].get("objective_type", "makespan")
        objectives[objective_type] = objectives.get(objective_type, 0) + 1
        for feature in record["metadata"].get("features", []):
            features[feature] = features.get(feature, 0) + 1
        for capacity in record["metadata"].get(
            "fixture_capacities", {}
        ).values():
            capacity_key = str(capacity)
            fixture_capacities[capacity_key] = (
                fixture_capacities.get(capacity_key, 0) + 1
            )
    replacement_counts = [
        record["metadata"]["paraphrase"]["count"] for record in records
    ]
    dataset_seeds = sorted(
        {
            record["metadata"].get("dataset_seed")
            for record in records
            if record["metadata"].get("dataset_seed") is not None
        }
    )
    return {
        "language": language,
        "count": len(records),
        "seed": seed,
        "dataset_seeds": dataset_seeds,
        "nl_mode": nl_mode,
        "nl_sources": sources,
        "nl_validations": validations,
        "variants": variants,
        "contexts": contexts,
        "question_styles": question_styles,
        "objectives": objectives,
        "features": features,
        "fixture_capacities": fixture_capacities,
        "num_jobs": _sizes([r["metadata"]["num_jobs"] for r in records]),
        "num_machines": _sizes([r["metadata"]["num_machines"] for r in records]),
        "num_operations": _sizes(
            [r["metadata"]["num_operations"] for r in records]
        ),
        "num_shift_calendar_windows": _sizes(
            [r["metadata"].get("num_shift_calendar_windows", 0) for r in records]
        ),
        "paraphrase": {
            "synonyms_min": synonyms_min,
            "synonyms_max": synonyms_max,
            "total_replacements": sum(replacement_counts),
            "avg_replacements": round(
                sum(replacement_counts) / len(records), 2
            ),
            "min_replacements": min(replacement_counts),
            "max_replacements": max(replacement_counts),
        },
        "solver": "CP-SAT",
        "solver_time_limit_seconds": DEFAULT_TIME_LIMIT,
        "modeling_source": MODELING_SOURCE,
        "format_reference": FORMAT_REFERENCE,
        "verification": (
            "Every embedded CP-SAT program was executed and matched its "
            "reference optimal objective; for makespan instances the reported "
            "makespan also matched."
        ),
    }


def _write_jsonl(path: Path, records: list[dict]) -> None:
    with path.open("w", encoding="utf-8") as file:
        for record in records:
            file.write(json.dumps(record, ensure_ascii=False) + "\n")


def _write_messages_jsonl(path: Path, records: list[dict]) -> None:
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


def _read_jsonl(path: Path) -> list[dict]:
    records: list[dict] = []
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


def _append_jsonl(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    needs_newline = False
    if path.exists() and path.stat().st_size > 0:
        with path.open("rb") as file:
            file.seek(-1, os.SEEK_END)
            needs_newline = file.read(1) != b"\n"
    with path.open("a", encoding="utf-8") as file:
        if needs_newline:
            file.write("\n")
        for record in records:
            file.write(json.dumps(record, ensure_ascii=False) + "\n")


def _load_existing_dataset(
    output_dir: Path,
) -> tuple[dict[str, list[dict]] | None, int, set[int]]:
    """Read an existing paired EN/ZH dataset for append mode.

    Returns (existing_records, next_numeric_index, existing_dataset_seeds).
    If no training files exist, returns (None, 1, set()).
    """
    paths = {
        language: output_dir / language / TRAIN_FILE_NAME
        for language in LANGUAGES
    }
    existing_languages = [
        language for language in LANGUAGES if paths[language].exists()
    ]
    if not existing_languages:
        return None, 1, set()
    if len(existing_languages) != len(LANGUAGES):
        missing = [
            language for language in LANGUAGES if language not in existing_languages
        ]
        raise SystemExit(
            "Append mode requires both EN and ZH training files; "
            f"missing: {', '.join(missing)}. Refusing to append with a "
            "partial dataset."
        )

    existing = {
        language: _read_jsonl(paths[language])
        for language in LANGUAGES
    }
    if not any(existing.values()):
        return None, 1, set()
    if not all(existing.values()):
        raise SystemExit(
            "Append mode found an empty language file; EN and ZH must both "
            "have the same paired instances."
        )

    instance_sets: dict[str, set[str]] = {}
    for language, records in existing.items():
        record_ids: set[str] = set()
        instance_ids: set[str] = set()
        for record in records:
            metadata = record.get("metadata")
            if not isinstance(metadata, dict):
                raise SystemExit(
                    f"{paths[language]}: record without metadata; cannot append"
                )
            record_id = record.get("id")
            instance_id = metadata.get("instance_id")
            if not record_id or not instance_id:
                raise SystemExit(
                    f"{paths[language]}: record missing id or instance_id; "
                    "cannot append"
                )
            if record_id in record_ids:
                raise SystemExit(
                    f"{paths[language]}: duplicate record id {record_id!r}"
                )
            if instance_id in instance_ids:
                raise SystemExit(
                    f"{paths[language]}: duplicate instance_id {instance_id!r}"
                )
            record_ids.add(str(record_id))
            instance_ids.add(str(instance_id))
        instance_sets[language] = instance_ids

    if instance_sets["en"] != instance_sets["zh"]:
        raise SystemExit(
            "Append mode requires paired EN/ZH instances with identical "
            "instance_id sets; found a mismatch."
        )

    existing_seeds: set[int] = set()
    for records in existing.values():
        for record in records:
            seed = record.get("metadata", {}).get("dataset_seed")
            if seed is not None:
                existing_seeds.add(int(seed))

    max_suffix = 0
    for records in existing.values():
        for record in records:
            record_id = str(record.get("id", ""))
            record_match = RECORD_ID_RE.match(record_id)
            if record_match:
                max_suffix = max(max_suffix, int(record_match.group(2)))
            instance_id = str(
                record.get("metadata", {}).get("instance_id", "")
            )
            instance_match = INSTANCE_ID_RE.match(instance_id)
            if instance_match:
                max_suffix = max(max_suffix, int(instance_match.group(1)))
    if max_suffix == 0:
        max_suffix = max(len(records) for records in existing.values())

    return existing, max_suffix + 1, existing_seeds


def _write_preview(
    path: Path, records: list[dict], language: str, preview_count: int
) -> None:
    lines = [
        f"# FJSP CP-SAT Training Example Preview ({language})",
        "",
        "The dataset files are JSONL. This preview renders the first records "
        "as Markdown.",
        "",
    ]
    for record in records[:preview_count]:
        lines.extend(
            [
                f"## {record['id']}",
                "",
                "### Prompt",
                "",
                "```text",
                record["prompt"],
                "```",
                "",
                "### Completion",
                "",
                "~~~~markdown",
                record["completion"],
                "~~~~",
                "",
            ]
        )
    path.write_text("\n".join(lines), encoding="utf-8")


def write_outputs(
    records_by_language: dict[str, list[dict]],
    output_dir: Path,
    seed: int,
    nl_mode: str,
    synonyms_min: int,
    synonyms_max: int,
    preview_count: int,
    *,
    write_mode: str = "overwrite",
    existing_records_by_language: dict[str, list[dict]] | None = None,
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    appending_existing = (
        write_mode == "append" and existing_records_by_language is not None
    )
    combined_records = {
        language: (
            list(existing_records_by_language[language])
            + list(records_by_language[language])
            if appending_existing
            else list(records_by_language[language])
        )
        for language in LANGUAGES
    }
    dataset_seeds = sorted(
        {
            record["metadata"].get("dataset_seed")
            for records in combined_records.values()
            for record in records
            if record["metadata"].get("dataset_seed") is not None
        }
    )
    combined_stats = {
        "languages": list(LANGUAGES),
        "instances_per_language": len(combined_records["en"]),
        "seed": seed,
        "dataset_seeds": dataset_seeds,
        "nl_mode": nl_mode,
        "write_mode": write_mode,
        "records_added_this_run": {
            language: len(records_by_language[language])
            for language in LANGUAGES
        },
        "solver": "CP-SAT",
        "modeling_source": MODELING_SOURCE,
        "format_reference": FORMAT_REFERENCE,
    }
    language_stats = {}
    for language in LANGUAGES:
        new_records = records_by_language[language]
        language_records = combined_records[language]
        language_dir = output_dir / language
        language_dir.mkdir(parents=True, exist_ok=True)
        train_path = language_dir / TRAIN_FILE_NAME
        if appending_existing:
            _append_jsonl(train_path, new_records)
        else:
            _write_jsonl(train_path, new_records)
        _write_messages_jsonl(
            language_dir / "fjsp_cpsat_train.messages.jsonl", language_records
        )
        _write_preview(
            language_dir / "preview.md",
            language_records,
            language,
            preview_count,
        )
        stats = _language_stats(
            language_records,
            language,
            seed,
            nl_mode,
            synonyms_min,
            synonyms_max,
        )
        stats["write_mode"] = write_mode
        stats["records_added_this_run"] = len(new_records)
        (language_dir / "stats.json").write_text(
            json.dumps(stats, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        language_stats[language] = stats
    combined_stats["language_stats"] = language_stats
    (output_dir / "stats.json").write_text(
        json.dumps(combined_stats, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    if appending_existing:
        print(
            f"Appended {len(records_by_language['en'])} new records per "
            f"language to {output_dir / 'en'} and {output_dir / 'zh'} "
            f"({len(combined_records['en'])} total records per language)"
        )
    else:
        print(f"Wrote datasets under {output_dir / 'en'} and {output_dir / 'zh'}")
    print(json.dumps(combined_stats, ensure_ascii=False, indent=2))


def parse_args(
    argv: list[str] | None = None,
    *,
    default_num: int = 100,
    default_seed: int = 20261215,
    default_write_mode: str = "overwrite",
) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Generate FJSP CP-SAT training data using an OptMATH-style "
            "generator directory, with bilingual natural-language prompts "
            "and controlled synonym substitution."
        )
    )
    parser.add_argument(
        "--num",
        type=int,
        default=default_num,
        help=(
            "number of instances per language (default: "
            f"{default_num}; EN and ZH each get --num)"
        ),
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=default_seed,
        help=f"random seed (default: {default_seed})",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=PROJECT_ROOT / "data",
        help="output directory (default: <project>/data)",
    )
    parser.add_argument(
        "--write-mode",
        choices=["overwrite", "append"],
        default=default_write_mode,
        help=(
            "overwrite replaces existing dataset files; append keeps existing "
            "records, continues ID numbering, and appends new records "
            f"(default: {default_write_mode}; use a new --seed when appending "
            "to avoid regenerating old instances)"
        ),
    )
    parser.add_argument(
        "--nl-mode",
        choices=["auto", "deepseek", "template"],
        default="auto",
        help="auto uses DeepSeek when DEEPSEEK_API_KEY is set, else template",
    )
    parser.add_argument(
        "--deepseek-base-url",
        default=os.environ.get("DEEPSEEK_BASE_URL", DEFAULT_BASE_URL),
    )
    parser.add_argument(
        "--deepseek-model",
        default=os.environ.get("DEEPSEEK_MODEL", DEFAULT_MODEL),
    )
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--max-instance-attempts", type=int, default=200)
    parser.add_argument(
        "--description-attempts",
        type=int,
        default=3,
        help="DeepSeek generation attempts per language and instance",
    )
    parser.add_argument(
        "--no-deepseek-critic",
        action="store_false",
        dest="use_critic",
        default=True,
        help=(
            "disable the extra OptMATH CRITICIZE_PROMPT consistency check "
            "for DeepSeek-generated descriptions"
        ),
    )
    parser.add_argument(
        "--synonyms-min",
        type=int,
        default=2,
        help="minimum number of synonym substitutions per question",
    )
    parser.add_argument(
        "--synonyms-max",
        type=int,
        default=4,
        help="maximum number of synonym substitutions per question",
    )
    parser.add_argument(
        "--preview-count",
        type=int,
        default=2,
        help="number of examples in each preview.md",
    )
    parser.add_argument(
        "--generator-params",
        default=None,
        help="JSON object passed to Generator(parameters=...)",
    )
    return parser.parse_args(argv)


def main(
    argv: list[str] | None = None,
    *,
    default_num: int = 100,
    default_seed: int = 20261215,
    default_write_mode: str = "overwrite",
) -> int:
    load_dotenv(PROJECT_ROOT / ".env")
    args = parse_args(
        argv,
        default_num=default_num,
        default_seed=default_seed,
        default_write_mode=default_write_mode,
    )
    if args.num < 1:
        raise SystemExit("--num must be >= 1")
    if args.write_mode not in {"overwrite", "append"}:
        raise SystemExit("--write-mode must be overwrite or append")
    if args.synonyms_min < 0 or args.synonyms_max < args.synonyms_min:
        raise SystemExit("Invalid synonym count range")
    if args.workers < 1:
        raise SystemExit("--workers must be >= 1")
    if args.description_attempts < 1:
        raise SystemExit("--description-attempts must be >= 1")

    generator_params = None
    if args.generator_params:
        try:
            generator_params = json.loads(args.generator_params)
        except json.JSONDecodeError as exc:
            raise SystemExit(f"Invalid --generator-params JSON: {exc}") from exc
        if not isinstance(generator_params, dict):
            raise SystemExit("--generator-params must be a JSON object")

    client = None
    api_key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if args.nl_mode in {"auto", "deepseek"} and api_key:
        client = DeepSeekClient(
            api_key=api_key,
            base_url=args.deepseek_base_url,
            model=args.deepseek_model,
        )

    if args.nl_mode == "deepseek" and client is None:
        raise SystemExit(
            "DEEPSEEK_API_KEY is not set; cannot use --nl-mode deepseek"
        )
    if args.nl_mode == "auto" and client is None:
        print(
            "DEEPSEEK_API_KEY is not set; using deterministic template "
            "descriptions (--nl-mode template behavior).",
            file=sys.stderr,
        )

    existing_records: dict[str, list[dict]] | None = None
    instance_start_index = 1
    if args.write_mode == "append":
        (
            existing_records,
            instance_start_index,
            existing_dataset_seeds,
        ) = _load_existing_dataset(args.output_dir)
        if (
            existing_records is not None
            and args.seed in existing_dataset_seeds
        ):
            raise SystemExit(
                f"--write-mode append with --seed {args.seed} would "
                "regenerate the same initial instances already present in "
                "the existing dataset. Use a different --seed, or use "
                "--write-mode overwrite."
            )

    print(
        "Configuration: "
        f"instances_per_language={args.num}, seed={args.seed}, "
        f"nl_mode={args.nl_mode}, write_mode={args.write_mode}"
    )
    if args.write_mode == "append":
        if existing_records is not None:
            print(
                f"Append mode: {len(existing_records['en'])} existing "
                "records per language; new instance/record IDs start at "
                f"{instance_start_index:04d}."
            )
        else:
            print(
                "Append mode: no existing EN/ZH dataset found; "
                "creating a new dataset."
            )
    print("1/3 Generating CP-SAT instances...")
    instances = generate_instances(
        count=args.num,
        seed=args.seed,
        generator_params=generator_params,
        max_attempts=args.max_instance_attempts,
        instance_start_index=instance_start_index,
    )

    print(
        "2/3 Generating bilingual natural-language descriptions "
        f"(mode={args.nl_mode}, workers={args.workers})..."
    )
    descriptions = generate_descriptions(
        instances,
        client=client,
        mode=args.nl_mode,
        max_attempts=args.description_attempts,
        workers=args.workers,
        use_critic=args.use_critic,
    )

    print("3/3 Applying synonym substitutions and writing records...")
    records_by_language = build_records(
        instances,
        descriptions,
        seed=args.seed,
        synonyms_min=args.synonyms_min,
        synonyms_max=args.synonyms_max,
        deepseek_model=client.model if client else None,
        record_start_index=instance_start_index,
    )
    write_outputs(
        records_by_language,
        output_dir=args.output_dir,
        seed=args.seed,
        nl_mode=args.nl_mode,
        synonyms_min=args.synonyms_min,
        synonyms_max=args.synonyms_max,
        preview_count=args.preview_count,
        write_mode=args.write_mode,
        existing_records_by_language=existing_records,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
