"""Plain-text Qwen tool turns. Never execute a submitted string as Python."""

from __future__ import annotations

import ast
import json
import math
import re

from .codec import compress_solution, expand_solution
from .dataset_io import check_messages, parse_json
from .execution import MAX_GENERATED_CODE_BYTES
from .training import HEADINGS, compact, physical_ir, program
from .validation import _block, _inputs, check_solution
from ..loader import FAMILIES


def _message(role, content):
    return {"role": role, "content": content}


def tool_call(family):
    spec = {"name": "solve_cpsat", "arguments": {"family": family}}
    return "<tool_call>\n" + compact(spec) + "\n</tool_call>"


def request(prompt, family, lang):
    if family in ("YarnFlow", "YarnNetwork"):
        prompt += ("\n排程各质量序列为 [起始槽, 逐分钟整数数组]，1 表示 0.1 kg，中间的 0 表示该分钟无流量。" if lang == "zh" else
                   "\nEach mass series is [first slot, integer minute vector]. One unit is 0.1 kg. Internal zeros mean no flow.")
    note = ("先提交 Python 程序并以以下调用结束本轮，等待 CP-SAT 返回结果后再作答。不得自行计算或编造排程。"
            if lang == "zh" else "Submit the Python program and end this turn with the call below. "
            "Wait for CP-SAT before answering. Never invent a schedule.")
    return prompt.rstrip() + "\n\n" + note + "\n" + tool_call(family)


def receipt(family, solution):
    return _message("tool", compact({"solver": "CP-SAT", "family": family, "result": compress_solution(solution)}))


def dialogue(family, lang, task, prompt, answer, solution, instance):
    """The first assistant turn has no result. Only a trusted solver supplies it."""
    if task == "modeling":
        delim = "## " + HEADINGS[lang][2] + "\n"
        before, sep, after = answer.partition(delim)
        if not sep:
            raise ValueError("Missing result section")
        final = sep + after
    elif task == "schedule":
        before = "```python\n" + program(family, instance, lang).strip() + "\n```"
        final = answer
    else:
        raise ValueError("Not a solver task")
    return [_message("user", request(prompt, family, lang)),
            _message("assistant", before.rstrip() + "\n\n" + tool_call(family)),
            receipt(family, solution), _message("assistant", final)]


def assemble(messages):
    """Compose the displayed answer; the tool receipt stays in the conversation."""
    check_messages({"messages": messages})
    answer = messages[-1]["content"]
    if len(messages) == 2:
        return answer
    first = messages[1]["content"].partition("<tool_call>")[0].rstrip()
    if any(first.startswith("## " + names[0] + "\n") for names in HEADINGS.values()):
        return first + "\n\n" + answer
    return answer


def _submitted_instance(family, code, expected=None):
    if family not in FAMILIES or not isinstance(code, str) or len(code.encode()) > MAX_GENERATED_CODE_BYTES:
        raise ValueError("Expected a supported family and a bounded UTF-8 program")
    try:
        x = _inputs(family, code)
        # Compare executable structure, including every constraint and literal.
        if ast.dump(ast.parse(code)) != ast.dump(ast.parse(program(family, x, "en"))):
            raise ValueError("Only canonical CP-SAT programs are accepted")
        if expected is not None and physical_ir(family, x) != physical_ir(family, expected):
            raise ValueError("Program inputs differ from the approved instance")
    except (SyntaxError, TypeError, KeyError, RecursionError, AttributeError, IndexError) as exc:
        raise ValueError("Malformed solver submission") from exc
    return x


def run_submission(family, code, *, expected=None, time_limit=None):
    """Validate code, re-render from literals and cross-check a real CP-SAT run."""
    from ..pipeline import solve_checked

    if time_limit is not None and (type(time_limit) not in (int, float) or not math.isfinite(time_limit)
                                   or time_limit <= 0):
        raise ValueError("Expected a finite, positive time limit")
    x = _submitted_instance(family, code, expected)
    return solve_checked(family, x, time_limit)


def validate_exchange(messages, family, task, lang, *, expected=None):
    """Reject changed results, premature claims, extra calls and incomplete turns."""
    check_messages({"messages": messages})
    if len(messages) != 4 or task not in ("modeling", "schedule"):
        raise ValueError("A solver task requires four turns")
    code = submission(messages[1]["content"], family)
    x = _submitted_instance(family, code, expected)
    payload = parse_json(messages[2]["content"])
    if not isinstance(payload, dict) or set(payload) != {"solver", "family", "result"} or (
            payload["solver"] != "CP-SAT" or payload["family"] != family):
        raise ValueError("Invalid solver receipt")
    result = expand_solution(payload["result"])
    check_solution(family, x, result)
    answer = messages[-1]["content"]
    if task == "modeling":
        headings = re.findall(r"^## (.*)$", assemble(messages), re.MULTILINE)
        if tuple(headings) != HEADINGS[lang] or not answer.startswith("## " + HEADINGS[lang][2] + "\n"):
            raise ValueError("Expected the first two sections before and the last two after the solver")
        answer = _block(answer, "json")
    final = parse_json(answer)
    # JSON object order is not significant. Boolean and numeric values are distinct.
    if json.dumps(final, sort_keys=True) != json.dumps(payload["result"], sort_keys=True):
        raise ValueError("Answer changed the verified solver result")
    return x, result


def submission(first, family):
    if not isinstance(first, str) or first.count("<tool_call>") != 1 or not first.rstrip().endswith(tool_call(family)):
        raise ValueError("Expected one final solve_cpsat call")
    if "```json" in first or any("## " + names[2] + "\n" in first for names in HEADINGS.values()):
        raise ValueError("Result before solver call")
    return _block(first, "python")


def complete_with_solver(prompt, family, language, generate, *, task="modeling", expected=None, time_limit=None):
    """Model adapter: generate(turns) must return assistant text, never a tool turn."""
    from copy import deepcopy

    if family not in FAMILIES or task not in ("modeling", "schedule") or language not in HEADINGS:
        raise ValueError("Unsupported family, task or language")
    from .training import instruction
    command = instruction(family, task, language)
    prompt = prompt.rstrip()
    if not prompt.endswith(request(command, family, language)):
        if not prompt.endswith(command):
            prompt += "\n\n" + command
        prompt = request(prompt, family, language)
    messages = [_message("user", prompt)]
    first = generate(deepcopy(messages))
    solution = run_submission(family, submission(first, family), expected=expected, time_limit=time_limit)
    messages.extend([_message("assistant", first), receipt(family, solution)])
    if solution["status"] == "INFEASIBLE":
        # No plan exists. Do not ask for (or accept) a fabricated schedule.
        verdict = ("CP-SAT 已证明给定约束下无可行排程。" if language == "zh" else
                   "CP-SAT proved the given constraints infeasible.")
        return [*messages, _message("assistant", verdict)]
    messages.append(_message("assistant", generate(deepcopy(messages))))
    validate_exchange(messages, family, task, language, expected=expected)
    return messages


def training_messages(row):
    """A legacy schedule without a program is never an autonomous solver label."""
    check_messages(row)
    messages = row["messages"]
    labels = row.get("id", "").split(".")
    if len(labels) < 5 or labels[3] not in ("modeling", "schedule"):
        return messages
    family, task, language = labels[0], labels[3], labels[4]
    if len(messages) == 2:
        if task == "schedule":
            raise ValueError("Legacy schedule lacks a verified program. Regenerate the bank before mixing.")
        answer = messages[1]["content"]
        x = _inputs(family, _block(answer, "python"))
        result = expand_solution(parse_json(_block(answer, "json")))
        from .training import render_modeling
        messages = dialogue(family, language, task, messages[0]["content"],
                            render_modeling(family, x, result, language), result, x)
    validate_exchange(messages, family, task, language)
    return messages
