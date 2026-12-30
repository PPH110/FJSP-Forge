"""Independent scoring of code, schedules, template fidelity and support tasks.

Equation and explanation agreement are conservative reference metrics, not
proofs of equivalence for arbitrary prose or alternative formulations.
"""

from __future__ import annotations

import ast
import copy
import json
import re
from collections import Counter

from .dataset_io import parse_json
from .training import HEADINGS, REPAIRS, explanation, physical_ir

ANALYSIS_TASKS = ("counterfactual", "bottleneck_analysis", "improvement", "rescheduling")
MALFORMED = (ValueError, TypeError, SyntaxError, OverflowError, KeyError, IndexError,
             RecursionError, AttributeError, ZeroDivisionError)


def canonical(value) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def block(text: str, kind: str) -> str:
    blocks = re.findall(rf"^```{kind}[ \t]*\r?\n(.*?)^```[ \t]*\r?$", text, re.MULTILINE | re.DOTALL)
    if len(blocks) != 1:
        raise ValueError(f"expected exactly one {kind} block")
    return blocks[0]


def _sections(text, lang):
    headers = list(re.finditer(r"^##[ \t]+(.+?)[ \t]*\r?$", text, re.MULTILINE))
    if tuple(h[1] for h in headers) != HEADINGS[lang] or text[:headers[0].start()].strip():
        return None
    ends = [h.start() for h in headers[1:]] + [len(text)]
    bodies = [text[h.end():end].strip() for h, end in zip(headers, ends)]
    return bodies if all(bodies) else None


def _normalized(text):
    return " ".join(text.split())


def _equations(text):
    equations = re.findall(r"\$\$(.+?)\$\$", text, re.DOTALL)
    return Counter(_normalized(eq) for eq in equations)


def _leaves(data, path=()):
    if isinstance(data, dict) and data:
        for key, value in data.items():
            yield from _leaves(value, path + (key,))
    elif isinstance(data, list) and data:
        for index, value in enumerate(data):
            yield from _leaves(value, path + (index,))
    else:
        yield path, canonical(data)


def _fields(gold, prediction):
    correct = sum(key in prediction and gold[key] == prediction[key] for key in gold)
    return correct / max(1, len(gold.keys() | prediction.keys()))


def native(family, solution):
    if family == "YarnFlow":
        from .codec import expand_solution
        if isinstance(solution.get("schedule"), dict):
            solution = solution["schedule"]
        return expand_solution(solution)
    return solution


def objective(family, instance, solution):
    """Replay submitted physical decisions, ignoring any self-reported certificate."""
    if not isinstance(solution, dict):
        return None
    plan = dict(native(family, solution), status="FEASIBLE")
    if family == "FJSP":
        from fjsp_forge.fjsp.modeling import validate_schedule
        return None if validate_schedule(instance, plan) else plan["objective_value"]
    if family == "YarnFlow":
        from fjsp_forge.yarn_flow.modeling import validate_flow_solution as verify
    elif family == "YarnNetwork":
        from fjsp_forge.network import validate_solution as verify
    else:
        raise ValueError(f"unknown family: {family}")
    return plan["objective"] if verify(instance, plan)[0] else None


def _syntax(code):
    if not code.strip():
        raise ValueError("empty code")
    return ast.dump(ast.parse(code), include_attributes=False)


def _model(metrics, row, answer, execute, time_limit):
    meta = row["metadata"]
    family, lang, x = meta["family"], meta["language"], meta["instance"]
    ref = _sections(row["completion"], lang)
    sections = _sections(answer, lang)
    if sections:
        math, program, schedule, _ = sections
        metrics["four_sections"] = int(program.startswith("```python") and schedule.startswith("```json"))
        metrics["math_reference_match"] = int(_normalized(math) == _normalized(ref[0]))
        gold, submitted = _equations(ref[0]), _equations(math)
        if gold:
            common = sum((gold & submitted).values())
            metrics["equation_recall"] = common / sum(gold.values())
            metrics["equation_precision"] = common / max(1, sum(submitted.values()))
        else:
            metrics["equation_recall"] = metrics["equation_precision"] = None
    # Syntax, parameter extraction, optimality and tool execution are independent.
    try:
        code = block(answer, "python")
        tree = _syntax(code)
        metrics["code_syntax"] = 1
        metrics["canonical_ast"] = int(tree == _syntax(block(row["completion"], "python")))
    except MALFORMED:
        return sections
    try:
        if family == "FJSP":
            from fjsp_forge.fjsp.modeling import parse_instance_from_code
            inputs = parse_instance_from_code(code)
        else:
            if family == "YarnFlow":
                from fjsp_forge.yarn_flow.program import parse_instance_from_code
            else:
                from fjsp_forge.network import parse_instance_from_code
            inputs = parse_instance_from_code(code, verify_template=False)
        target = physical_ir(family, x)
        metrics["code_input_match"] = int(canonical(inputs) == canonical(target))
        metrics["code_input_field_accuracy"] = _fields(dict(_leaves(target)), dict(_leaves(inputs)))
    except MALFORMED:
        pass
    if execute:
        from .dialogue import run_submission
        try:
            # The gate checks the trusted renderer and the exact instance. No
            # submitted string is ever passed to an interpreter by this scorer.
            result = run_submission(family, code, expected=x, time_limit=time_limit)
            actual = objective(family, x, result)
            metrics["execution_success"] = int(result["status"] == "OPTIMAL" and actual is not None)
            metrics["execution_optimal"] = int(metrics["execution_success"] and actual == meta["optimum"]
                                               and result.get("secondary_value") == meta.get("secondary_optimum"))
        except (*MALFORMED, OSError, RuntimeError):
            pass
    return sections


def _plan(metrics, row, answer, sections, execute):
    meta = row["metadata"]
    modeling = meta["task_family"] == "modeling"
    family, x, best = meta["family"], meta["instance"], meta["optimum"]
    value = parse_json(block(answer, "json") if modeling else answer)
    if not isinstance(value, dict):
        return
    metrics["schedule_parsed"] = 1
    metrics["parsed"] = int(not modeling or metrics["code_syntax"])
    actual = objective(family, x, value)
    if actual is None:
        return
    if actual < best:
        raise RuntimeError(f"{row['id']}: feasible result beats the reference optimum")
    plan = native(family, value)
    secondary = meta.get("secondary_optimum")
    if secondary is not None and actual == best:
        if plan["secondary_value"] < secondary:
            raise RuntimeError(f"{row['id']}: feasible result beats the secondary reference optimum")
        metrics["secondary_gap"] = plan["secondary_value"] - secondary
    metrics.update(feasible=1, primary_optimal=int(actual == best),
                   optimal=int(actual == best and (secondary is None or metrics["secondary_gap"] == 0)),
                   absolute_gap=actual - best,
                   objective_gap=(actual - best) / best if best else None)
    if not modeling or not sections:
        return
    expected = explanation(family, x, plan, meta["language"])
    metrics["explanation_reference_match"] = int(metrics["optimal"] and _normalized(sections[3]) == _normalized(expected))
    metrics["joint_match"] = int(all(metrics[k] for k in (
        "four_sections", "math_reference_match", "canonical_ast", "optimal", "explanation_reference_match"
    )) and plan.get("status") == "OPTIMAL" and (not execute or metrics["execution_optimal"]))


def _index(obj, token, insert=False):
    if not isinstance(obj, list):
        if not isinstance(obj, dict):
            raise ValueError("cannot index scalar")
        return token
    if insert and token == "-":
        return len(obj)
    if not re.fullmatch(r"0|[1-9]\d*", token) or int(token) >= len(obj) + int(insert):
        raise ValueError("bad patch index")
    return int(token)


def apply_patch(candidate, patch):
    """Replay only the JSON Patch operations used in supervised examples."""
    if not isinstance(patch, list):
        raise ValueError("expected a JSON Patch array")
    result = copy.deepcopy(candidate)
    for edit in patch:
        op, path = edit["op"], edit["path"]
        if (op not in ("add", "remove", "replace") or not path.startswith("/")
                or re.search(r"~(?![01])", path)):
            raise ValueError("unsupported patch")
        tokens = [t.replace("~1", "/").replace("~0", "~") for t in path[1:].split("/")]
        obj = result
        for token in tokens[:-1]:
            obj = obj[_index(obj, token)]
        key = _index(obj, tokens[-1], op == "add")
        if op == "remove":
            del obj[key]
        elif op == "add" and isinstance(obj, list):
            obj.insert(key, edit["value"])
        else:
            if op == "replace" and isinstance(obj, dict) and key not in obj:
                raise ValueError("cannot replace missing key")
            obj[key] = edit["value"]
    return result


def _repair_view(row, text):
    """Compare the effective correction and whether it changed the candidate."""
    meta = row["metadata"]
    local = meta.get("variant") == "local"
    if meta["task_family"] == "code_repair":
        if "```" not in text and local and re.match(r"^(无需修改|No change is needed)", text.strip(), re.I):
            return None, False
        code = block(text, "python")
        candidate = block(row["prompt"], "python")
        if local:
            # FJSP edits can be partial compound statements, not Python modules.
            location = re.findall(r"(?:第\s*|line(?:\(s\))?\s+)(\d+(?:[–-]\d+)?)", text.split("```")[0])
            return (location, code.rstrip()), code.rstrip() != candidate.rstrip()
        return _syntax(code), _syntax(code) != _syntax(candidate)
    candidate = parse_json(block(row["prompt"], "json"))
    data = parse_json(block(text, "json"))
    result = apply_patch(candidate, data) if local else data
    if not isinstance(result, dict):
        raise ValueError("expected a corrected object")
    return canonical(result), bool(data) if local else canonical(candidate) != canonical(result)


def verdict(text):
    """Read the decision, not the opposite outcome mentioned in the remedy."""
    text = text.lstrip(" #*\t\r\n").lower()
    if re.match(r"(?:不可行|无解|不可解|infeasible\b|not feasible\b|impossible\b)", text):
        return False
    if re.match(r"(?:可行|有解|feasible\b)", text):
        return True
    return None


def _auxiliary(metrics, row, answer):
    task, gold = row["metadata"]["task_family"], row["completion"]
    present = bool(answer)
    if task in REPAIRS:
        target, needs_change = _repair_view(row, gold)
        metrics.update(repair_success=0, change_decision_correct=0,
                       correct_repair=0 if needs_change else None,
                       unnecessary_change=None, control_preserved=None if needs_change else 0)
        if not present:
            return
        prediction, changed = _repair_view(row, answer)
        ok = int(prediction == target and changed == needs_change)
        metrics.update(parsed=1, repair_success=ok, change_decision_correct=int(needs_change == changed))
        if needs_change:
            metrics["correct_repair"] = ok
        else:
            metrics.update(control_preserved=ok, unnecessary_change=int(changed))
    elif task == "infeasibility":
        actual, target = verdict(answer), verdict(gold)
        if target is None:
            raise ValueError("missing diagnostic label")
        correct = int(actual == target)
        metrics.update(parsed=int(actual is not None), diagnosis_correct=correct,
                       feasible_recall=correct if target else None, infeasible_recall=correct if not target else None,
                       diagnosis_reference_match=int(_normalized(gold) == _normalized(answer)))
    elif task == "clarification":
        identifiers = set(re.findall(r"\b[A-Za-z][\w-]*\d[\w-]*\b", gold, flags=re.ASCII))
        requests = bool(re.search(r"[?？]|请(?:确认|提供|补充|说明)|\b(?:what|specify|provide|confirm)\b", answer, re.I))
        mentioned = set(re.findall(r"\b[A-Za-z][\w-]*\d[\w-]*\b", answer, flags=re.ASCII))
        metrics.update(parsed=int(present), asks_question=int(requests),
                       missing_id_recall=len(mentioned & identifiers) / len(identifiers) if identifiers else None,
                       clarification_reference_match=int(_normalized(answer) == _normalized(gold)))
    elif task in ANALYSIS_TASKS:
        metrics.update(result_json_match=0, result_field_accuracy=0.0, analysis_correct=0)
        if present:
            result, reference = (parse_json(block(t, "json")) for t in (answer, gold))
            if not isinstance(result, dict):
                return
            metrics.update(parsed=1, result_json_match=int(canonical(result) == canonical(reference)),
                           result_field_accuracy=_fields(dict(_leaves(reference)), dict(_leaves(result))))
            # Accept a different optimal plan, but not a different event, ranking,
            # pre-cut history, or claimed improvement.
            from fjsp_forge.analysis.dialogue import _check_result
            payload = parse_json(block(row["prompt"], "json"))
            if canonical({k: v for k, v in result.items() if k != "schedule"}) == canonical(
                    {k: v for k, v in reference.items() if k != "schedule"}):
                _check_result(row["metadata"]["family"], task, payload["instance"], payload, result)
                metrics["analysis_correct"] = 1
    else:
        raise ValueError(f"unknown task {task}")


def score(row: dict, answer: str | list | None, *, execute=False, time_limit=None) -> dict:
    meta = row["metadata"]
    task = meta["task_family"]
    exchange = None
    if isinstance(answer, list):
        from .dialogue import assemble, validate_exchange
        messages = answer
        try:
            answer = assemble(messages) if task == "modeling" else messages[-1]["content"]
            if task in ("modeling", "schedule"):
                exchange = 0
                validate_exchange(messages, meta["family"], task, meta["language"], expected=meta["instance"])
                exchange = 1
        except MALFORMED:
            if isinstance(answer, list):
                answer = None
    valid = isinstance(answer, str) and bool(answer.strip())
    answer = answer if valid and len(answer) <= 2_000_000 else ""
    metrics = {"answered": int(valid), "parsed": 0, "exact_completion": int(answer.strip() == row["completion"].strip())}
    try:
        if task == "physical_ir":
            metrics.update(exact_ir=0, field_accuracy=0.0, leaf_accuracy=0.0)
            value = parse_json(answer)
            if isinstance(value, dict):
                gold = physical_ir(meta["family"], meta["instance"])
                metrics.update(parsed=1, exact_ir=int(canonical(value) == canonical(gold)),
                               field_accuracy=_fields({k: canonical(v) for k, v in gold.items()},
                                                      {k: canonical(v) for k, v in value.items()}),
                               leaf_accuracy=_fields(dict(_leaves(gold)), dict(_leaves(value))))
        elif task in ("modeling", "schedule"):
            metrics.update(schedule_parsed=0, feasible=0, primary_optimal=0, optimal=0,
                           objective_gap=None, absolute_gap=None, secondary_gap=None, tool_exchange_consistent=exchange)
            sections = None
            if task == "modeling":
                metrics.update(four_sections=0, code_syntax=0, canonical_ast=0, code_input_match=0,
                               code_input_field_accuracy=0.0, math_reference_match=0, equation_recall=0.0,
                               equation_precision=0.0, explanation_reference_match=0, joint_match=0,
                               execution_success=0 if execute else None, execution_optimal=0 if execute else None)
                sections = _model(metrics, row, answer, execute, time_limit)
            _plan(metrics, row, answer, sections, execute)
            if task == "modeling" and exchange == 0:
                metrics["joint_match"] = 0
        else:
            _auxiliary(metrics, row, answer)
    except MALFORMED:
        # Invalid predictions stay in the denominator; no arbitrary code is executed.
        pass
    return metrics
