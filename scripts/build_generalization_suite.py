#!/usr/bin/env python3
"""Build test-only bilingual challenges outside the training bank.

Each axis changes a controlled aspect of a verified problem. Group disjointness
is checked against the specified bank at build and evaluation time. This is not
a claim that a value or a template is unseen in every possible training corpus.
"""

from __future__ import annotations

import argparse
import copy
import json
import math
import random
import sys
from collections import Counter
from pathlib import Path
from uuid import uuid4

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fjsp_forge.common.config import DATA
from fjsp_forge.common.dataset_io import audit_family, inventory, parse_json, read_rows
from fjsp_forge.common.dialogue import request
from fjsp_forge.common.evaluation import objective, score
from fjsp_forge.common.splitting import digest, source_keys
from fjsp_forge.common.training import LANGUAGES, compact, make_turn
from fjsp_forge.loader import FAMILIES, load_generator
from fjsp_forge.pipeline import solve_checked

AXES = ("numeric", "scale", "combination", "calendar", "wording", "identifiers", "fault", "boundary", "topology")


def _shop(seed, **config):
    params = dict(preset="basic", num_jobs=3, num_machines=3, operations_per_job=2,
                  release_time_range=[1, 4], processing_time_range=[2, 7])
    gen = load_generator("FJSP")(dict(params, **config), seed=seed)
    gen.generate_instance()
    return gen.instance


def _rename(x):
    y = copy.deepcopy(x)
    names = {name: f"L{113 - 7*i}" for i, name in enumerate(y["machines"])}
    y["machines"] = list(names.values())
    for job in y["jobs"]:
        for op in job["operations"]:
            for field in ("eligible", "setup"):
                op[field] = {names[k]: v for k, v in op[field].items()}
    y["downtimes"] = {names[k]: v for k, v in x["downtimes"].items()}
    return y


def _cases(axis, seed):
    """Create a pair with a named difference; reference solutions come later."""
    if axis in ("calendar", "combination"):
        params = dict(tier="basic", quantity_kg=4, iti_minutes=2, horizon_slots=55,
                      stage_rates_kg_per_hour={"stage1": 30, "stage5": 24}, shift_calendar=[])
        if axis == "combination":
            params.update(buffer_capacity_kg=2, transport_rate_kg_per_hour=24,
                          transfer_delay_minutes=1, startup_threshold_kg=1)
        for variant in ("baseline", "challenge"):
            if variant == "challenge":
                params["shift_calendar"] = [[7, 10]]
                if axis == "combination":
                    params.update(setup_times={"stage1": 1, "stage2": 2}, downtimes={"stage5": [[0, 9]]})
            yield "YarnFlow", load_generator("YarnFlow")(params, seed=seed).generate_instance(), variant
    elif axis == "topology":
        params = dict(quantity_kg=0.6, num_orders=2, shift_calendar=[], objective="makespan")
        for topology, lengths in (("parallel", [1, 1]), ("asymmetric", [1, 2, 1])):
            config = dict(params, topology=topology, branch_lengths=lengths)
            network = load_generator("YarnNetwork")(config, seed=seed).generate_instance()
            if topology == "parallel":
                # Keep both orders and the source, sink and original branch rates
                # fixed. Only the second route extension and third route are new.
                params.pop("quantity_kg")
                params["orders"] = copy.deepcopy(network["orders"])
                params["stage_rates_kg_per_hour"] = {
                    "S6": network["stages"]["S4"]["rate_kg_per_hour"]}
            yield "YarnNetwork", network, topology
    elif axis == "scale":
        large = _shop(seed, num_jobs=7, eligible_machines_per_operation=1)
        yield "FJSP", dict(large, jobs=large["jobs"][:3]), "jobs_3"
        yield "FJSP", large, "jobs_7"
    elif axis == "fault":
        yield "FJSP", _shop(seed, num_jobs=1, operations_per_job=4, num_machines=3), "fault"
    else:
        x = _shop(seed)
        yield "FJSP", x, "baseline"
        if axis == "identifiers":
            yield "FJSP", _rename(x), "renamed"
        elif axis == "numeric":
            y = copy.deepcopy(x)
            op = y["jobs"][0]["operations"][0]
            op["eligible"] = {m: t + 17 for m, t in op["eligible"].items()}
            yield "FJSP", y, "long_operation"


def _facts(family, instance, lang, wording=False):
    if family == "FJSP":
        from fjsp_forge.fjsp.texts import build_question_body, question_facts
        if wording:
            facts = question_facts(instance, lang, 0)
            # All lines remain intact. The route field fixes precedence, even
            # when operation lines appear in reverse order in the work order.
            intro = "交接单（按字段查阅，工序顺序依路线）：" if lang == "zh" else (
                "Handover form (follow the routes, not the order of these fields):")
            return intro + "\n" + "\n".join(f"• {v}" for v in reversed(facts.values()))
        return build_question_body(instance, lang)
    if family == "YarnFlow":
        from fjsp_forge.yarn_flow.texts import flow_prompt
        return flow_prompt(instance, lang)
    from fjsp_forge.network import prompt
    return prompt(instance, lang)


def _fault(x, result, lang, control):
    """Reserved off-by-one release fault with a real, checked counterexample."""
    job = x["jobs"][0]
    first = job["operations"][0]["name"]
    actual = next(r["start"] for r in result["schedule"] if r["operation"] == first)
    release = job["release"]
    if actual != release:
        raise ValueError("missing exact release witness for held-out code error")
    good = 'model.add(start >= job["release"])'
    bad = 'model.add(start >= job["release"] + 1)'
    if lang == "zh":
        ask = "核对首工序开始时刻 start 的释放约束，说明依据并返回正确的约束；无误时保留原式。"
        why = ("无需修改。" if control else "候选式多加了一个时间单位。") + f"已验证 {first} 可在释放时刻 {release} 开始。"
    else:
        ask = "Check the release constraint on start of the first operation. Explain and return it corrected or unchanged."
        why = ("No change is needed. " if control else "The candidate adds an extra time unit. ")
        why += f"The verified plan starts {first} at release time {release}."
    return (ask + f"\n\n```python\n{good if control else bad}\n```", why + f"\n\n```python\n{good}\n```")


def _rows(axis, seed, time_limit):
    pair = digest([axis, seed])
    baseline = None
    for family, x, variant in _cases(axis, seed):
        solved = solve_checked(family, x, time_limit)
        optimum = objective(family, x, solved)
        if solved["status"] != "OPTIMAL" or optimum is None:
            raise ValueError(f"{axis}: missing verified optimum")
        if baseline is None:
            baseline = optimum
        if axis == "identifiers" and optimum != baseline:
            raise ValueError("renaming machines changed the optimum")
        if axis == "boundary":
            # Re-solve both deadlines. Never label a timeout as infeasible.
            for deadline in (optimum, optimum - 1):
                changed = copy.deepcopy(x)
                for job in changed["jobs"]:
                    job["deadline"] = deadline
                check = solve_checked(family, changed, time_limit)
                if check.get("status") != ("OPTIMAL" if deadline == optimum else "INFEASIBLE"):
                    raise ValueError("deadline boundary was not proved on both sides")
                for lang in LANGUAGES:
                    ask = "能否满足全部硬截止条件？请说明依据。" if lang == "zh" else "Are all hard deadlines feasible? Explain."
                    if lang == "zh":
                        answer = ("可行。" if deadline == optimum else "不可行。") + f"不加截止时最短完工时间为 {optimum}，本题截止为 {deadline}。"
                    else:
                        answer = ("Feasible. " if deadline == optimum else "Infeasible. ") + f"The minimum makespan without deadlines is {optimum}; all jobs are due by {deadline}."
                    yield _row(family, changed, axis, pair, "paired", "infeasibility", lang,
                               _facts(family, changed, lang) + "\n\n" + ask, answer)
            continue
        for lang in LANGUAGES:
            facts = _facts(family, x, lang)
            if axis == "fault":
                for control in (True, False):
                    ask, answer = _fault(x, solved, lang, control)
                    yield _row(family, x, axis, pair, "local", "code_repair", lang, facts + "\n\n" + ask, answer)
                continue
            for alt in ((False, True) if axis == "wording" else (False,)):
                body = _facts(family, x, lang, True) if alt else facts
                for task in ("modeling", "physical_ir", "schedule"):
                    prompt, answer = make_turn(family, task, x, solved, lang, body, seed)
                    if task != "physical_ir":
                        prompt = request(prompt, family, lang)
                    yield _row(family, x, axis, pair, "handover" if alt else variant,
                               task, lang, prompt, answer, optimum)


def _row(family, x, axis, pair, variant, task, lang, prompt, answer, optimum=None):
    group, key = source_keys(family, x)
    metadata = {"family": family, "task_family": task, "language": lang, "tier": x.get("tier", x.get("difficulty")),
                "axis": axis, "variant": variant, "pair": pair, "instance": x, "optimum": optimum,
                "group": group, "key": key, "split": "ood_test"}
    row = {"id": digest([family, task, lang, prompt]), "metadata": metadata, "prompt": prompt, "completion": answer}
    metrics = score(row, answer)
    expected = {"modeling": "joint_match", "physical_ir": "exact_ir", "schedule": "optimal",
                "infeasibility": "diagnosis_correct", "code_repair": "repair_success"}
    if not metrics.get(expected[task]):
        raise ValueError(f"{axis} {task} failed reference check: {metrics}")
    return row


def _bank_keys(bank):
    groups, keys = set(), set()
    if not bank.exists() and bank.resolve() != DATA.resolve():
        raise ValueError(f"missing exclusion bank {bank}")
    for family in FAMILIES:
        folder = bank / family
        if folder.is_dir():
            g, k, _ = audit_family(folder)
            groups.update(g)
            keys.update(k)
            # Legacy IDs predate merged windows and counterfactual grouping.
            # Recover their current keys from a linked authoritative input.
            unmatched = set()
            recovered = set()
            for path, task, lang, _ in inventory(folder):
                if lang != "en":
                    continue
                for row in read_rows(path):
                    labels = row["id"].split(".")
                    if len(labels) != 7 or labels[2] in recovered:
                        continue
                    unmatched.add(labels[2])
                    text = row["messages"][-1]["content"]
                    if task == "physical_ir":
                        x = parse_json(text)
                    elif task == "modeling":
                        from fjsp_forge.common.validation import _block, _inputs
                        x = _inputs(family, _block(text, "python"))
                    else:
                        continue
                    group, key = source_keys(family, x)
                    groups.add(group)
                    keys.add(key)
                    recovered.add(labels[2])
            if unmatched - recovered:
                raise ValueError("cannot verify legacy holdout isolation without modeling or physical_ir inputs")
    if bank.resolve() != DATA.resolve() and not groups:
        raise ValueError("no verified families under the supplied exclusion bank root")
    return groups, keys


def _check_row(row, forbidden, seen):
    meta = row["metadata"]
    family = meta["family"]
    if row["id"] != digest([family, meta["task_family"], meta["language"], row["prompt"]]) or row["id"] in seen:
        raise ValueError("duplicate or modified test prompt; choose another seed")
    seen.add(row["id"])
    if meta["split"] != "ood_test" or meta["axis"] not in AXES or family not in FAMILIES:
        raise ValueError("invalid generalization axis, split or family")
    group, key = source_keys(family, meta["instance"])
    if (group, key) != (meta["group"], meta["key"]):
        raise ValueError("invalid held-out lineage")
    if group in forbidden[0] or key in forbidden[1]:
        raise ValueError("held-out instance overlaps a bank group; choose another seed")


def load_suite(root, *, family, split, task, language, axis=None, bank=DATA):
    if split != "ood_test" or axis is not None and axis not in AXES:
        raise ValueError("the generalization suite requires ood_test and a known axis")
    rows, seen, forbidden = [], set(), _bank_keys(bank)
    pairs = Counter()
    with (root / "references.jsonl").open(encoding="utf-8") as refs, (root / "prompts.jsonl").open(encoding="utf-8") as prompts:
        for a, b in zip(refs, prompts, strict=True):
            row = parse_json(a)
            if row.pop("checksum") != digest(row) or parse_json(b) != _prompt(row):
                raise ValueError("suite checksum or prompt mismatch")
            _check_row(row, forbidden, seen)
            meta = row["metadata"]
            pairs[meta["pair"], meta["task_family"], meta["language"]] += 1
            if ((family, task, language) == (meta["family"], meta["task_family"], meta["language"])
                    and (not axis or meta["axis"] == axis)):
                rows.append(row)
    if any(count != 2 or not all((pair, task_name, lang) in pairs for lang in LANGUAGES)
           for (pair, task_name, _), count in pairs.items()):
        raise ValueError("incomplete bilingual test pair")
    if not rows:
        raise ValueError("no held-out rows for requested task and axis")
    return rows


def _prompt(row):
    info = row["metadata"]
    return {"id": row["id"], "family": info["family"], "task": info["task_family"],
            "language": info["language"], "prompt": row["prompt"]}


def build(output_dir, *, axes=AXES, seed=42, num=1, bank=DATA, time_limit=30):
    output = Path(output_dir).absolute()
    if output.exists() or output.is_symlink():
        raise FileExistsError(f"refusing to overwrite {output}")
    if (any(output.resolve().is_relative_to(p.resolve()) for p in (DATA, bank))
            or "generated_data" in (s.casefold() for s in output.resolve().parts)):
        raise ValueError("write generalization suites outside the training bank")
    if (type(num) is not int or num < 1 or not math.isfinite(time_limit) or time_limit <= 0
            or not axes or len(set(axes)) != len(axes) or set(axes) - set(AXES)):
        raise ValueError("choose distinct axes and positive count and time limit")
    seen, counts, forbidden = set(), Counter(), _bank_keys(bank)
    output.parent.mkdir(parents=True, exist_ok=True)
    stage = output.parent / f".holdout-{uuid4().hex}"
    stage.mkdir()
    refs, prompts = stage / "references.jsonl", stage / "prompts.jsonl"
    try:
        with refs.open("x", encoding="utf-8", newline="\n") as sink, prompts.open("x", encoding="utf-8", newline="\n") as public:
            for axis in axes:
                stream = random.Random(f"{seed}/{axis}")
                for _ in range(num):
                    for row in _rows(axis, stream.randrange(1, 2**31), time_limit):
                        _check_row(row, forbidden, seen)
                        sink.write(compact(dict(row, checksum=digest(row))) + "\n")
                        public.write(compact(_prompt(row)) + "\n")
                        counts[axis] += 1
        if output.exists() or output.is_symlink():
            raise FileExistsError(output)
        stage.rename(output)
    except BaseException:
        if stage.resolve().parent == output.parent.resolve():
            refs.unlink(missing_ok=True)
            prompts.unlink(missing_ok=True)
            stage.rmdir()
        raise
    return {"split": "ood_test", "seed": seed, "pairs_per_axis": num, "records_by_axis": dict(counts),
            "excluded_bank_groups": len(forbidden[0]), "use": "testing_only"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True, help="new suite directory outside the bank")
    parser.add_argument("--axes", nargs="+", choices=AXES, default=AXES)
    parser.add_argument("--num", type=int, default=1, help="number of matched pairs per selected axis")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--time-limit", type=float, default=30)
    parser.add_argument("--bank", type=Path, default=DATA, help="exclude all groups already in this bank")
    args = parser.parse_args(argv)
    try:
        print(json.dumps(build(**vars(args)), indent=2))
    except (ValueError, KeyError, OSError, RuntimeError, TypeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
