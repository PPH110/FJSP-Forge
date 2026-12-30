"""Cross-check stored programs, physical inputs and schedules without executing submitted text."""

import ast
import re
from collections import defaultdict

from .dataset_io import inventory, parse_json, read_rows, unpack_id
from .splitting import digest, source_keys, legacy_source_keys
from .training import physical_ir, program, render_modeling, instruction


def check_solution(family, instance, result):
    if not isinstance(result, dict) or result.get("status") != "OPTIMAL":
        raise ValueError("A normal target needs a proven optimum")
    if family == "FJSP":
        from fjsp_forge.fjsp.modeling import validate_schedule
        errors = validate_schedule(instance, result)
    elif family == "YarnNetwork":
        from fjsp_forge.network import validate_solution
        valid, errors = validate_solution(instance, result)
        if not valid and not errors:
            raise ValueError("Invalid network plan")
    else:
        from fjsp_forge.yarn_flow.modeling import validate_flow_solution
        valid, errors = validate_flow_solution(instance, result)
        if not valid and not errors:
            raise ValueError("Invalid flow schedule")
    if errors:
        raise ValueError("Schedule check failed: " + "; ".join(errors[:4]))


def check_program_pair(family, instance):
    trees = [ast.dump(ast.parse(program(family, instance, lang))) for lang in ("zh", "en")]
    if trees[0] != trees[1]:
        raise ValueError("English and Chinese solver logic differs")


def _block(text, language):
    chunks = re.findall(rf"^```{language}\n(.*?)\n```$", text, re.M | re.S)
    if len(chunks) != 1:
        raise ValueError(f"Expected one {language} block")
    return chunks[0]


def _inputs(family, code):
    if family == "FJSP":
        from fjsp_forge.fjsp.modeling import parse_instance_from_code
    elif family == "YarnNetwork":
        from fjsp_forge.network import parse_instance_from_code
    else:
        from fjsp_forge.yarn_flow.program import parse_instance_from_code
    return parse_instance_from_code(code)


def _check_facts(family, instance, lang, text):
    if family == "YarnFlow":
        from fjsp_forge.yarn_flow.wording import validate_question
        if validate_question(text, instance, lang)[0]:
            return
    elif family == "YarnNetwork":
        from fjsp_forge.network import prompt
        if prompt(instance, lang) == text:
            return
    else:
        from fjsp_forge.common.backtranslation import validate_question
        from fjsp_forge.fjsp.texts import CONTEXTS
        # Source programs do not need the original shop name or wording style.
        index = 1 if lang == "zh" else 0
        for en, zh in sorted(CONTEXTS, key=lambda pair: pair[index].lower() not in text.lower()):
            x = dict(instance, context_en=en, context_zh=zh)
            if validate_question(text, x, lang)[0]:
                return
    raise ValueError("The stored problem description disagrees with solver inputs")


def validate_content(folder, *, replay=False):
    """Verify all primary representations and their languages against each other."""
    from .dialogue import assemble, request, validate_exchange, dialogue
    from .codec import expand_solution, compress_solution

    family = folder.name
    signatures = defaultdict(dict)
    replayed = set()
    files = sorted(inventory(folder), key=lambda item: item[1] != "modeling")
    for path, task, lang, _ in files:
        if task not in ("modeling", "physical_ir", "schedule"):
            continue
        for row in read_rows(path):
            group, key, _ = unpack_id(row, family, task, lang)
            messages = row["messages"]
            legacy = len(row["id"].split(".")) == 7
            solver_turns = not legacy and task in ("modeling", "schedule")
            if len(messages) != (4 if solver_turns else 2):
                raise ValueError(f"Wrong solver protocol: {row['id']}")
            question, answer = messages[0]["content"], assemble(messages)
            command = instruction(family, task, lang)
            suffix = "\n\n" + (request(command, family, lang) if solver_turns else command)
            if not question.endswith(suffix):
                raise ValueError(f"Incorrect instruction: {row['id']}")
            facts = question[:-len(suffix)]
            found = {lang: digest(facts)}
            if solver_turns or task == "modeling":
                if solver_turns:
                    x, result = validate_exchange(messages, family, task, lang)
                    expected = dialogue(family, lang, task, facts + "\n\n" + command, answer, result, x)
                    if messages != expected:
                        raise ValueError(f"Noncanonical solver exchange: {row['id']}")
                else:
                    x = _inputs(family, _block(answer, "python"))
                    result = expand_solution(parse_json(_block(answer, "json")))
                    check_solution(family, x, result)
                if task == "modeling" and render_modeling(family, x, result, lang) != answer:
                    raise ValueError(f"Noncanonical model, code, results or explanation: {row['id']}")
                if solver_turns and task == "schedule" and parse_json(answer) != compress_solution(result):
                    raise ValueError("Expected compact schedule output")
                found["schedule"] = digest(result)
                if replay and key not in replayed:
                    from fjsp_forge.pipeline import solve_checked
                    actual = solve_checked(family, x)
                    field = "objective_value" if family == "FJSP" else "objective"
                    if (actual.get("status") != "OPTIMAL" or result[field] != actual[field]
                            or result.get("secondary_value") != actual.get("secondary_value")):
                        raise ValueError(f"Recomputed optimum disagrees: {row['id']}")
                    replayed.add(key)
            elif task == "physical_ir":
                x = parse_json(answer)
                if physical_ir(family, x) != x:
                    raise ValueError("Extra fields or missing physical data")
            else:
                result = parse_json(answer)
                if not isinstance(result, dict) or result.get("status") != "OPTIMAL":
                    raise ValueError("Missing optimum in schedule task")
                found["schedule"] = digest(result)
            if task != "schedule" or solver_turns:
                _check_facts(family, x, lang, facts)
                if (source_keys(family, x) != (group, key)
                        and not (legacy and legacy_source_keys(family, x) == (group, key))):
                    raise ValueError("Mismatched source group or problem ID")
                found["ir"] = digest(physical_ir(family, x))
            for field, value in found.items():
                if signatures[key].setdefault(field, value) != value:
                    raise ValueError(f"Conflicting {field} for source {key}")
    if replay and set(signatures) - replayed:
        raise ValueError("Replay requires a modeling record or a solver exchange for each primary source")
