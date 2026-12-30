"""Small, reversible substitutions for controlled bilingual scheduling prose."""

from __future__ import annotations

import random
import re


# No number, constraint direction, unit or identifier appears in these rules.
_TERMS = {
    "en": {
        "eligible machines": ("candidate machines", "allowed machines"),
        "eligible machine": ("candidate machine", "allowed machine"),
        "processing time": ("processing duration",),
        "release time": ("ready time",),
        "due date": ("due time",),
        "operations": ("tasks",),
        "an operation": ("a task",),
        "operation": ("task",),
        "jobs": ("workpieces",),
        "machines": ("workstations",),
        "machine": ("workstation",),
        "objective": ("goal",),
        "without interruption": ("without a pause",),
    },
    "zh": {
        "可选机器": ("候选机器",),
        "加工时间": ("加工时长",),
        "准备时间": ("准备时长",),
        "释放时间": ("就绪时间",),
        "最大完工时间": ("最晚完工时间",),
        "停机时间": ("停机时段",),
        "不可中断": ("不能被中断",),
        "工件": ("加工对象",),
        "工序": ("加工步骤",),
        "机器": ("设备",),
        "目标": ("优化目标",),
    },
}


def _pattern(terms: dict, language: str) -> re.Pattern:
    group = "|".join(re.escape(t) for t in sorted(terms, key=len, reverse=True))
    if language == "en":
        return re.compile(r"\b(?:" + group + r")\b", re.IGNORECASE)
    return re.compile(group)


_REVERSE = {lang: {alt: term for term, variants in terms.items() for alt in variants}
            for lang, terms in _TERMS.items()}
_SOURCES = {lang: _pattern(terms, lang) for lang, terms in _TERMS.items()}
_TARGETS = {lang: _pattern(terms, lang) for lang, terms in _REVERSE.items()}


def _case(text: str, replacement: str) -> str:
    return replacement[0].upper() + replacement[1:] if text[0].isupper() else replacement


def normalize_terms(text: str, language: str) -> str:
    """Normalize known variants only; never fold identifier case or remove numbers."""
    if language not in _TERMS:
        raise ValueError(f"Unsupported language: {language}")
    reverse = _REVERSE[language]
    return _TARGETS[language].sub(lambda m: _case(m[0], reverse[m[0].lower()]), text)


def apply_synonym_replacement(
    text: str, language: str, rng: random.Random, count_min: int = 2, count_max: int = 4,
) -> tuple[str, list[dict[str, str]]]:
    """Substitute a reproducible sample of non-overlapping vocabulary spans."""
    if language not in _TERMS:
        raise ValueError(f"Unsupported language: {language}")
    if type(count_min) is not int or type(count_max) is not int or not 0 <= count_min <= count_max:
        raise ValueError("Invalid synonym replacement count range")
    if not count_max:
        return text, []
    # First restore terms already substituted by the editor, avoiding nested variants.
    text = normalize_terms(text, language)
    spans = list(_SOURCES[language].finditer(text))
    count = min(len(spans), rng.randint(count_min, count_max))
    selected = sorted(rng.sample(spans, count), key=lambda span: span.start())
    edits, parts, cursor = [], [], 0
    for span in selected:
        original = span[0]
        replacement = _case(original, rng.choice(_TERMS[language][original.lower()]))
        edits.append({"from": original, "to": replacement})
        parts.extend((text[cursor:span.start()], replacement))
        cursor = span.end()
    parts.append(text[cursor:])
    return "".join(parts), edits
