"""Controlled random word substitutions that preserve the problem semantics.

The substitution dictionaries are deliberately limited to domain-preserving
synonyms (for example ``jobs``/``orders``, ``machines``/``workstations``,
``工件``/``加工对象``). Identifiers, machine IDs, numbers, and technical
keywords that affect the model are never part of the dictionaries.
"""

from __future__ import annotations

import random
import re


ENGLISH_ENTRIES: list[tuple[str, list[str]]] = [
    (r"\beligible\s+machines\b", ["candidate machines", "allowed machines"]),
    (r"\beligible\s+machine\b", ["candidate machine", "allowed machine"]),
    (r"\bprocessing\s+times\b", ["processing durations", "operation durations"]),
    (r"\bprocessing\s+time\b", ["processing duration", "operation duration"]),
    (r"\brelease\s+times\b", ["ready times"]),
    (r"\brelease\s+time\b", ["ready time"]),
    (r"\bshared\s+fixtures\b", ["common fixtures"]),
    (r"\bshared\s+fixture\b", ["common fixture"]),
    (r"\boperations\s+cannot\s+be\s+interrupted\b", ["operations cannot be paused"]),
    (r"\bgiven\s+order\b", ["specified order"]),
    (r"\bjobs\b", ["workpieces", "work items"]),
    (r"\bjob\b(?!\s+shop\b)", ["workpiece", "work item"]),
    (r"\boperations\b", ["tasks"]),
    (r"\boperation\b", ["task"]),
    (r"\bmachines\b", ["workstations", "machine tools"]),
    (r"\bmachine\b", ["workstation"]),
    (r"\bobjective\b", ["goal"]),
]

CHINESE_ENTRIES: list[tuple[str, list[str]]] = [
    (r"可选机器", ["候选机器"]),
    (r"加工时间", ["加工时长"]),
    (r"释放时间", ["可开始时间"]),
    (r"共享夹具", ["共用夹具"]),
    (r"最大完工时间", ["最长完工时间"]),
    (r"停机时间", ["不可用时间"]),
    (r"不能被中断", ["不可中断"]),
    (r"给定顺序", ["指定顺序"]),
    (r"工件", ["加工对象"]),
    (r"工序", ["加工步骤"]),
    (r"机器", ["设备"]),
    (r"调度", ["排程"]),
    (r"约束", ["限制"]),
]


def _build_pattern(entries: list[tuple[str, list[str]]]):
    group_to_entries: list[tuple[str, list[str]]] = []
    parts = []
    for index, (pattern, synonyms) in enumerate(entries):
        group_name = f"g{index}"
        if pattern.startswith(r"\b"):
            parts.append(f"(?P<{group_name}>{pattern})")
        else:
            parts.append(f"(?P<{group_name}>{pattern})")
        group_to_entries.append((group_name, synonyms))
    combined = re.compile("|".join(parts), re.IGNORECASE)
    return combined, dict(group_to_entries)


ENGLISH_PATTERN, ENGLISH_SYNONYMS = _build_pattern(ENGLISH_ENTRIES)
CHINESE_PATTERN, CHINESE_SYNONYMS = _build_pattern(CHINESE_ENTRIES)


def _match_case(original: str, replacement: str, language: str) -> str:
    if language != "en" or not replacement:
        return replacement
    if original[0].isupper() and replacement[0].islower():
        return replacement[0].upper() + replacement[1:]
    return replacement


def apply_synonym_replacement(
    text: str,
    language: str,
    rng: random.Random,
    count_min: int = 2,
    count_max: int = 4,
) -> tuple[str, list[dict[str, str]]]:
    """Return (modified_text, replacements).

    ``count_min`` and ``count_max`` bound the number of randomly selected,
    non-overlapping substitutions. All numbers, identifiers, and punctuation
    remain untouched because they are not in the substitution dictionaries.
    """
    if count_min < 0 or count_max < count_min:
        raise ValueError("Invalid synonym replacement count range")
    if count_max == 0:
        return text, []

    if language == "en":
        pattern, synonym_map = ENGLISH_PATTERN, ENGLISH_SYNONYMS
    elif language == "zh":
        pattern, synonym_map = CHINESE_PATTERN, CHINESE_SYNONYMS
    else:
        raise ValueError(f"Unsupported language: {language}")

    matches = list(pattern.finditer(text))
    if not matches:
        return text, []

    upper = min(count_max, len(matches))
    lower = min(count_min, upper)
    count = rng.randint(lower, upper)

    # Prefer one occurrence per distinct term so the substitutions are
    # varied rather than repeating the same phrase many times.
    by_group: dict[str, list[re.Match[str]]] = {}
    for match in matches:
        if match.lastgroup is not None:
            by_group.setdefault(match.lastgroup, []).append(match)
    groups = list(by_group)
    rng.shuffle(groups)
    selected: list[re.Match[str]] = []
    for group_name in groups:
        if len(selected) >= count:
            break
        selected.append(rng.choice(by_group[group_name]))
    if len(selected) < count:
        selected_ids = {id(match) for match in selected}
        remaining = [m for m in matches if id(m) not in selected_ids]
        selected.extend(
            rng.sample(remaining, count - len(selected))
        )
    selected = sorted(
        selected, key=lambda match: match.start(), reverse=True
    )

    replacements: list[dict[str, str]] = []
    modified = text
    for match in selected:
        group_name = match.lastgroup
        if group_name is None:
            continue
        synonyms = synonym_map[group_name]
        original = match.group(0)
        replacement = _match_case(
            original, rng.choice(synonyms), language
        )
        modified = (
            modified[: match.start()]
            + replacement
            + modified[match.end() :]
        )
        replacements.append({"from": original, "to": replacement})

    replacements.reverse()
    return modified, replacements
