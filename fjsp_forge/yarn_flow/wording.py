"""Controlled bilingual wording and clarification for the seven-machine line."""
from __future__ import annotations

from collections import Counter
import json
import random

from third_party.optmath.backtranslation_prompts import CRITICIZE_PROMPT
from ..common.deepseek import DeepSeekClient, DeepSeekError
from .schema import STAGES, STAGE_LABELS
from .texts import flow_prompt, physical_ir


_TERMS = {
    "zh": (("最大吞吐率", "吞吐率上限"), ("转运时间", "转运耗时"), ("时间槽", "时间格"),
           ("全车间休息时段", "全线休息区间"), ("软交期", "期望交付时刻"), ("启动门槛", "启动阈值")),
    "en": (("maximum throughput", "throughput ceiling"), ("kg/hour", "kg/h"),
           ("Shop-wide breaks", "Line-wide breaks"), ("Material transfer from", "Yarn transport from"),
           ("in transit on this edge", "travelling on this connection"), ("raw lot", "raw batch")),
}
STYLE_COUNT = 4


def _variants(instance: dict, language: str) -> list[list[str]]:
    """Key each variant to its original line; a rate or edge never loses its owner."""
    original = [line for line in flow_prompt(instance, language).splitlines() if line.strip()]
    choices = [[line] for line in original]
    q = instance["lot"]["quantity_kg"]
    if language == "zh":
        choices[0].extend([
            f"生产单：{q} kg 可分割纱线。连续加工路线：1→2，随后沿 3-1→4-1 和 3-2→4-2 两路并行加工，最终送设备5合并加工。",
            f"车间要做 {q} kg 纱线，按可分割的连续物料流生产。先过设备1和2，再分两路走设备3-1、4-1和设备3-2、4-2，最后在设备5汇合加工。",
            f"这批纱线共 {q} kg，按连续、可分割的物料流处理。主线为设备1→设备2，后接两条支线（3-1→4-1；3-2→4-2），设备5合并两路产出并加工成品。",
        ])
    else:
        choices[0].extend([
            f"Production order: {q} kg of divisible yarn. Continuous flow: 1→2, parallel routes 3-1→4-1 and 3-2→4-2, followed by merging and processing at machine 5.",
            f"We have {q} kg of yarn to run as a continuous, divisible stream. Feed machines 1 and 2 in order, split between 3-1→4-1 and 3-2→4-2, then combine and finish on machine 5.",
            f"Line plan for {q} kg of divisible yarn: run the continuous stream through 1→2, then two branches (3-1→4-1 and 3-2→4-2) before merging and finishing at machine 5.",
        ])
    for s in STAGES:
        name, rate = STAGE_LABELS[s][language], instance["stages"][s]["rate_kg_per_hour"]
        canonical = (f"- {name} 的最大吞吐率为 {rate} kg/小时。" if language == "zh" else
                     f"- {name} has a maximum throughput of {rate} kg/hour.")
        variants = choices[original.index(canonical)]
        if language == "zh":
            variants.extend([f"{name}：最多 {rate} kg/小时。", f"{name}每小时最多处理 {rate} kg。",
                             f"{name} | 最大吞吐率：{rate} kg/h"])
        else:
            variants.extend([f"{name}: up to {rate} kg/hour.", f"{name} can process at most {rate} kg per hour.",
                             f"{name} | maximum throughput: {rate} kg/h"])
    for edge in instance["edges"]:
        source = STAGE_LABELS[edge["source"]][language]
        target = STAGE_LABELS[edge["target"]][language]
        delay, cap = edge["transfer_delay_minutes"], edge["transit_capacity_kg"]
        rate = edge.get("transport_rate_kg_per_hour")
        if language == "zh":
            prefix = f"从{source}到{target}的物料转运时间"
            limit = "" if rate is None else f" 发料上限 {rate} kg/h。"
            variants = [f"{source}→{target}：时延 {delay} 分钟（向上取整槽），在途最多 {cap} kg。" + limit,
                        f"{source}送往{target}要 {delay} 分钟，按整槽向上取整，路上的物料不能超过 {cap} kg。" + limit,
                        f"{source}→{target} | 转运时间 {delay} min（向上取整槽） | 在途上限 {cap} kg。" + limit]
        else:
            prefix = f"Material transfer from {source} to {target} takes"
            limit = "" if rate is None else f" Dispatch cap: {rate} kg/h."
            variants = [f"{source}→{target}: {delay} min (round up to slots); at most {cap} kg in transit." + limit,
                        f"Allow {delay} minutes from {source} to {target}, rounded up to whole slots. Keep transit stock within {cap} kg." + limit,
                        f"{source}→{target} | delay {delay} min (round up to slots) | transit cap {cap} kg." + limit]
        index = next(i for i, line in enumerate(original) if line.startswith(prefix))
        choices[index].extend(variants)
    return choices


def _offline(instance, language, seed):
    rng = random.Random(seed)
    style = rng.randrange(STYLE_COUNT)
    if not style:
        return flow_prompt(instance, language)
    variants = _variants(instance, language)
    # Move complete data rows, never isolated quantities or edge limits.
    entries = [row[style] for row in variants[1:] if len(row) > 1]
    others = [row[0] for row in variants[1:] if len(row) == 1]
    if style == 2:
        rng.shuffle(entries)
    position = (0, 2, len(others))[style - 1]
    return "\n".join([variants[0][style], *others[:position], *entries, *others[position:]])


def _normalize(line, language):
    for term, synonym in _TERMS[language]:
        # A short unit alias must not replace the prefix of the long unit.
        if synonym == "kg/h":
            line = line.replace(term, synonym)
        else:
            line = line.replace(synonym, term)
    return " ".join(line.split())


def validate_question(text: str, instance: dict, language: str) -> tuple[bool, list[str]]:
    """Accept one occurrence of each complete fact, including its owner and units."""
    if not isinstance(text, str) or not text.strip():
        return False, ["empty question"]
    try:
        variants = _variants(instance, language)
        lookup = {_normalize(line, language): i for i, alternatives in enumerate(variants) for line in alternatives}
        seen = Counter(lookup.get(_normalize(line, language)) for line in text.splitlines() if line.strip())
    except (ValueError, TypeError, KeyError) as exc:
        return False, [f"invalid production input: {exc}"]
    issues = []
    if seen[None]:
        issues.append("unknown or altered production facts")
    for i, lines in enumerate(variants):
        if seen[i] != 1:
            issues.append(f"expected this fact exactly once: {lines[0]}")
    return not issues, issues[:4]


def generate_question(instance: dict, language: str, client: DeepSeekClient | None = None,
                      mode: str = "template", max_attempts: int = 3, use_critic: bool = True, *,
                      seed: int = 0, synonyms: int = 0) -> tuple[str, str, str]:
    """Bound optional edits; reject changed facts even if the external critic approves."""
    if (mode not in ("template", "auto", "deepseek") or type(max_attempts) is not int or max_attempts <= 0
            or type(seed) is not int or type(synonyms) is not int or synonyms < 0):
        raise ValueError("invalid yarn wording options")
    template = _offline(instance, language, seed)

    def substitute(text):
        pairs = [pair for pair in _TERMS[language] if pair[0] in text]
        for term, synonym in random.Random(seed).sample(pairs, min(len(pairs), synonyms)):
            text = text.replace(term, synonym)
        return text

    def approved(text):
        valid, errors = validate_question(text, instance, language)
        if not valid:
            return False, "; ".join(errors)
        critic = CRITICIZE_PROMPT.render(lp_data=json.dumps(physical_ir(instance), ensure_ascii=False),
                                         problem_description=text)
        reply = client.complete([{"role": "user", "content": critic}], temperature=0.0, max_tokens=1024).strip()
        return reply == "Complete Instance", reply[:1200]

    if mode != "template" and client is not None and use_critic is True:
        rules = ("只输出中文生产需求，完整保留每条事实及数值对应的设备或路径。仅允许调换独立行或以下同义替换，不得增加、合并或漏写行："
                 if language == "zh" else
                 "Return only the English production facts. Preserve all machine/edge assignments. Reorder independent lines or use only these substitutions. Do not add, merge or drop lines: ")
        request = rules + ", ".join(f"{a}→{b}" for a, b in _TERMS[language]) + "\n\n" + template
        feedback = ""
        for _ in range(max_attempts):
            try:
                candidate = client.complete([{"role": "user", "content": request + feedback}],
                                            temperature=0.6, max_tokens=4096).strip()
                ok, reason = approved(candidate)
                if ok:
                    revised = substitute(candidate)
                    if revised != candidate:
                        candidate = revised
                        ok, reason = approved(candidate)
                if ok:
                    return candidate, "deepseek", "deepseek-critic"
                feedback = f"\n\nPrevious draft:\n{candidate}\nCorrect the following issues:\n{reason}"
            except DeepSeekError:
                continue
    if mode == "deepseek":
        raise DeepSeekError(f"No verified {language} YarnFlow wording; check the client and critic")
    final = substitute(template)
    valid, errors = validate_question(final, instance, language)
    if not valid:
        raise ValueError("invalid yarn template: " + "; ".join(errors))
    return final, "template" if mode == "template" else "template-fallback", "template"


def clarification(instance: dict, language: str, seed: int) -> tuple[str, str]:
    """Ask about a concrete missing or conflicting physical fact before solving."""
    if language not in ("en", "zh"):
        raise ValueError("unsupported clarification language")
    rng = random.Random(seed)
    data = physical_ir(instance)
    stage = rng.choice(STAGES)
    name = STAGE_LABELS[stage]["zh"]
    edge = rng.choice(data["edges"])
    route = f"{edge['source']}→{edge['target']}"
    choices = [
        (data["stages"][stage], "rate_kg_per_hour", f"{name}（{stage}）的最大吞吐率（kg/h）", f"the maximum throughput of {stage} in kg/h"),
        (edge, "transfer_delay_minutes", f"{route} 的转运时间（分钟）", f"the transfer time on {route} in minutes"),
        (edge, "transit_capacity_kg", f"{route} 的在途容量（kg）", f"the transit capacity on {route} in kg"),
        (data["lot"], "quantity_kg", "本批原料总质量（kg）", "the total lot mass in kg"),
    ]
    if "min_start_lag_minutes" in data["iti"]:
        choices.append((data["iti"], "min_start_lag_minutes", "设备1与设备2的最小启动时间差（分钟）",
                        "the minimum start lag from machine 1 to machine 2 in minutes"))
    for s in sorted(data.get("setup_times", {})):
        choices.append((data["setup_times"], s, f"{s} 的首次准备时长（分钟）", f"the initial setup duration of {s} in minutes"))
    if rng.random() < 0.25:
        rate = data["stages"][stage]["rate_kg_per_hour"]
        other = rate + 6
        data["stages"][stage]["rate_kg_per_hour"] = "?"
        body = json.dumps(data, separators=(",", ":"), ensure_ascii=False)
        zh = (f"{name}（{stage}）的设备卡和工艺单分别写着 {rate} 和 {other} kg/h，均标为当前最大吞吐率。请先核实，不要自行取舍。",
              f"请确认{name}（{stage}）当前的最大吞吐率是 {rate} 还是 {other} kg/h？")
        en = (f"The equipment card and process sheet list {rate} and {other} kg/h respectively as the current maximum throughput of {stage}. Ask for clarification before proceeding.",
              f"Please confirm whether {stage} has a maximum throughput of {rate} or {other} kg/h.")
        prompt, answer = zh if language == "zh" else en
        return prompt + "\n" + body, answer
    section, field, cn, en = rng.choice(choices)
    section[field] = "?"
    body = json.dumps(data, separators=(",", ":"), ensure_ascii=False)
    if language == "zh":
        return "资料中用问号标出了缺失的必要数值。请先向车间确认，不要猜测。\n" + body, f"请补充{cn}。"
    return "A question mark identifies a missing required value. Ask before scheduling.\n" + body, f"Please provide {en}."
