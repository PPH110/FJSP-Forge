from __future__ import annotations

import copy
import io
import json
import math
import shutil
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from fjsp_forge.yarn_flow.modeling import EDGES, STAGES, solve_flow_instance, validate_flow_solution
from scripts import build_flow_gold_benchmark as benchmark


class AnalyticGoldTests(unittest.TestCase):
    def new_output(self):
        scratch = Path(__file__).resolve().parents[1] / ".tmp" / f"gold-test-{uuid4().hex}"
        scratch.mkdir(parents=True)
        self.addCleanup(shutil.rmtree, scratch)
        return scratch / "generated_data" / "YarnFlow" / "benchmark"

    def test_cases_are_frozen_and_distinct(self):
        cases = benchmark.gold_cases()
        self.assertEqual(len(cases), 25)
        self.assertEqual(len({case["source_instance_fingerprint"] for case in cases}), 25)
        self.assertTrue(all(case["split"] == "gold_test_only" for case in cases))
        self.assertEqual([case["expected_completion_minutes"] for case in cases], [
            72, 132, 172, 112, 152, 154, 74, 134, 174, 114, 104, 164, 84,
            144, 184, 74, 114, 174, 94, 154, 144, 84, 124, 184, 104,
        ])

    def test_original_gold_physical_inputs_are_preserved(self):
        for index, case in enumerate(benchmark.gold_cases()):
            with self.subTest(case=case["id"]):
                instance = case["instance"]
                capacity = (2, 12, 14, 16, 18)[index // 5]
                original_periods = 5 + index % 5
                quantity = capacity * original_periods
                delay_minutes = 10 * (index % 3)
                iti_minutes = 10 + delay_minutes + 10 * (index % 2)
                self.assertEqual(instance["slot_minutes"], 1)
                self.assertEqual(instance["mass_quantum_kg"], 0.1)
                self.assertEqual(instance["lot"]["quantity_kg"], quantity)
                for stage_id, stage in instance["stages"].items():
                    self.assertEqual(stage["rate_kg_per_hour"], capacity * 6)
                    if stage_id not in {"stage1", "stage5"}:
                        self.assertEqual(stage["input_buffer_capacity_kg"], quantity)
                    if stage_id != "stage5":
                        self.assertEqual(stage["output_buffer_capacity_kg"], quantity)
                self.assertEqual({(e["source"], e["target"]) for e in instance["edges"]}, set(EDGES))
                for edge in instance["edges"]:
                    self.assertEqual(edge["transfer_delay_minutes"], delay_minutes)
                    self.assertEqual(edge["transit_capacity_kg"], quantity)
                    self.assertIsNone(edge["transport_rate_kg_per_hour"])
                self.assertEqual(instance["iti"]["min_start_lag_minutes"], iti_minutes)
                self.assertEqual(instance["split"], {"mode": "fixed", "branch_a_min_percent": 50,
                                                     "branch_a_max_percent": 50, "branch_a_fixed_percent": 50})
                self.assertEqual(instance["merge"]["minimum_branch_startup_kg"], {"branch_a": 1, "branch_b": 1})
                self.assertEqual(instance["merge"]["input_buffer_capacity_kg"], {"branch_a": quantity, "branch_b": quantity})
                self.assertEqual(instance["merge"]["startup_threshold_kg"], 0)
                self.assertIsNone(instance["merge"]["blend_ratio"])
                old_finish_minutes = original_periods * 10 + max(10 + delay_minutes, iti_minutes) + 3 * (10 + delay_minutes)
                self.assertEqual(instance["horizon_slots"], old_finish_minutes + 20)
                self.assertEqual(case["expected_completion_minutes"], case["expected_completion_slots"])
                self.assertEqual(case["oracle"]["feeder_fill_slots"], math.ceil(20 / capacity))

    def test_every_gold_full_rate_witness_meets_its_analytic_bound(self):
        for case in benchmark.gold_cases():
            with self.subTest(case=case["id"]):
                result = benchmark.gold_analytical_witness(case["instance"])
                self.assertEqual(result["status"], "FEASIBLE")
                self.assertEqual(result["objective"], case["expected_completion_slots"])
                self.assertEqual(validate_flow_solution(case["instance"], result), (True, []))

    def test_small_fine_grid_cases_match_the_same_feeder_warmup_bound(self):
        # A compact 10 kg, 60 kg/h lot avoids running long-horizon gold examples
        # in every regression job. Publication still solves every full case.
        source = benchmark.gold_cases()[0]["instance"]
        for lag in (0, 1, 2):
            with self.subTest(lag=lag):
                instance = copy.deepcopy(source)
                for stage in STAGES:
                    instance["stages"][stage]["rate_kg_per_hour"] = 60
                for edge in instance["edges"]:
                    edge["transfer_delay_minutes"] = lag
                instance["iti"]["min_start_lag_minutes"] = 1 + lag
                expected = 10 + (1 + lag) + 3 * (1 + lag) + 1
                instance["horizon_slots"] = expected
                result = solve_flow_instance(instance, 5)
                self.assertEqual(result["status"], "OPTIMAL")
                self.assertEqual(result["objective"], expected)
                self.assertTrue(validate_flow_solution(instance, result)[0])

    def test_reserved_inputs_ignore_ids_language_horizon_and_redundant_bounds(self):
        cases = benchmark.gold_cases()
        for case in cases:
            instance = copy.deepcopy(case["instance"])
            instance["horizon_slots"] += 5
            instance["tier"] = "other"
            instance["instance_id"] = "alternate"
            instance["edges"].reverse()
            instance["split"]["branch_a_min_percent"] = 40
            instance["lot"]["quantity_kg"] = float(instance["lot"]["quantity_kg"])
            self.assertTrue(benchmark.is_gold(instance))
            instance["iti"]["min_start_lag_minutes"] += 1
            self.assertFalse(benchmark.is_gold(instance))

    def test_only_a_test_benchmark_destination_is_allowed(self):
        for output in ("generated_data/YarnFlow/modeling", "generated_data/YarnFlow/train", "benchmark"):
            with self.subTest(output=output), redirect_stderr(io.StringIO()), patch.object(benchmark, "gold_cases") as builder:
                with self.assertRaises(SystemExit):
                    benchmark.main(["--output-dir", output])
                builder.assert_not_called()

    def test_existing_gold_directory_is_never_overwritten(self):
        output = self.new_output()
        output.mkdir(parents=True)
        with redirect_stderr(io.StringIO()) as error, patch.object(benchmark, "gold_cases") as builder:
            with self.assertRaises(SystemExit):
                benchmark.main(["--output-dir", str(output)])
            self.assertIn("overwrite", error.getvalue())
            builder.assert_not_called()

    def test_both_formulations_must_prove_the_analytic_optimum_before_writing(self):
        case = benchmark.gold_cases()[0]
        valid = benchmark.gold_analytical_witness(case["instance"])
        optimal = dict(valid, status="OPTIMAL")
        output = self.new_output()
        with redirect_stderr(io.StringIO()), patch.object(benchmark, "gold_cases", return_value=[case]), patch.object(
            benchmark, "solve_flow_instance", return_value=optimal
        ) as reference, patch.object(benchmark, "execute_flow_target", return_value=valid) as target:
            with self.assertRaisesRegex(SystemExit, "standalone analytic oracle mismatch"):
                benchmark.main(["--output-dir", str(output)])
            reference.assert_called_once_with(case["instance"], 120.0)
            target.assert_called_once_with(case["instance"], "gold:gold_001", time_limit_seconds=120.0)
        self.assertFalse(output.exists())

    def test_publication_contains_only_test_conversations_for_each_language(self):
        output = self.new_output()
        with redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()), patch.object(benchmark, "verify_case") as verify:
            self.assertEqual(benchmark.main(["--output-dir", str(output)]), 0)
            self.assertEqual(verify.call_count, 25)
        self.assertEqual(sorted(f.relative_to(output).as_posix() for f in output.rglob("*") if f.is_file()),
                         ["en/test.jsonl", "zh/test.jsonl"])
        all_ids = set()
        cases = benchmark.gold_cases()
        for lang in ("zh", "en"):
            rows = [json.loads(line) for line in (output / lang / "test.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(rows), 25)
            for row, case in zip(rows, cases):
                self.assertEqual(set(row), {"id", "messages"})
                self.assertEqual([turn["role"] for turn in row["messages"]], ["user", "assistant"])
                prompt, answer = [turn["content"] for turn in row["messages"]]
                self.assertNotIn("CP-SAT", prompt)
                self.assertIn("下界" if lang == "zh" else "lower bound", answer)
                self.assertIn(str(case["expected_completion_minutes"]), answer)
                all_ids.add(row["id"])
        self.assertEqual(len(all_ids), 50)


if __name__ == "__main__":
    unittest.main()
