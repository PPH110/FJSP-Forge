#!/usr/bin/env python3
"""Export clean, human-readable Markdown views of the training JSONL files.

The JSONL datasets under ``data/`` remain the authoritative training inputs.
This script only produces Markdown copies under ``readable/`` for inspection.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
INPUT_HEADER = "Input - Natural Language Problem:"
TARGET_HEADER = "Target - Mathematical Model and Program:"
LANGUAGES = ("en", "zh")


def strip_header(text: str, header: str, record_id: str) -> str:
    if not text.startswith(header):
        raise ValueError(f"{record_id}: missing header {header!r}")
    return text[len(header) :].lstrip("\n")


def convert_math_for_markdown(text: str) -> str:
    r"""Convert \(...\) and display \[...\] delimiters for common Markdown viewers.

    Fenced code blocks are left untouched. The JSONL training data is not
    modified; this conversion is only for the human-readable copies.
    """
    output = []
    in_code = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("```"):
            in_code = not in_code
            output.append(line)
            continue
        if in_code:
            output.append(line)
            continue
        if stripped == r"\[":
            output.append(line.replace(r"\[", "$$", 1))
            continue
        if stripped == r"\]":
            output.append(line.replace(r"\]", "$$", 1))
            continue
        output.append(line.replace(r"\(", "$").replace(r"\)", "$"))
    return "\n".join(output)


def render_sample(record: dict) -> str:
    record_id = record["id"]
    metadata = record.get("metadata", {})
    question = convert_math_for_markdown(
        strip_header(record["prompt"], INPUT_HEADER, record_id)
    )
    target = convert_math_for_markdown(
        strip_header(record["completion"], TARGET_HEADER, record_id)
    )
    paraphrase = metadata.get("paraphrase", {})
    replacements = paraphrase.get("replacements", [])
    canonical = paraphrase.get("canonical_question", "")

    objective_type = metadata.get("objective_type", "makespan")
    optimal_objective = metadata.get(
        "optimal_objective", metadata.get("optimal_makespan")
    )
    source_parts = [
        str(metadata.get("language", "")),
        str(metadata.get("variant", "")),
        f"objective={objective_type}:{optimal_objective}",
        f"makespan={metadata.get('optimal_makespan', '')}",
        f"nl_source={metadata.get('nl_source', '')}",
        f"nl_validation={metadata.get('nl_validation', '')}",
        f"synonyms={paraphrase.get('count', 0)}",
    ]
    lines = [
        f"# {record_id}",
        "",
        "> " + " | ".join(part for part in source_parts if part != ""),
        "",
        f"**{INPUT_HEADER}**",
        "",
        question.strip(),
        "",
        f"**{TARGET_HEADER}**",
        "",
        target.strip(),
        "",
        "---",
        "",
        "## 检查信息（非训练内容）",
        "",
    ]
    style = metadata.get("question_style", {})
    style_text = (
        f"en={style.get('en')}, zh={style.get('zh')}" if style else None
    )
    features = metadata.get("features", [])
    features_text = ", ".join(features) if features else None
    fixture_capacities = metadata.get("fixture_capacities", {})
    fixture_capacities_text = (
        ", ".join(
            f"{fixture}={capacity}"
            for fixture, capacity in fixture_capacities.items()
        )
        if fixture_capacities
        else None
    )
    details_fields = [
        ("instance_id", metadata.get("instance_id")),
        ("language", metadata.get("language")),
        ("question_style", style_text),
        ("variant", metadata.get("variant")),
        ("features", features_text),
        ("objective_type", objective_type),
        ("optimal_objective", optimal_objective),
        ("optimal_makespan", metadata.get("optimal_makespan")),
        ("nl_source", metadata.get("nl_source")),
        ("nl_validation", metadata.get("nl_validation")),
        ("deepseek_model", metadata.get("deepseek_model")),
        ("solver_time_limit_seconds", metadata.get("solver_time_limit_seconds")),
        ("num_jobs", metadata.get("num_jobs")),
        ("num_machines", metadata.get("num_machines")),
        ("num_operations", metadata.get("num_operations")),
        ("num_fixtures", metadata.get("num_fixtures")),
        ("fixture_capacities", fixture_capacities_text),
        ("num_downtime_windows", metadata.get("num_downtime_windows")),
        (
            "num_shift_calendar_windows",
            metadata.get("num_shift_calendar_windows"),
        ),
    ]
    for key, value in details_fields:
        if value is not None:
            lines.append(f"- **{key}**: `{value}`")
    lines.append("")
    lines.append("**同义替换记录：**")
    lines.append("")
    if replacements:
        for replacement in replacements:
            lines.append(
                f"- `{replacement.get('from', '')}` → "
                f"`{replacement.get('to', '')}`"
            )
    else:
        lines.append("- 无")
    lines.append("")
    if canonical:
        lines.extend(
            [
                "**替换前的原始题面：**",
                "",
                convert_math_for_markdown(canonical).strip(),
                "",
            ]
        )
    lines.append("")
    return "\n".join(lines)


def load_records(path: Path) -> list[dict]:
    records = []
    with path.open("r", encoding="utf-8") as file:
        for line in file:
            if line.strip():
                records.append(json.loads(line))
    return records


def render_language(
    records: list[dict],
    source_path: Path,
    language: str,
    output_dir: Path,
) -> None:
    language_dir = output_dir / language
    samples_dir = language_dir / "samples"
    samples_dir.mkdir(parents=True, exist_ok=True)
    for old_sample in samples_dir.glob("*.md"):
        old_sample.unlink()

    index_lines = [
        f"# FJSP CP-SAT 可读训练数据索引（{language}）",
        "",
        f"- 来源 JSONL：`{source_path.as_posix()}`",
        f"- 记录数：{len(records)}",
        "- 完整合集：[all.md](all.md)",
        "- 单条样本目录：`samples/`",
        "- 可读版使用 `$...$` / `$$...$$` 数学语法；训练用 JSONL 保留原始 LaTeX 写法。",
        "",
        "| # | ID | variant | objective | nl_source | validation | synonyms | 样本文件 |",
        "|---:|---|---|---:|---|---|---:|---|",
    ]

    all_header = [
        f"# FJSP CP-SAT 可读训练数据（{language}）",
        "",
        f"- 来源 JSONL：`{source_path.as_posix()}`",
        f"- 记录数：{len(records)}",
        "- 单条样本：`samples/`",
        "- 索引：[index.md](index.md)",
        "- 可读版使用 `$...$` / `$$...$$` 数学语法；训练用 JSONL 保留原始 LaTeX 写法。",
        "",
        "## 目录",
        "",
    ]
    toc = []
    sample_texts = []

    for number, record in enumerate(records, start=1):
        record_id = record["id"]
        metadata = record.get("metadata", {})
        paraphrase = metadata.get("paraphrase", {})
        sample_text = render_sample(record)
        (samples_dir / f"{record_id}.md").write_text(
            sample_text, encoding="utf-8"
        )
        index_lines.append(
            f"| {number} | {record_id} | {metadata.get('variant', '')} | "
            f"{metadata.get('objective_type', 'makespan')}="
            f"{metadata.get('optimal_objective', metadata.get('optimal_makespan', ''))} | "
            f"{metadata.get('nl_source', '')} | "
            f"{metadata.get('nl_validation', '')} | "
            f"{paraphrase.get('count', 0)} | "
            f"[打开](samples/{record_id}.md) |"
        )
        toc.append(
            f"- [{record_id}](samples/{record_id}.md) — "
            f"{metadata.get('variant', '')}, "
            f"{metadata.get('objective_type', 'makespan')}="
            f"{metadata.get('optimal_objective', metadata.get('optimal_makespan', ''))}"
        )
        sample_texts.extend([sample_text, ""])

    (language_dir / "index.md").write_text(
        "\n".join(index_lines), encoding="utf-8"
    )
    all_parts = [*all_header, *toc, "", "---", "", *sample_texts]
    (language_dir / "all.md").write_text(
        "\n".join(all_parts), encoding="utf-8"
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Export clean Markdown versions of FJSP JSONL datasets."
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=ROOT / "data",
        help="directory containing en/ and zh/ JSONL datasets",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=ROOT / "readable",
        help="directory for readable Markdown output",
    )
    args = parser.parse_args()

    output_dir = args.output_dir
    for language in LANGUAGES:
        source_path = args.data_dir / language / "fjsp_cpsat_train.jsonl"
        if not source_path.exists():
            raise SystemExit(f"JSONL file not found: {source_path}")
        records = load_records(source_path)
        render_language(records, source_path, language, output_dir)
        print(f"Exported {len(records)} readable samples: {output_dir / language}")


if __name__ == "__main__":
    main()
