"""OptMATH-style backtranslation to natural language, with a template fallback.

The prompt template itself is the upstream OptMATH GENERATE_PROMPT
(Apache-2.0), used unchanged for the base request. This module adds language
control, validation, and retry/fallback logic for the CP-SAT FJSP generator.
"""

from __future__ import annotations

import re
from typing import Any

from third_party.optmath.backtranslation_prompts import (
    CRITICIZE_PROMPT,
    GENERATE_PROMPT,
)

from .deepseek import DeepSeekClient, DeepSeekError
from .texts import (
    build_instance_data_text,
    build_mathematical_model,
    build_question_body,
    build_scenario,
)


CJK_RE = re.compile(r"[\u4e00-\u9fff]")

def _is_tardiness(instance: dict) -> bool:
    return instance.get("objective") == "total_tardiness"


def _objective_phrase(instance: dict, language: str) -> str:
    if _is_tardiness(instance):
        if language == "zh":
            return (
                "目标：最小化总拖期；每道工件的拖期等于其最后一道工序的"
                "完工时间超过到期时间的部分，总拖期为所有工件拖期之和"
            )
        return (
            "the objective of minimizing total tardiness, where each job's "
            "tardiness is the positive part of the completion time of its last "
            "operation minus its due date, and total tardiness is the sum over "
            "all jobs"
        )
    if language == "zh":
        return "目标：最小化最大完工时间（makespan）"
    return "the objective of minimizing the makespan (the completion time of the last operation)"


def _instructions(instance: dict, language: str) -> str:
    objective_phrase = _objective_phrase(instance, language)
    if language == "zh":
        return (
            "请用简体中文输出最终的问题描述。使用纯文本段落；工件和工序数据"
            "可以用简单列表。不要输出数学公式、代码块、Markdown 标题或额外"
            "解释。所有标识符（例如 J1、J1-O1、M1、F1）和数字必须原样保留。"
            "描述必须包含所有工件、工序、机器、夹具及其容量、释放时间、"
            "每台可选机器对应的准备时间和加工时间、设备可用日历/停机时间窗、"
            "班次日历中的不可用时段、所有到期时间（如有），以及"
            + objective_phrase
            + "。"
        )
    return (
        "Write the final description in English. Use plain-text paragraphs; "
        "simple bullet lists are allowed for the job and operation data. Do "
        "not include mathematical formulas, code fences, Markdown headings, or "
        "commentary. Preserve every identifier (for example J1, J1-O1, M1, "
        "F1) and every number exactly as given. Include all jobs, operations, "
        "machines, fixtures and their capacities, release times, the setup "
        "time and processing time for every eligible machine, machine "
        "availability calendars / downtime windows, shift-calendar breaks, "
        "all due dates when present, and "
        + objective_phrase
        + "."
    )


def _required_identifiers(instance: dict) -> list[str]:
    identifiers = set(instance["machines"]) | set(instance["fixtures"])
    for job in instance["jobs"]:
        identifiers.add(job["name"])
        for operation in job["operations"]:
            identifiers.add(operation["name"])
            identifiers.update(operation["eligible"].keys())
            if operation["fixture"] is not None:
                identifiers.add(operation["fixture"])
    return sorted(identifiers)


def _required_numbers(instance: dict) -> set[str]:
    numbers: set[int] = set()
    for job in instance["jobs"]:
        if job["release"] > 0:
            numbers.add(job["release"])
        if job.get("due") is not None:
            numbers.add(int(job["due"]))
        for operation in job["operations"]:
            numbers.update(operation["eligible"].values())
            numbers.update(
                setup_time
                for setup_time in operation.get("setup", {}).values()
                if setup_time > 0
            )
    for capacity in instance.get("fixture_capacities", {}).values():
        if int(capacity) > 1:
            numbers.add(int(capacity))
    for windows in instance.get("downtimes", {}).values():
        for start, end in windows:
            numbers.update((start, end))
    for start, end in instance.get("shift_calendar", []):
        numbers.update((start, end))
    return {str(number) for number in numbers}


def _mask_identifiers(text: str, identifiers: list[str]) -> str:
    masked = text
    for identifier in sorted(identifiers, key=len, reverse=True):
        masked = re.sub(
            rf"(?<![A-Za-z0-9]){re.escape(identifier)}(?![A-Za-z0-9])",
            " ",
            masked,
        )
    # Also ignore identifiers that the generator might not have listed.
    masked = re.sub(r"\b(?:J|M|F)\d+(?:-O\d+)?\b", " ", masked)
    return masked


def _number_present(text: str, number: str) -> bool:
    return re.search(rf"(?<!\d){re.escape(number)}(?!\d)", text) is not None


def validate_question(
    text: str, instance: dict, language: str
) -> tuple[bool, list[str]]:
    issues: list[str] = []
    identifiers = _required_identifiers(instance)
    for identifier in identifiers:
        if identifier not in text:
            issues.append(f"missing identifier {identifier}")

    masked = _mask_identifiers(text, identifiers)
    for number in sorted(_required_numbers(instance), key=int):
        if not _number_present(masked, number):
            issues.append(f"missing number {number}")

    lowered = text.lower()
    if instance.get("fixtures") and not (
        "fixture" in lowered or "jig" in lowered or "夹具" in text
    ):
        issues.append("missing fixture constraint")
    if any(
        setup_time > 0
        for job in instance["jobs"]
        for operation in job["operations"]
        for setup_time in operation.get("setup", {}).values()
    ) and not (
        "setup" in lowered
        or "changeover" in lowered
        or "准备" in text
        or "换型" in text
        or "调试" in text
    ):
        issues.append("missing setup-time information")
    if instance.get("downtimes") and not (
        "downtime" in lowered
        or "unavailable" in lowered
        or "not available" in lowered
        or "availability" in lowered
        or "out of service" in lowered
        or "停机" in text
        or "不可用" in text
        or "可用" in text
    ):
        issues.append("missing downtime constraint")
    if instance.get("shift_calendar") and not (
        "shift" in lowered
        or "班次" in text
        or "班次间隔" in text
    ):
        issues.append("missing shift-calendar information")
    if any(job["release"] > 0 for job in instance["jobs"]) and not (
        "release" in lowered
        or "ready time" in lowered
        or "释放" in text
        or "可开始" in text
    ):
        issues.append("missing release-time information")
    tardiness = _is_tardiness(instance)
    if tardiness:
        if not (
            "tardiness" in lowered
            or "拖期" in text
            or "延误" in text
            or "延迟" in text
        ):
            issues.append("missing tardiness objective")
        if not (
            "due date" in lowered
            or "due dates" in lowered
            or "due" in lowered
            or "到期" in text
            or "交货期" in text
            or "截止" in text
        ):
            issues.append("missing due-date information")
    else:
        if not (
            "makespan" in lowered
            or "最大完工时间" in text
            or "完工时间" in text
        ):
            issues.append("missing makespan objective")

    cjk_count = len(CJK_RE.findall(text))
    if language == "zh":
        if cjk_count < 80:
            issues.append("description does not look like Chinese")
    else:
        if cjk_count > 30:
            issues.append("description does not look like English")
        if len(text.split()) < 50:
            issues.append("description is too short")

    if len(text.strip()) < 200:
        issues.append("description is too short")
    return not issues, issues


def clean_description(text: str) -> str:
    result = text.strip()
    fenced = re.match(r"^```(?:[a-zA-Z]+)?\s*(.*?)\s*```$", result, re.DOTALL)
    if fenced:
        result = fenced.group(1).strip()
    result = re.sub(
        r"^\s*(?:Problem Description|问题描述)\s*[:：]\s*",
        "",
        result,
        flags=re.IGNORECASE,
    )
    result = re.sub(r"\n{3,}", "\n\n", result)
    return result.strip()


def criticize_question(
    instance: dict,
    language: str,
    question: str,
    client: DeepSeekClient,
) -> tuple[bool, list[str]]:
    """Ask DeepSeek, with OptMATH's CRITICIZE_PROMPT, whether the description
    matches the instance data. Return (accepted, issues)."""
    prompt = CRITICIZE_PROMPT.render(
        lp_data=build_instance_data_text(instance, language),
        problem_description=question,
    )
    response = client.complete(
        [{"role": "user", "content": prompt}],
        temperature=0.0,
        max_tokens=1024,
    )
    normalized = response.strip()
    lowered = normalized.lower()
    if "incomplete instance" in lowered:
        return False, [normalized[:1200]]
    if "complete instance" in lowered:
        return True, []
    return False, [
        "CRITICIZE_PROMPT returned an unrecognised response: "
        + normalized[:600]
    ]


def build_optmath_prompt(
    instance: dict,
    language: str,
    feedback: list[str] | None = None,
) -> str:
    rendered = GENERATE_PROMPT.render(
        scenario=build_scenario(instance, language),
        mathematical_expression=build_mathematical_model(instance),
        lp_data=build_instance_data_text(instance, language),
        examples=[],
    )
    instructions = _instructions(instance, language)
    rendered = rendered.rstrip() + "\n\n" + instructions
    if feedback:
        if language == "zh":
            rendered += (
                "\n\n上一次回答缺少或不符合以下要求，请修正：\n- "
                + "\n- ".join(feedback[:12])
            )
        else:
            rendered += (
                "\n\nThe previous attempt missed or violated the following "
                "requirements. Fix them:\n- " + "\n- ".join(feedback[:12])
            )
    return rendered


def generate_question(
    instance: dict,
    language: str,
    client: DeepSeekClient | None,
    mode: str = "auto",
    max_attempts: int = 3,
    use_critic: bool = True,
) -> tuple[str, str, str]:
    """Return (question_body, source, validation).

    ``mode`` can be ``template``, ``auto``, or ``deepseek``.
    In ``deepseek`` mode a missing client or exhausted retries is an error.
    In ``auto`` mode failures fall back to the deterministic template.
    When DeepSeek is used, ``use_critic`` enables a second OptMATH
    CRITICIZE_PROMPT call to check that the description matches the data.
    """
    if mode not in {"template", "auto", "deepseek"}:
        raise ValueError(f"Unsupported NL mode: {mode}")

    template_text = build_question_body(instance, language)
    if mode == "template":
        return template_text, "template", "template"
    if client is None:
        if mode == "deepseek":
            raise DeepSeekError("DEEPSEEK_API_KEY is required for --nl-mode deepseek")
        return template_text, "template", "template"

    feedback: list[str] | None = None
    last_error: Exception | None = None
    for _ in range(max_attempts):
        prompt = build_optmath_prompt(instance, language, feedback)
        try:
            raw = client.complete(
                [{"role": "user", "content": prompt}],
                temperature=0.7,
                max_tokens=4096,
            )
        except DeepSeekError as exc:
            last_error = exc
            continue
        candidate = clean_description(raw)
        ok, issues = validate_question(candidate, instance, language)
        if ok:
            if use_critic:
                try:
                    critic_ok, critic_issues = criticize_question(
                        instance, language, candidate, client
                    )
                except DeepSeekError as exc:
                    last_error = exc
                    continue
                if critic_ok:
                    return candidate, "deepseek", "deepseek-critic"
                feedback = critic_issues
                continue
            return candidate, "deepseek", "token-validation"
        feedback = issues

    if mode == "deepseek":
        details = []
        if last_error:
            details.append(str(last_error))
        if feedback:
            details.append("last validation issues: " + "; ".join(feedback[:3]))
        detail = (": " + " | ".join(details)) if details else ""
        raise DeepSeekError(
            f"DeepSeek did not produce a valid description{detail}"
        )
    return template_text, "template-fallback", "template"
