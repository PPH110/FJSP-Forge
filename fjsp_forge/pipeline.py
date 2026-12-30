"""Build, solve, check and publish text-only scheduling tasks."""

from __future__ import annotations

import copy
import json
import math
import secrets
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from . import __version__
from .common.config import DATA, ROOT, load_dotenv
from .common.append import append_state, assign_controls
from .common.dataset_io import Publication, record
from .common.dialogue import dialogue
from .common.splitting import assign_splits, digest, source_keys, difficulty
from .common.training import LANGUAGES, REPAIRS, TASKS, make_turn, program
from .common.validation import check_program_pair, check_solution
from .loader import load_generator


@dataclass
class Source:
    instance: dict
    group: str
    key: str
    ood: bool = False
    solution: dict = field(default_factory=dict)
    repair: dict | None = None


@dataclass
class Options:
    family: str
    num: int = 10
    seed: int | None = None
    split_seed: int = 42
    parameters: dict = field(default_factory=dict)
    output_dir: Path = DATA
    write_mode: str = "new"
    tasks: tuple = TASKS
    repair_format: str = "both"
    no_error_rate: float = 0.2
    paired_breaks: bool = True
    time_limit: float | None = None
    resume: bool = False
    examples: Path | None = None
    report: Path | None = None
    nl_mode: str = "template"
    description_attempts: int = 3
    synonyms: int = 0
    dry_run: bool = False
    verbose: bool = True

    def validate(self):
        if type(self.num) is not int or self.num < 1 or not isinstance(self.parameters, dict):
            raise ValueError("Expected a positive instance count and a parameter object")
        if self.seed is not None and type(self.seed) is not int:
            raise ValueError("Seed must be an integer or None")
        if not self.tasks or set(self.tasks) - set(TASKS) or len(set(self.tasks)) != len(self.tasks):
            raise ValueError(f"Choose distinct tasks from {TASKS}")
        if self.repair_format not in ("both", "full", "local") or not 0 <= self.no_error_rate <= 1:
            raise ValueError("Invalid repair format or control rate")
        if self.time_limit is not None and (not math.isfinite(self.time_limit) or self.time_limit <= 0):
            raise ValueError("Expected a finite positive time limit")
        if self.nl_mode not in ("template", "auto", "deepseek") or self.synonyms < 0 or self.description_attempts < 1:
            raise ValueError("Invalid text generation options")
        if self.family == "YarnNetwork" and (self.nl_mode != "template" or self.synonyms):
            raise ValueError("YarnNetwork uses verified network templates only")
        if self.resume and self.family != "YarnFlow":
            raise ValueError("Only YarnFlow supports solver checkpoints")
        if self.dry_run and (self.examples or self.report or self.resume):
            raise ValueError("Dry runs do not write reports, examples or checkpoints")
        if self.examples and self.report and (self.examples.resolve().is_relative_to(self.report.resolve())
                or self.report.resolve().is_relative_to(self.examples.resolve())):
            raise ValueError("Separate the report from the directory of example inputs")
        for p in (self.examples, self.report):
            if p is not None:
                if p.exists() or p.is_symlink():
                    raise FileExistsError(f"Choose a new report or examples path: {p}")
                if any(p.resolve().is_relative_to(r.resolve()) for r in (self.output_dir, DATA)):
                    raise ValueError("Keep reports and plot inputs outside the dataset")


def solve_checked(family, instance, time_limit=None, *, resume=False):
    """Only two proven matching optima can yield a normal target."""
    check_program_pair(family, instance)
    if family == "YarnNetwork":
        from .network import solve_checked as solve_network
        actual = solve_network(instance, time_limit=time_limit)
        if actual.get("status") == "INFEASIBLE":
            return actual
        actual.pop("solver_wall_time_seconds", None)
    elif family == "FJSP":
        from .fjsp.modeling import DEFAULT_TIME_LIMIT, solve_cp_model, run_generated_program
        status, objective, _ = solve_cp_model(instance, time_limit=time_limit or DEFAULT_TIME_LIMIT)
        if status not in {"OPTIMAL", "INFEASIBLE"}:
            raise RuntimeError(f"Reference status {status}: not proof of infeasibility or optimality")
        actual = run_generated_program(program(family, instance, "zh"), "fjsp-source")
        if actual["status"] != status or actual["objective_value"] != objective:
            raise ValueError(f"Solver disagreement: {status}/{objective} vs {actual['status']}/{actual['objective_value']}")
        if status == "INFEASIBLE":
            return actual
    else:
        from .yarn_flow.checkpoints import solve_checked as run
        cache = ROOT / ".tmp" / "yarn-checkpoints" if resume else None
        from .yarn_flow.modeling import solve_flow_instance
        reference = (run(instance, time_limit or 120, cache, target=False) if resume else
                     solve_flow_instance(instance, time_limit or 120))
        if reference["status"] == "INFEASIBLE":
            from .common.execution import _execute_verified_python
            proof = json.loads(_execute_verified_python(program(family, instance, "en"), "flow-conflict",
                                                        timeout_seconds=150))
            if proof.get("status") != "INFEASIBLE":
                raise ValueError("Unconfirmed yarn infeasibility")
            return reference
        check_solution(family, instance, reference)
        actual = run(instance, time_limit or 120, cache, target=True, language="zh")
        if any(reference.get(k) != actual.get(k) for k in ("objective", "secondary_value")):
            raise ValueError("Inventory and cumulative-flow optima disagree")
        actual.pop("solver_wall_time_seconds", None)
    check_solution(family, instance, actual)
    return actual


def _relax_deadlines(item, limit):
    """Prove a concrete feasible relaxation of a genuinely unsatisfiable input."""
    x = copy.deepcopy(item.instance)
    if not any(job.get("deadline") is not None for job in x["jobs"]):
        raise ValueError("Unexpected INFEASIBLE source without a hard deadline")
    for job in x["jobs"]:
        job.pop("deadline", None)
    result = solve_checked("FJSP", x, limit)
    end = {r["operation"]: r["end"] for r in result["schedule"]}
    changes = {}
    for job in item.instance["jobs"]:
        last = end[job["operations"][-1]["name"]]
        if job.get("deadline") is not None and last > job["deadline"]:
            changes[job["name"]] = last
    repaired = copy.deepcopy(item.instance)
    for job in repaired["jobs"]:
        if job["name"] in changes:
            job["deadline"] = changes[job["name"]]
    check_solution("FJSP", repaired, result)
    item.repair = changes


def _diagnosis(item, facts, language):
    if "orders" in item.instance:
        from .common.network_tasks import source_diagnosis
        return source_diagnosis(item.instance, facts, language)
    if "horizon_slots" in item.instance:
        from generators.YarnFlow.infeasibility import source_diagnosis
        return source_diagnosis(item.instance, facts, language)
    limits = ", ".join(f"{name} → {value}" for name, value in item.repair.items())
    if language == "zh":
        return (facts + "\n\n在不违反硬截止条件的前提下是否有解？如果无解，请给出一种可行的调整。",
                "无解。CP-SAT 已证明所有硬截止条件与现有生产约束无法同时满足。保留其他条件，"
                f"将以下工件的硬截止时刻放宽为：{limits}。调整后的排程已通过独立检查，未要求改动幅度最小。")
    return (facts + "\n\nIs there a feasible schedule under the hard deadlines? Suggest a feasible change if necessary.",
            "Infeasible. CP-SAT proved the deadlines cannot all be met under the production constraints. "
            f"Relax only these completion limits: {limits}. An independently checked schedule meets the revised limits. "
            "This change is not claimed to be minimal.")


def _sources(opts, generator, publication, counts):
    family = opts.family
    ood = generator.parameters.get("profile") == "ood"
    keys = set(publication.keys)
    result = []
    for idx in range(opts.num):
        generator.generate_instance()
        original = generator.instance
        cases = [original]
        if opts.paired_breaks and original.get("shift_calendar"):
            if family == "FJSP":
                from generators.FJSP.Generator import without_breaks
            elif family == "YarnFlow":
                from generators.YarnFlow.Generator import without_breaks
            else:
                from .network import without_breaks
            baseline = without_breaks(original)
            if source_keys(family, baseline)[1] != source_keys(family, original)[1]:
                cases.append(baseline)
                counts["paired_groups"] += 1
        for x in cases:
            if family == "YarnFlow":
                from generators.YarnFlow.benchmark import is_gold
                if is_gold(x):
                    raise ValueError("A generated source duplicates a test-only analytical benchmark")
            group, key = source_keys(family, x)
            if key in keys:
                counts["duplicates_skipped"] += 1
                continue
            keys.add(key)
            item = Source(x, group, key, ood)
            if opts.verbose:
                print(f"[{idx + 1}/{opts.num}] {family} {key[:8]}", flush=True)
            cacheable = opts.resume and generator.parameters.get("horizon_slots") is None
            item.solution = solve_checked(family, x, opts.time_limit, resume=cacheable)
            counts[item.solution["status"]] += 1
            if item.solution["status"] == "INFEASIBLE":
                if family == "FJSP":
                    _relax_deadlines(item, opts.time_limit)
                else:
                    item.repair = {}
            result.append(item)
    if not result:
        raise ValueError("No new source instances. Try another seed or different physical parameters.")
    return result


def _facts(opts, item, lang, seed, client, counts):
    if opts.family == "YarnNetwork":
        from .network import prompt
        counts["network_template"] += 1
        return prompt(item.instance, lang)
    if opts.family == "YarnFlow":
        from .yarn_flow.wording import generate_question
    else:
        from .common.backtranslation import generate_question
    text, source, _ = generate_question(item.instance, lang, client, opts.nl_mode,
                                        max_attempts=opts.description_attempts,
                                        seed=seed, synonyms=opts.synonyms)
    counts[source] += 1
    return text


_controls = assign_controls


def build(opts: Options):
    opts.validate()
    seed = opts.seed if opts.seed is not None else secrets.randbits(63)
    generator = load_generator(opts.family)(parameters=opts.parameters, seed=seed)
    client = None
    if opts.nl_mode != "template":
        from .common.deepseek import DeepSeekClient
        load_dotenv(ROOT / ".env")
        client = DeepSeekClient.from_env()
        if client is None and opts.nl_mode == "deepseek":
            raise ValueError("Missing DeepSeek configuration for strict mode")
    summary = {"version": __version__, "family": opts.family, "seed": seed, "split_seed": opts.split_seed,
               "parameters": generator.parameters, "requested_sources": opts.num}
    if opts.verbose:
        print(json.dumps(summary, ensure_ascii=False), flush=True)
    counts, tasks, language_sources = Counter(), Counter(), Counter()
    views = []
    with Publication(opts.output_dir, opts.family, opts.write_mode) as out:
        history = append_state(out.folder, opts.family)
        summary["curriculum_offset"] = history.advance(generator)
        items = _sources(opts, generator, out, counts)
        splits = assign_splits(items, opts.split_seed, out.groups, family=opts.family, tiers=history.tiers)
        controls = assign_controls(items, splits, seed, opts.no_error_rate, history)
        for item in items:
            split = splits[item.group]
            info = {"id": item.key, "group": item.group, "family": opts.family, "split": split, "instance": item.instance,
                    "solution": item.solution, "records": {lang: {} for lang in LANGUAGES}}
            for lang in LANGUAGES:
                wording_seed = int(digest([seed, item.group, lang])[:12], 16)
                facts = _facts(opts, item, lang, wording_seed, client, language_sources)
                # Real conflicts are never labeled as ordinary schedules, even on a modeling-only run.
                for task in (("infeasibility",) if item.repair is not None else opts.tasks):
                    variants = ("main",)
                    if task in REPAIRS:
                        variants = ("full", "local") if opts.repair_format == "both" else (opts.repair_format,)
                    task_seed = int(digest([seed, item.key, task])[:12], 16)
                    for variant in variants:
                        if item.repair is not None:
                            prompt, answer = _diagnosis(item, facts, lang)
                        else:
                            prompt, answer = make_turn(opts.family, task, item.instance, item.solution, lang,
                                                       facts, task_seed, local=variant == "local",
                                                       no_error=(item.key, task) in controls, held_out=split != "train")
                        turns = None
                        if task in ("modeling", "schedule"):
                            turns = dialogue(opts.family, lang, task, prompt, answer, item.solution, item.instance)
                        row = record(opts.family, item.group, item.key, task, lang, variant, prompt, answer,
                                     messages=turns, level=difficulty(opts.family, item.instance))
                        out.add(task, lang, split, row)
                        info["records"][lang][task if variant == "main" else f"{task}_{variant}"] = row["id"]
                        tasks[task] += 1
            if opts.examples is not None and item.repair is None:
                views.append(info)
        if opts.dry_run:
            from .common.dataset_io import audit_family
            _, _, totals = audit_family(out.folder, verify=True)
        else:
            totals = out.commit()
    summary.update(sources=dict(counts), added_by_task=dict(tasks), records_by_split=dict(totals),
                   question_sources=dict(language_sources), dry_run=opts.dry_run)
    if opts.examples is not None:
        opts.examples.mkdir(parents=True)
        for info in views:
            with (opts.examples / f"{info['id']}.json").open("x", encoding="utf-8") as stream:
                json.dump(info, stream, ensure_ascii=False, indent=2, allow_nan=False)
    if opts.report is not None:
        opts.report.parent.mkdir(parents=True, exist_ok=True)
        with opts.report.open("x", encoding="utf-8") as stream:
            json.dump(summary, stream, ensure_ascii=False, indent=2, allow_nan=False)
    return summary
