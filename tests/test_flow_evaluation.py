from __future__ import annotations

import io
import json
import shutil
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from fjsp_forge.yarn_flow.modeling import solve_flow_instance
from generators.YarnFlow.Generator import default_flow_instance
from scripts import evaluate_flow_predictions as evaluation
from scripts.evaluate_flow_predictions import evaluate, load_examples, score


class FlowPredictionEvaluationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.instance = default_flow_instance("evaluation", 102, tier="basic", quantity_kg=20)
        cls.result = solve_flow_instance(cls.instance, 10)
        if cls.result["status"] != "OPTIMAL":
            raise RuntimeError(cls.result)
        cls.example = {
            "family": "YarnFlow", "id": "evaluation", "split": "test", "instance": cls.instance,
            "solution": cls.result, "records": {"en": {t: t for t in evaluation.TASKS}, "zh": {"modeling": "model_zh"}},
        }
        cls.rows = [evaluation._reference(cls.example, task, task, "en") for task in evaluation.TASKS]

    def scratch(self):
        directory = Path(__file__).resolve().parents[1] / ".tmp" / f"eval-test-{uuid4().hex}"
        directory.mkdir(parents=True)
        self.addCleanup(shutil.rmtree, directory)
        return directory

    def test_reference_answers_score_without_running_submitted_programs(self):
        for row, metric in zip(self.rows, ("canonical_ast", "exact_ir", "optimal")):
            report = evaluate([row], {row["id"]: row["completion"]})
            self.assertEqual(report["overall"]["count"], 1)
            self.assertEqual(report["overall"][metric], 1.0)
            if row["metadata"]["task_family"] in ("schedule", "modeling"):
                self.assertEqual(report["overall"]["feasible"], 1.0)
            if row["metadata"]["task_family"] == "modeling":
                self.assertEqual(report["overall"]["joint_match"], 1.0)
                self.assertNotIn("solver_wall_time_seconds", evaluation._block(row["completion"], "json"))

    def test_modeling_requires_single_blocks_and_does_not_run_user_code(self):
        row = self.rows[0]
        completion = row["completion"]
        changed = completion.replace(evaluation._block(completion, "python"), 'raise SystemExit("must not execute")\n')
        with patch("subprocess.Popen", side_effect=AssertionError("unexpected subprocess")):
            result = score(row, changed)
        self.assertEqual((result["parsed"], result["canonical_ast"], result["optimal"], result["joint_match"]), (1, 0, 1, 0))
        for extra in ("```python\npass\n```", "```json\n{}\n```"):
            self.assertEqual(score(row, completion + "\n" + extra)["parsed"], 0)
        invalid_schedule = completion.replace(evaluation._block(completion, "json"), "{}\n")
        self.assertEqual(score(row, invalid_schedule)["joint_match"], 0)
        self.assertEqual(score(row, completion.replace("## Schedule", "## Missing"))["four_sections"], 0)

    def test_nonoptimal_feasible_schedule_is_scored_with_gap(self):
        row = json.loads(json.dumps(self.rows[2]))
        row["metadata"]["instance"]["horizon_slots"] += 1
        schedule = json.loads(row["completion"])
        for field in ("processing_kg_per_slot", "departures_kg_per_slot", "stage5_consumption_by_branch_kg_per_slot"):
            for entries in schedule[field].values():
                for entry in entries:
                    entry["slot"] += 1
        schedule["first_processing_slot"] = {
            stage: slot + 1 for stage, slot in schedule["first_processing_slot"].items()
        }
        schedule["objective"] += 1
        schedule["completion_time_minutes"] += self.instance["slot_minutes"]
        for answer in (schedule, {"schedule": schedule, "verification": {"optimal": True}}):
            report = score(row, json.dumps(answer))
            self.assertEqual(report["feasible"], 1)
            self.assertEqual(report["optimal"], 0)
            self.assertAlmostEqual(report["objective_gap"], 1 / self.result["objective"])

    def test_malformed_duplicates_and_unknown_ids_do_not_get_credit(self):
        for answer in ('{"x":0, "x":1}', '{"x":NaN}', '{"x":1e999}', '[]', '{'):
            self.assertEqual(score(self.rows[1], answer)["parsed"], 0)
        row = self.rows[1]
        report = evaluate([row], {"physical_ir": "{}"})
        self.assertEqual(report["overall"]["count"], 1)
        self.assertEqual(report["overall"]["parsed"], 1)
        self.assertEqual(report["overall"]["exact_ir"], 0)
        with self.assertRaisesRegex(ValueError, "held-out split"):
            evaluate([row], {"other": "{}"})
        with self.assertRaisesRegex(ValueError, "one task family"):
            evaluate(self.rows, {row["id"]: row["completion"] for row in self.rows})

    def test_false_optimality_claim_and_missing_predictions_score_zero(self):
        row = self.rows[2]
        forged = json.loads(row["completion"])
        forged["processing_kg_per_slot"]["stage1"] = []
        other = dict(row, id="second")
        report = evaluate([row, other], {row["id"]: json.dumps(forged)})
        self.assertEqual(report["overall"]["answered"], 0.5)
        self.assertEqual(report["overall"]["feasible"], 0)
        self.assertEqual(report["overall"]["optimal"], 0)
        self.assertIsNone(report["overall"]["objective_gap"])

    def test_recursive_examples_select_record_not_source_or_training_ids(self):
        directory = self.scratch()
        nested = directory / "nested"
        nested.mkdir()
        source = nested / "one.json"
        source.write_text(json.dumps(self.example), encoding="utf-8")
        train = dict(self.example, id="train_case", split="train", records={"zh": {"modeling": "train_id"}})
        (directory / "train.json").write_text(json.dumps(train), encoding="utf-8")
        kwargs = {"split": "test", "task": "modeling", "language": "zh"}
        rows = load_examples([directory], **kwargs)
        self.assertEqual([r["id"] for r in rows], ["model_zh"])
        self.assertEqual(score(rows[0], rows[0]["completion"])["joint_match"], 1)
        with self.assertRaisesRegex(ValueError, "held-out"):
            load_examples([source], **dict(kwargs, split="train"))
        with self.assertRaisesRegex(ValueError, "duplicate example"):
            load_examples([directory, source], **kwargs)
        with self.assertRaisesRegex(ValueError, "held-out"):
            evaluate(rows, {"train_id": ""})
        with self.assertRaisesRegex(ValueError, "held-out"):
            evaluate(rows, {self.example["id"]: ""})
        corrupt = dict(self.example, solution=dict(self.result, objective=self.result["objective"] - 1))
        source.write_text(json.dumps(corrupt), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "reference schedule"):
            load_examples([source], **kwargs)

    def test_multiple_files_cli_self_check_and_real_predictions(self):
        root = self.scratch()
        first = root / "one.json"
        first.write_text(json.dumps(self.example), encoding="utf-8")
        second = root / "two.json"
        second.write_text(json.dumps(dict(self.example, id="val", split="val")), encoding="utf-8")
        args = ["--examples", str(first), str(second), "--language", "en", "--split", "test", "--task", "schedule"]
        path = root / "predictions.jsonl"
        outer = json.dumps({"id": "schedule", "completion": self.rows[2]["completion"]}) + "\n"
        path.write_text(outer, encoding="utf-8")
        for options in (["--self-check"], ["--predictions", str(path)]):
            with redirect_stdout(io.StringIO()) as output:
                evaluation.main(args + options)
            result = json.loads(output.getvalue())
            self.assertEqual(result["reference_self_check"], options[0] == "--self-check")
            self.assertEqual(result["by_tier"]["basic"]["optimal"], 1)
        path.write_text(outer + outer, encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "unique"):
            evaluation.read_predictions(path)

    def test_fjsp_zero_total_tardiness_has_no_division_by_zero(self):
        instance = {
            "machines": ["M1"], "time_unit": "minute", "objective": "total_tardiness",
            "jobs": [{"name": "J1", "release": 0, "due": 2, "operations": [{"name": "J1-O1",
                      "eligible": {"M1": 2}, "setup": {"M1": 0}, "fixture": None}]}],
        }
        solution = {"status": "OPTIMAL", "time_unit": "minute", "objective_type": "total_tardiness",
                    "objective_value": 0, "makespan": 2,
                    "schedule": [{"operation": "J1-O1", "machine": "M1", "start": 0, "end": 2}]}
        example = {"family": "FJSP", "instance": instance, "solution": solution}
        row = evaluation._reference(example, "fj", "schedule", "zh")
        correct = score(row, row["completion"])
        self.assertEqual(correct["optimal"], 1)
        self.assertIsNone(correct["objective_gap"])
        late = dict(solution, makespan=3, objective_value=1, schedule=[dict(solution["schedule"][0], start=1, end=3)])
        report = score(row, json.dumps(late))
        self.assertEqual((report["feasible"], report["optimal"], report["absolute_gap"]), (1, 0, 1))
        self.assertIsNone(report["objective_gap"])
        self.assertEqual(score(row, json.dumps(dict(late, objective_value=0)))["feasible"], 0)


if __name__ == "__main__":
    unittest.main()
