"""Real, small runs that exercise the CLI contract without any published data."""

import ast
import copy
import io
import json
import re
import tokenize
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from fjsp_forge.common.config import ROOT
from fjsp_forge.common.dialogue import assemble, validate_exchange
from fjsp_forge.common.dataset_io import Publication, audit_family, inventory, read_rows, parse_json
from fjsp_forge.common.splitting import assign_splits, source_keys
from fjsp_forge.common.training import HEADINGS, TASKS, physical_ir
from fjsp_forge.loader import load_generator
from fjsp_forge.pipeline import Options, Source, build, solve_checked
from scripts.generate import main
from scripts.mix_training import mix
from tests.support import scratch


def sample(family="FJSP", seed=42, **params):
    generator = load_generator(family)(params, seed=seed)
    generator.generate_instance()
    return generator.instance


class PipelineTests(unittest.TestCase):
    def test_lookup_default_parameters_and_automatic_seeds(self):
        from generators.FJSP.Generator import DEFAULT_PARAMETERS
        with self.assertRaises(ValueError):
            load_generator("FJSP2")
        with patch("scripts.generate.build", return_value={}) as spy, redirect_stdout(io.StringIO()):
            main(["FJSP"])
            options = spy.call_args.args[0]
        self.assertEqual(load_generator(options.family)(options.parameters).parameters, DEFAULT_PARAMETERS)
        self.assertIsNone(options.seed)
        self.assertEqual(sample(), sample())

    def test_lineage_ignores_text_breaks_and_horizon_not_actual_problem(self):
        shop = sample(shift_calendar=[[4, 7]])
        other = dict(shop, shift_calendar=[], context_zh="另外的背景")
        a, b = (source_keys("FJSP", i) for i in (shop, other))
        self.assertEqual(a[0], b[0])
        self.assertNotEqual(a[1], b[1])
        yarn = sample("YarnFlow", horizon_slots=100)
        changed = copy.deepcopy(yarn)
        changed["lot"]["quantity_kg"] = float(yarn["lot"]["quantity_kg"])
        changed["horizon_slots"] += 1
        self.assertEqual(source_keys("YarnFlow", yarn)[0], source_keys("YarnFlow", changed)[0])
        self.assertNotEqual(source_keys("YarnFlow", yarn)[1], source_keys("YarnFlow", changed)[1])
        changed["horizon_slots"] -= 1
        self.assertEqual(source_keys("YarnFlow", yarn), source_keys("YarnFlow", changed))

    def test_new_ood_cannot_be_train_or_reuse_an_iid_case(self):
        item = Source({}, "g", "k", True)
        self.assertEqual(assign_splits([item], 42), {"g": "ood_test"})
        with self.assertRaises(ValueError):
            assign_splits([item], 42, {"g": "val"})
        with self.assertRaises(ValueError):
            assign_splits([item, Source({}, "g", "a")], 42)

    def test_unproven_solve_is_not_a_negative_label(self):
        x = sample()
        for status in ("UNKNOWN", "MODEL_INVALID", "FEASIBLE"):
            with patch("fjsp_forge.fjsp.modeling.solve_cp_model", return_value=(status, 4, 0.1)):
                with self.assertRaisesRegex(RuntimeError, status):
                    solve_checked("FJSP", x)

    def test_strict_json_and_output_guards(self):
        for text in ('{"a":1,"a":2}', 'NaN', '1e999', '-Infinity'):
            with self.assertRaises(ValueError):
                parse_json(text)
        with scratch() as root:
            folder = root / "FJSP"
            folder.mkdir()
            sentinel = folder / "mine.txt"
            sentinel.write_text("keep", encoding="utf-8")
            with self.assertRaises(ValueError):
                Publication(root, "FJSP", "overwrite")
            self.assertEqual(sentinel.read_text(encoding="utf-8"), "keep")
            with self.assertRaises(ValueError):
                Options("FJSP", output_dir=root, examples=root / "my_data").validate()

    def test_infeasible_sources_are_diagnoses_only(self):
        with scratch() as root:
            result = build(Options("FJSP", num=1, seed=71, output_dir=root, tasks=("modeling",), verbose=False,
                                   parameters={"deadlines": {"J1": 0}, "shift_calendar": []}))
            self.assertEqual(result["sources"], {"INFEASIBLE": 1})
            self.assertEqual(result["added_by_task"], {"infeasibility": 2})
            self.assertFalse((root / "FJSP" / "modeling").exists())

    def test_paired_shops_and_repaired_data_are_isolated(self):
        with scratch() as root:
            bank = root / "bank"
            params = {"preset": "basic", "shift_calendar": [[2, 4]], "time_unit": "hour"}
            result = build(Options("FJSP", num=3, seed=6, output_dir=bank, verbose=False,
                                   tasks=("modeling", "physical_ir", "schedule", "data_repair", "clarification"),
                                   parameters=params, synonyms=5, examples=root / "plots", report=root / "report.json"))
            self.assertEqual(result["sources"], {"paired_groups": 3, "OPTIMAL": 6})
            d = bank / "FJSP"
            groups, problems, totals = audit_family(d, verify=True)
            self.assertEqual((len(groups), len(problems)), (3, 6))
            self.assertEqual(totals, {"train": 24, "val": 24, "test": 24})
            self.assertEqual(len(list((root / "plots").glob("*.json"))), 6)
            self.assertTrue(all(p.suffix == ".jsonl" for p in bank.rglob("*") if p.is_file()))
            for path, task, lang, split in inventory(d):
                for row in read_rows(path):
                    self.assertEqual(set(row), {"messages", "id"})
                    self.assertEqual(groups[row["id"].split(".")[1]], split)
                    if task == "modeling":
                        validate_exchange(row["messages"], "FJSP", task, lang)
                        answer = assemble(row["messages"])
                        self.assertEqual(tuple(re.findall(r"^## (.*)$", answer, re.M)), HEADINGS[lang])
                        self.assertIn('"time_unit":"hour"', answer)
            train = mix(bank, languages=("zh",), weights={"modeling": 1, "data_repair": 1})
            self.assertEqual(len(train), 4)
            self.assertEqual({groups[r["id"].split(".")[1]] for r in train}, {"train"})
            bad = d / "data_repair" / "zh" / "train.jsonl"
            bad.write_text(bad.read_text(encoding="utf-8").replace("修正", "非法", 1), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "modified"):
                audit_family(d)

    def test_yarn_hard_horizon_is_never_silently_relaxed(self):
        with scratch() as root:
            opts = Options("YarnFlow", num=1, seed=20261217, output_dir=root, verbose=False,
                           parameters={"horizon_slots": 30})
            result = build(opts)
            self.assertEqual(result["sources"], {"INFEASIBLE": 1})
            self.assertEqual(result["added_by_task"], {"infeasibility": 2})
            row = next(read_rows(root / "YarnFlow/infeasibility/zh/train.jsonl"))
            self.assertIn("30 个时间槽", row["messages"][0]["content"])
            self.assertIn("无解", row["messages"][1]["content"])

    def test_append_dedup_and_failed_overwrite_preserve_current_data(self):
        with scratch() as root:
            opts = Options("FJSP", num=1, seed=7, output_dir=root, verbose=False,
                           parameters={"preset": "basic"}, tasks=("physical_ir",))
            build(opts)
            with self.assertRaises(FileExistsError):
                build(opts)
            opts.write_mode = "append"
            with self.assertRaisesRegex(ValueError, "No new source"):
                build(opts)
            opts.seed = 8
            build(opts)
            target = root / "FJSP/physical_ir/zh/train.jsonl"
            self.assertEqual(len(list(read_rows(target))), 2)
            previous = target.read_bytes()
            opts.write_mode = "overwrite"
            with patch("fjsp_forge.pipeline.make_turn", side_effect=ValueError("interrupted")):
                with self.assertRaisesRegex(ValueError, "interrupted"):
                    build(opts)
            self.assertEqual(target.read_bytes(), previous)
            opts.dry_run = True
            build(opts)
            self.assertEqual(target.read_bytes(), previous)
            build(Options("FJSP", num=1, seed=7, output_dir=root, write_mode="overwrite", verbose=False,
                          parameters={"preset": "basic"}, tasks=("physical_ir",)))
            self.assertEqual(len(list(read_rows(target))), 1)

    def test_all_yarn_tasks_generate_without_published_data(self):
        with scratch() as root:
            result = build(Options("YarnFlow", num=1, seed=20261217, output_dir=root, verbose=False))
            self.assertEqual(set(result["added_by_task"]), set(TASKS))
            self.assertEqual(result["records_by_split"], {"train": 22})
            messages = next(read_rows(root / "YarnFlow/modeling/zh/train.jsonl"))["messages"]
            validate_exchange(messages, "YarnFlow", "modeling", "zh")
            answer = assemble(messages)
            self.assertIn("55 分钟", answer)
            self.assertIn("## 简要说明", answer)

    def test_source_comments_and_docstrings_are_english(self):
        pattern = re.compile(r"[\u4e00-\u9fff]")
        for scope in ("fjsp_forge", "generators", "scripts", "tests", "third_party"):
            for p in (ROOT / scope).rglob("*.py"):
                if ".venv" in p.parts:
                    continue
                source = p.read_text(encoding="utf-8")
                for token in tokenize.generate_tokens(io.StringIO(source).readline):
                    if token.type == tokenize.COMMENT:
                        self.assertNotRegex(token.string, pattern, str(p))
                for node in ast.walk(ast.parse(source)):
                    if isinstance(node, (ast.Module, ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)):
                        self.assertNotRegex(ast.get_docstring(node) or "", pattern, str(p))
