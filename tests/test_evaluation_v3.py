"""Regression and CP-SAT integration checks for held-out evaluation."""

import copy
import json
import unittest
from unittest.mock import patch

from fjsp_forge.common.dataset_io import record
from fjsp_forge.common.dialogue import dialogue
from fjsp_forge.common.evaluation import apply_patch, block, score
from fjsp_forge.common.splitting import source_keys
from fjsp_forge.common.training import make_turn
from scripts import build_generalization_suite as suite
from scripts import evaluate_flow_predictions as ev
from tests.support import scratch


def auxiliary(task, target, *, prompt="question", variant="main"):
    return {"id": task, "completion": target, "prompt": prompt,
            "metadata": {"task_family": task, "family": "FJSP", "language": "en",
                         "tier": "basic", "variant": variant}}


def json_block(data):
    return f"Evidence.\n\n```json\n{json.dumps(data)}\n```"


class ScoringTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.x = {"time_unit": "minute", "machines": ["M1", "M2"], "objective": "makespan",
                 "jobs": [{"name": "J1", "release": 1, "due": None, "operations": [
                     {"name": "J1-O1", "eligible": {"M1": 2, "M2": 2}, "setup": {"M1": 0, "M2": 0},
                      "fixture": None}]}]}
        cls.solution = {"status": "OPTIMAL", "time_unit": "minute", "objective_type": "makespan",
                        "objective_value": 3, "makespan": 3,
                        "schedule": [{"operation": "J1-O1", "machine": "M1", "start": 1, "end": 3}]}
        cls.row = ev._reference({"family": "FJSP", "instance": cls.x, "solution": cls.solution},
                                "shop", "modeling", "en")
        cls.answer = cls.row["completion"]

    def test_unparseable_or_missing_code_does_not_hide_a_valid_plan(self):
        code = block(self.answer, "python")
        for answer in (self.answer.replace(code, "not valid =\n"), self.answer.replace("```python", "```unknown")):
            result = score(self.row, answer)
            self.assertEqual((result["code_syntax"], result["schedule_parsed"], result["optimal"],
                              result["joint_match"]), (0, 1, 1, 0))

    def test_nonsense_sections_and_reversed_constraint_do_not_pass(self):
        missing_math = "## Mathematical model\n\n1=2\n\n## Solver code" + self.answer.split("## Solver code")[1]
        wrong_claim = self.answer.split("## Explanation")[0] + "## Explanation\n\nImpossible."
        for answer in (missing_math, wrong_claim):
            result = score(self.row, answer)
            self.assertEqual(result["optimal"], 1)
            self.assertEqual(result["canonical_ast"], 1)
            self.assertEqual(result["joint_match"], 0)
        self.assertEqual(score(self.row, missing_math)["equation_recall"], 0)
        self.assertEqual(score(self.row, wrong_claim)["explanation_reference_match"], 0)
        altered = self.answer.replace(r"\ge", r"\le", 1)
        self.assertEqual(score(self.row, altered)["joint_match"], 0)

    def test_execution_is_opt_in_and_checks_the_approved_instance(self):
        self.assertIsNone(score(self.row, self.answer)["execution_success"])
        with patch("subprocess.Popen", side_effect=AssertionError("free code reached solver")):
            changed = self.answer.replace(block(self.answer, "python"), "pass\n")
            result = score(self.row, changed, execute=True)
            self.assertEqual((result["execution_success"], result["code_syntax"]), (0, 1))
        result = score(self.row, self.answer, execute=True, time_limit=10)
        self.assertEqual((result["execution_success"], result["execution_optimal"], result["joint_match"]), (1, 1, 1))

    def test_equivalent_optimum_requires_matching_explanation(self):
        other = copy.deepcopy(self.solution)
        other["schedule"][0]["machine"] = "M2"
        answer = ev.render_modeling("FJSP", self.x, other, "en")
        result = score(self.row, answer)
        self.assertEqual((result["optimal"], result["exact_completion"], result["joint_match"]), (1, 0, 1))
        mismatch = self.answer.replace(block(self.answer, "json"), block(answer, "json"))
        self.assertEqual(score(self.row, mismatch)["joint_match"], 0)

    def test_diagnosis_and_clarification_are_separate_from_prose_matches(self):
        no = auxiliary("infeasibility", "Infeasible. Repair the conflicting constraint.")
        yes = dict(no, id="yes", completion="Feasible. No change required.")
        metrics = ev.evaluate([no, yes], {no["id"]: "Infeasible. A longer shift is feasible."})["overall"]
        self.assertEqual((metrics["diagnosis_correct"], metrics["infeasible_recall"], metrics["feasible_recall"]),
                         (0.5, 1, 0))
        row = auxiliary("clarification", "What is the processing duration of J1-O1 on M1?")
        result = score(row, "Please provide the processing time of J1-O1 on M10.")
        self.assertEqual((result["asks_question"], result["missing_id_recall"]), (1, 0.5))
        self.assertEqual(score(row, "Assume 5 minutes.")["clarification_reference_match"], 0)

    def test_correction_scores_effective_edits_and_no_error_controls(self):
        candidate = {"a/b": {"~key": [1, 2]}}
        edit = [{"op": "replace", "path": "/a~1b/~0key/1", "value": 3}]
        self.assertEqual(apply_patch(candidate, edit), {"a/b": {"~key": [1, 3]}})
        self.assertEqual(candidate["a/b"]["~key"], [1, 2])
        alt = [{"op": "replace", "path": "/a~1b/~0key", "value": [1, 3]}]
        for task in ("data_repair", "schedule_repair"):
            row = auxiliary(task, json_block(edit), prompt=json_block(candidate), variant="local")
            self.assertEqual(score(row, json_block(alt))["repair_success"], 1)
            control = dict(row, completion=json_block([]))
            self.assertEqual(score(control, json_block(edit))["unnecessary_change"], 1)
            self.assertEqual(score(row, "not a patch")["correct_repair"], 0)
            full = auxiliary(task, json_block(candidate), prompt=json_block(candidate), variant="full")
            self.assertEqual(score(full, json_block(candidate))["control_preserved"], 1)
        row = auxiliary("code_repair", "```python\nx = 2\n```", prompt="```python\nx = 1\n```", variant="full")
        self.assertEqual(score(row, "```python\nx=2 # fixed\n```")["repair_success"], 1)
        self.assertEqual(score(row, row["prompt"])["correct_repair"], 0)

    def test_bank_loads_checked_tool_turns_and_rejects_training(self):
        with scratch() as root:
            group, key = source_keys("FJSP", self.x)
            for task in ("modeling", "schedule"):
                for lang in ("en", "zh"):
                    q, a = make_turn("FJSP", task, self.x, self.solution, lang, "facts", 1)
                    turns = dialogue("FJSP", lang, task, q, a, self.solution, self.x)
                    raw = record("FJSP", group, key, task, lang, "main", q, a, messages=turns, level="basic")
                    path = root / "FJSP" / task / lang / "test.jsonl"
                    path.parent.mkdir(parents=True)
                    path.write_text(json.dumps(raw) + "\n", encoding="utf-8")
                opts = dict(family="FJSP", task=task, language="zh")
                with self.assertRaises(ValueError):
                    ev.load_bank(root, **opts, split="train")
                rows = ev.load_bank(root, **opts, split="test")
                report = ev.evaluate(rows, ev.read_predictions(path))["overall"]
                self.assertEqual((report["optimal"], report["tool_exchange_consistent"]), (1, 1))
                turns[2]["content"] = "{}"
                mismatch = score(rows[0], turns)
                self.assertEqual((mismatch["optimal"], mismatch["tool_exchange_consistent"]), (1, 0))
                if task == "modeling":
                    self.assertEqual(mismatch["joint_match"], 0)


class SuiteTests(unittest.TestCase):
    def test_real_boundary_fault_calendar_and_isolation(self):
        with scratch() as root:
            output = root / "suite"
            info = suite.build(output, axes=("boundary", "fault", "calendar"))
            self.assertEqual(info["records_by_axis"], {"boundary": 4, "fault": 4, "calendar": 12})
            prompts = output / "prompts.jsonl"
            for line in prompts.read_text(encoding="utf-8").splitlines():
                self.assertEqual(set(json.loads(line)), {"id", "family", "language", "task", "prompt"})
            opts = dict(family="FJSP", task="infeasibility", language="zh", split="ood_test")
            rows = suite.load_suite(output, **opts)
            self.assertEqual({r["completion"][:2] for r in rows}, {"可行", "不可"})
            check = ev.evaluate(rows, {rows[0]["id"]: rows[0]["completion"]})["by_axis"]["boundary"]
            self.assertEqual((check["diagnosis_correct"], check["pair_pass_rate"]), (0.5, 0))
            fault = suite.load_suite(output, **dict(opts, task="code_repair"))
            check = ev.evaluate(fault, {r["id"]: r["completion"] for r in fault})["by_axis"]["fault"]
            self.assertEqual((check["correct_repair"], check["control_preserved"]), (1, 1))
            flow = suite.load_suite(output, **dict(opts, family="YarnFlow", task="modeling"))
            self.assertEqual(len(flow), 2)
            self.assertEqual(flow[0]["metadata"]["group"], flow[1]["metadata"]["group"])
            self.assertNotEqual(flow[0]["metadata"]["key"], flow[1]["metadata"]["key"])
            self.assertGreater(flow[1]["metadata"]["optimum"], flow[0]["metadata"]["optimum"])
            with patch.object(suite, "_bank_keys", return_value=({rows[0]["metadata"]["group"]}, set())):
                with self.assertRaisesRegex(ValueError, "overlaps"):
                    suite.load_suite(output, **opts)
            with self.assertRaises(FileExistsError):
                suite.build(output)
            prompts.write_text("{}\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "mismatch"):
                suite.load_suite(output, **opts)

    def test_rejects_invalid_build_modes_before_solving(self):
        with scratch() as root:
            for options in ({"axes": []}, {"axes": ["wording", "wording"]}, {"num": 0}, {"time_limit": 0}):
                with self.assertRaises(ValueError):
                    suite.build(root / "suite", **options)
            with self.assertRaises(ValueError):
                suite.build(root / "generated_data" / "suite")

    def test_scale_and_topology_preserve_other_inputs(self):
        small, large = (x for _, x, _ in suite._cases("scale", 55))
        self.assertEqual(small["jobs"], large["jobs"][:3])
        original, changed = (x for _, x, _ in suite._cases("topology", 93))
        self.assertEqual(original["orders"], changed["orders"])
        self.assertNotEqual(original["edges"], changed["edges"])
        self.assertEqual(original["stages"]["S4"], changed["stages"]["S6"])


if __name__ == "__main__":
    unittest.main()
