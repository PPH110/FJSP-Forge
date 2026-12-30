from __future__ import annotations

import contextlib
import io
import json
import unittest

from generators.YarnFlow.Generator import default_flow_instance
from fjsp_forge.yarn_flow.modeling import (
    STAGES,
    solve_flow_instance,
    validate_flow_solution,
)
from fjsp_forge.yarn_flow.program import build_standalone_flow_code


class StandaloneFlowProgramTests(unittest.TestCase):
    def run_program(self, instance):
        code = build_standalone_flow_code(instance)
        namespace = {"__name__": "__main__"}
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            exec(compile(code, "<standalone-flow-target>", "exec"), namespace)
        result = json.loads(output.getvalue())
        self.assertEqual(result["status"], "OPTIMAL", result)
        valid, errors = validate_flow_solution(instance, result)
        self.assertTrue(valid, errors)
        return result

    def compare_reference(self, instance):
        reference = solve_flow_instance(instance, time_limit_seconds=20)
        self.assertEqual(reference["status"], "OPTIMAL", reference)
        result = self.run_program(instance)
        self.assertEqual(result["objective"], reference["objective"])
        return result

    def equal_rate_instance(self):
        instance = default_flow_instance("equal-rate", 18, tier="basic", quantity_kg=20)
        for stage in STAGES:
            instance["stages"][stage]["rate_kg_per_hour"] = 600
            if stage not in ("stage1", "stage5"):
                instance["stages"][stage]["input_buffer_capacity_kg"] = 20
            if stage != "stage5":
                instance["stages"][stage]["output_buffer_capacity_kg"] = 20
        for edge in instance["edges"]:
            edge["transfer_delay_minutes"] = 0
            edge["transport_rate_kg_per_hour"] = None
            edge["transit_capacity_kg"] = 20
        instance["iti"]["min_start_lag_minutes"] = 1
        instance["split"] = {
            "mode": "fixed", "branch_a_min_percent": 50,
            "branch_a_max_percent": 50, "branch_a_fixed_percent": 50,
        }
        instance["merge"]["input_buffer_capacity_kg"] = {"branch_a": 20, "branch_b": 20}
        instance["merge"]["startup_threshold_kg"] = 0
        instance["horizon_slots"] = 24
        return instance

    def test_equal_rate_pipeline_finishes_in_six_slots(self):
        result = self.compare_reference(self.equal_rate_instance())
        self.assertEqual(result["objective"], 6)
        self.assertEqual(result["branch_a_total_kg"], 10)
        self.assertEqual(result["branch_b_total_kg"], 10)

    def test_five_tiers_match_reference(self):
        for tier, seed in zip(
            ("basic", "transfer", "buffered", "transport", "blend"),
            (101, 102, 103, 104, 105),
        ):
            with self.subTest(tier=tier, seed=seed):
                self.compare_reference(default_flow_instance(tier, seed, tier=tier, quantity_kg=20))

    def test_non_slot_aligned_delays(self):
        instance = self.equal_rate_instance()
        instance["edges"][0]["transfer_delay_minutes"] = 1.1
        instance["edges"][-1]["transfer_delay_minutes"] = 1
        result = self.compare_reference(instance)
        self.assertGreater(result["objective"], 6)

    def test_completion_in_the_final_horizon_slot(self):
        instance = self.equal_rate_instance()
        instance["horizon_slots"] = 6
        result = self.compare_reference(instance)
        self.assertEqual(result["objective"], 6)

    def test_incompatible_split_and_blend_are_infeasible(self):
        instance = self.equal_rate_instance()
        instance["merge"]["blend_ratio"] = {"branch_a_parts": 3, "branch_b_parts": 2}
        reference = solve_flow_instance(instance, time_limit_seconds=20)
        namespace = {}
        with contextlib.redirect_stdout(io.StringIO()):
            exec(build_standalone_flow_code(instance), namespace)
        self.assertEqual(reference["status"], "INFEASIBLE")
        self.assertEqual(namespace["RESULT"]["status"], "INFEASIBLE")

    def test_pause_option_and_asymmetric_blend(self):
        instance = self.equal_rate_instance()
        instance["assumptions"]["machines_can_pause_between_slots"] = True
        instance["split"] = {
            "mode": "fixed", "branch_a_min_percent": 60,
            "branch_a_max_percent": 60, "branch_a_fixed_percent": 60,
        }
        instance["merge"]["blend_ratio"] = {"branch_a_parts": 3, "branch_b_parts": 2}
        result = self.compare_reference(instance)
        self.assertEqual(result["branch_a_total_kg"], 12)

    def test_targets_are_compact_and_self_contained(self):
        code = build_standalone_flow_code(self.equal_rate_instance())
        self.assertNotIn("import fjsp_forge", code)
        self.assertNotIn("from fjsp_forge", code)
        self.assertLess(len(code), 20000)
        self.assertLessEqual(len(code.splitlines()), 260)
        self.assertGreaterEqual(len(code.splitlines()), 150)

    def test_non_grid_rate_fails_in_target_program(self):
        instance = self.equal_rate_instance()
        instance["stages"]["stage1"]["rate_kg_per_hour"] = 61
        with self.assertRaisesRegex(ValueError, "exactly representable"):
            build_standalone_flow_code(instance)

    def test_invalid_time_limit_is_rejected(self):
        for value in (0, -1, float("inf"), float("nan")):
            with self.subTest(value=value), self.assertRaises(ValueError):
                build_standalone_flow_code(self.equal_rate_instance(), time_limit_seconds=value)


if __name__ == "__main__":
    unittest.main()
