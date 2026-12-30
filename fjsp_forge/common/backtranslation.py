"""Optional OptMATH editing with bounded revisions and fail-closed fact checks."""

from __future__ import annotations

import random
from collections import Counter

from third_party.optmath.backtranslation_prompts import (
    CRITICIZE_PROMPT,
    GENERATE_PROMPT,
    REFINEMENT_PROMPT,
)

from ..fjsp.texts import (
    STYLE_COUNT,
    build_instance_data_text,
    build_mathematical_model,
    build_question_body,
    build_scenario,
    question_facts,
)
from .deepseek import DeepSeekClient, DeepSeekError
from .paraphrase import apply_synonym_replacement, normalize_terms


def _normalized(line: str, language: str) -> str:
    return normalize_terms(" ".join(line.split()), language)


def validate_question(text: str, instance: dict, language: str) -> tuple[bool, list[str]]:
    """Verify keyed facts, not bags of numbers or unverified free-form prose.

    The compact grammar allows different lead-ins, synonyms and ordering of
    self-contained facts. A machine, its two durations and its operation form
    one fact, as do a job's ordered route and dates. No unknown line is accepted.
    """
    if not isinstance(text, str) or not text.strip():
        return False, ["empty question"]
    raw_lines = text.splitlines()
    lines = [line.strip() for line in raw_lines if line.strip()]
    raw_table = [n for n, line in enumerate(raw_lines) if line.lstrip().startswith("|")]
    table = [n for n, line in enumerate(lines) if line.startswith("|")]
    if raw_table and len(raw_table) != raw_table[-1] - raw_table[0] + 1:
        return False, ["keep all table rows together"]
    try:
        style = 1 if table else 0
        facts = question_facts(instance, language, style)
        alternatives = {_normalized(line, language): key for key, line in facts.items()}
        # Only the introductions and core prose differ between non-table styles.
        for variant in range(STYLE_COUNT):
            if variant == style or (variant == 1) != bool(table):
                continue
            wording = question_facts(instance, language, variant)
            for key in ("scene", "rules"):
                alternatives[_normalized(wording[key], language)] = key
        found = Counter()
        unknown = []
        sequence = []
        for number, line in enumerate(lines, 1):
            key = alternatives.get(_normalized(line, language))
            if key is None:
                unknown.append(str(number))
            else:
                found[key] += 1
                sequence.append(key)
    except (KeyError, IndexError, ValueError, TypeError) as exc:
        return False, [f"invalid scheduling facts: {exc}"]
    issues = []
    if unknown:
        issues.append("unrecognized or altered lines: " + ", ".join(unknown[:8]))
    missing = [key for key in facts if not found[key]]
    if missing:
        issues.append("missing or incorrect facts: " + ", ".join(missing[:8]))
    repeated = [key for key, count in found.items() if count > 1]
    if repeated:
        issues.append("duplicate facts: " + ", ".join(repeated[:8]))
    if table and sequence[table[0]:table[0]+2] != ["table:head", "table:rule"]:
        issues.append("keep the table header and separator before its data")
    return not issues, issues


def _rules(instance: dict, language: str) -> str:
    guide = (
        "只输出简体中文题面，不要写答案或额外的输出要求。保留每行中完整的事实、标识符、数值及顺序关系。"
        "可变换独立事实行的顺序，可将‘机器’替换为‘设备’，‘工件’替换为‘加工对象’，‘释放时间’替换为‘就绪时间’。"
        "表格及其表头必须保持完整，不要添加或拆分行。以下是可调整的权威题面：" if language == "zh" else
        "Return only the English question, without an answer or output instructions. Preserve every complete "
        "fact line, identifier, value and precedence relationship. You may reorder independent lines, or replace "
        "eligible machines with candidate machines, jobs with workpieces, or release time with ready time. "
        "Keep a table and its header intact. Never add or split lines. Authoritative wording to edit:"
    )
    return guide + "\n\n" + build_question_body(instance, language)


def build_optmath_prompt(instance: dict, language: str) -> str:
    prompt = GENERATE_PROMPT.render(
        scenario=build_scenario(instance, language),
        mathematical_expression=build_mathematical_model(instance, language),
        lp_data=build_instance_data_text(instance, language), examples=[],
    )
    return prompt.rstrip() + "\n\n" + _rules(instance, language)


def _revision_prompt(instance: dict, language: str, candidate: str, issues: list[str]) -> str:
    prompt = REFINEMENT_PROMPT.render(
        criticism="\n".join(issues),
        mathematical_expression=build_mathematical_model(instance, language),
        lp_data=build_instance_data_text(instance, language),
        initial_description=candidate,
    )
    return prompt.rstrip() + "\n\n" + _rules(instance, language)


def criticize_question(instance: dict, language: str, question: str,
                       client: DeepSeekClient) -> tuple[bool, list[str]]:
    """Accept only the complete, exact OptMATH success marker."""
    prompt = CRITICIZE_PROMPT.render(lp_data=build_instance_data_text(instance, language),
                                    problem_description=question)
    reply = client.complete([{"role": "user", "content": prompt}], temperature=0.0, max_tokens=1024).strip()
    if reply == "Complete Instance":
        return True, []
    if reply.startswith("Incomplete Instance:"):
        return False, [reply[:1200]]
    return False, ["Incomplete Instance: no unambiguous critic approval. Recheck all facts."]


def _check(candidate: str, instance: dict, language: str, client: DeepSeekClient) -> tuple[bool, list[str]]:
    ok, issues = validate_question(candidate, instance, language)
    if not ok:
        return False, issues
    return criticize_question(instance, language, candidate, client)


def generate_question(
    instance: dict, language: str, client: DeepSeekClient | None = None,
    mode: str = "template", max_attempts: int = 3, use_critic: bool = True, *,
    seed: int = 0, synonyms: int = 0,
) -> tuple[str, str, str]:
    """Return (question, source, verification) without reading credentials.

    The budget counts drafts, including the first generation. Each rejected
    draft is revised from the last text and feedback, then checked anew. Once
    approved, a changed synonym variant must independently pass both gates.
    Auto mode may recover only with a newly built, validated offline template.
    """
    if mode not in ("template", "auto", "deepseek"):
        raise ValueError(f"Unsupported mode: {mode}")
    if type(max_attempts) is not int or max_attempts <= 0:
        raise ValueError("max_attempts must be a positive integer")
    if type(synonyms) is not int or synonyms < 0:
        raise ValueError("synonyms must be a nonnegative integer")
    if type(seed) is not int:
        raise ValueError("seed must be an integer")

    def substitute(text: str) -> str:
        if not synonyms:
            return text
        return apply_synonym_replacement(text, language, random.Random(seed), synonyms, synonyms)[0]

    def offline(source: str) -> tuple[str, str, str]:
        question = substitute(build_question_body(instance, language))
        ok, issues = validate_question(question, instance, language)
        if not ok:
            raise ValueError("Invalid template: " + "; ".join(issues))
        return question, source, "template"

    if mode == "template":
        return offline("template")
    if client is None or use_critic is not True:
        if mode == "deepseek":
            raise DeepSeekError("External editing requires an explicit client and critic")
        return offline("template-fallback")

    prompt = build_optmath_prompt(instance, language)
    final_variant = False
    for _ in range(max_attempts):
        try:
            raw = client.complete([{"role": "user", "content": prompt}], temperature=0.7, max_tokens=4096)
            candidate = raw.strip()
            ok, issues = _check(candidate, instance, language, client)
            if ok and not final_variant:
                edited = substitute(candidate)
                if edited != candidate:
                    final_variant = True
                    candidate = edited
                    ok, issues = _check(candidate, instance, language, client)
            if ok:
                return candidate, "deepseek", "deepseek-critic"
            prompt = _revision_prompt(instance, language, candidate, issues)
        except DeepSeekError:
            # Transport failure is not evidence against any scheduling condition.
            continue
    if mode == "deepseek":
        raise DeepSeekError(f"No approved {language} question after {max_attempts} attempts")
    return offline("template-fallback")
