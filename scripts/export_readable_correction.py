#!/usr/bin/env python3
"""Export clean Markdown views of the fault-repair JSONL files."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT_DIR = Path(__file__).resolve().parent
for path in (ROOT, SCRIPT_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from export_readable import convert_math_for_markdown


LANGUAGES = ("en", "zh")
NL_HEADER = "Input - Natural Language Problem:"
CANDIDATE_HEADER = (
    "Input - Candidate (Faulty) Mathematical Model and Program:"
)
TARGET_HEADER = "Target - Corrected Mathematical Model and Program:"
ADVICE_HEADERS = ("## Repair Advice and Method:", "## 修复建议与方法：")


def load_records(path: Path) -> list[dict]:
    records = []
    with path.open("r", encoding="utf-8") as file:
        for line in file:
            if line.strip():
                records.append(json.loads(line))
    return records


def split_prompt(text: str, record_id: str) -> tuple[str, str]:
    if not text.startswith(NL_HEADER):
        raise ValueError(f"{record_id}: bad prompt header")
    candidate_index = text.find(CANDIDATE_HEADER)
    if candidate_index < 0:
        raise ValueError(f"{record_id}: missing candidate header")
    question = text[len(NL_HEADER) : candidate_index].strip()
    candidate = text[
        candidate_index + len(CANDIDATE_HEADER) :
    ].strip()
    return question, candidate


def split_completion(text: str, record_id: str) -> tuple[str, str, str]:
    if not text.startswith(TARGET_HEADER):
        raise ValueError(f"{record_id}: bad completion header")
    advice_positions = [
        (text.find(header), header)
        for header in ADVICE_HEADERS
        if text.find(header) >= 0
    ]
    if not advice_positions:
        raise ValueError(f"{record_id}: missing repair-advice header")
    advice_index, advice_header = min(advice_positions)
    corrected = text[len(TARGET_HEADER) : advice_index].strip()
    advice = text[advice_index + len(advice_header) :].strip()
    return corrected, advice, advice_header


def render_sample(record: dict) -> str:
    record_id = record["id"]
    metadata = record.get("metadata", {})
    language = metadata.get("language", "")
    question, candidate = split_prompt(record["prompt"], record_id)
    corrected, advice, _ = split_completion(
        record["completion"], record_id
    )
    fault_type = metadata.get("fault_type", "")
    fault_summary = metadata.get("fault_summary", "")
    candidate_status = metadata.get("candidate_program_status", "")
    candidate_objective = metadata.get("candidate_objective_value")
    objective_type = metadata.get("objective_type", "")
    correct_objective = metadata.get("correct_objective_value")
    advice_label = (
        "修复建议与方法" if language == "zh" else "Repair Advice and Method"
    )

    lines = [
        f"# {record_id}",
        "",
        (
            f"> {language} | {fault_type} | candidate={candidate_status} | "
            f"objective={objective_type}:{correct_objective} | "
            f"instance={metadata.get('instance_id', '')}"
        ),
        "",
        f"**{NL_HEADER}**",
        "",
        convert_math_for_markdown(question).strip(),
        "",
        f"**{CANDIDATE_HEADER}**",
        "",
        convert_math_for_markdown(candidate).strip(),
        "",
        f"**{TARGET_HEADER}**",
        "",
        convert_math_for_markdown(corrected).strip(),
        "",
        f"**{advice_label}:**",
        "",
        convert_math_for_markdown(advice).strip(),
        "",
        "---",
        "",
        "## 检查信息（非训练内容）",
        "",
        f"- **instance_id**: `{metadata.get('instance_id', '')}`",
        f"- **fault_type**: `{fault_type}`",
        f"- **fault_summary**: `{fault_summary}`",
        f"- **candidate_program_status**: `{candidate_status}`",
        f"- **candidate_objective_value**: `{candidate_objective}`",
        f"- **correct_objective_value**: `{correct_objective}`",
        f"- **source_record_id**: `{metadata.get('source_record_id', '')}`",
        "",
        "**fault_details：**",
        "",
        "```json",
        json.dumps(
            metadata.get("fault_details", {}),
            ensure_ascii=False,
            indent=2,
        ),
        "```",
        "",
    ]
    return "\n".join(lines)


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
        f"# FJSP CP-SAT 纠错可读数据索引（{language}）",
        "",
        f"- 来源 JSONL：`{source_path.as_posix()}`",
        f"- 记录数：{len(records)}",
        "- 完整合集：[all.md](all.md)",
        "- 单条样本目录：`samples/`",
        "- 可读版使用 `$...$` / `$$...$$` 数学语法；训练用 JSONL 保留原始 LaTeX 写法。",
        "",
        "| # | ID | instance_id | fault_type | candidate | objective | 样本文件 |",
        "|---:|---|---|---|---|---|---|",
    ]
    all_header = [
        f"# FJSP CP-SAT 纠错可读数据（{language}）",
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
        sample_text = render_sample(record)
        (samples_dir / f"{record_id}.md").write_text(
            sample_text, encoding="utf-8"
        )
        index_lines.append(
            f"| {number} | {record_id} | "
            f"{metadata.get('instance_id', '')} | "
            f"{metadata.get('fault_type', '')} | "
            f"{metadata.get('candidate_program_status', '')} | "
            f"{metadata.get('objective_type', '')}="
            f"{metadata.get('correct_objective_value', '')} | "
            f"[打开](samples/{record_id}.md) |"
        )
        toc.append(
            f"- [{record_id}](samples/{record_id}.md) — "
            f"{metadata.get('instance_id', '')}, "
            f"{metadata.get('fault_type', '')}"
        )
        sample_texts.extend([sample_text, ""])

    (language_dir / "index.md").write_text(
        "\n".join(index_lines), encoding="utf-8"
    )
    (language_dir / "all.md").write_text(
        "\n".join([*all_header, *toc, "", "---", "", *sample_texts]),
        encoding="utf-8",
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Export clean Markdown versions of correction JSONL files."
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=ROOT / "correction_data",
        help="directory containing en/ and zh/ correction files",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=ROOT / "readable_correction",
        help="directory for readable correction Markdown",
    )
    parser.add_argument(
        "--file-name",
        default="fjsp_correction_train.jsonl",
        help="input JSONL file name inside each language directory",
    )
    args = parser.parse_args()

    for language in LANGUAGES:
        source_path = args.data_dir / language / args.file_name
        if not source_path.exists():
            raise SystemExit(f"JSONL file not found: {source_path}")
        records = load_records(source_path)
        render_language(
            records, source_path, language, args.output_dir
        )
        print(
            f"Exported {len(records)} readable correction samples: "
            f"{args.output_dir / language}"
        )


if __name__ == "__main__":
    main()
