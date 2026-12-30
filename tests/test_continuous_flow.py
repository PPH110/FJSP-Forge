from __future__ import annotations

import copy
import contextlib
import io
import unittest

from generators.YarnFlow.Generator import default_flow_instance
from fjsp_forge.yarn_flow.texts import build_flow_completion, flow_prompt
from fjsp_forge.yarn_flow.modeling import (
    EDGES,
    STAGES,
    solve_flow_instance,
    validate_flow_instance,
    validate_flow_solution,
)


class ContinuousFlowTests(unittest.TestCase):
    def make_equal_rate_instance(self):
        instance = default_flow_instance("grid_case", 18, tier="basic", quantity_kg=20)
        for stage in STAGES:
            instance["stages"][stage]["rate_kg_per_hour"] = 600
            if stage != "stage1":
                instance["stages"][stage]["input_buffer_capacity_kg"] = 20
            if stage != "stage5":
                instance["stages"][stage]["output_buffer_capacity_kg"] = 20
        for edge in instance["edges"]:
            edge["transport_rate_kg_per_hour"] = None
            edge["transit_capacity_kg"] = 20
            edge["transfer_delay_minutes"] = 0
        instance["iti"]["min_start_lag_minutes"] = 1
        instance["split"] = {
            "mode": "fixed",
            "branch_a_min_percent": 50,
            "branch_a_max_percent": 50,
            "branch_a_fixed_percent": 50,
        }
        instance["merge"]["input_buffer_capacity_kg"] = {
            "branch_a": 20,
            "branch_b": 20,
        }
        instance["horizon_slots"] = 24
        return instance

    def solve(self, instance):
        result = solve_flow_instance(instance, time_limit_seconds=10)
        self.assertEqual(result["status"], "OPTIMAL", result)
        valid, errors = validate_flow_solution(instance, result)
        self.assertTrue(valid, errors)
        return result

    def test_exact_mass_conservation_fixed_split_and_simple_pipeline(self):
        result = self.solve(self.make_equal_rate_instance())
        self.assertEqual(result["branch_a_total_kg"], 10)
        self.assertEqual(result["branch_b_total_kg"], 10)
        self.assertEqual(result["completion_time_minutes"], 6)

    def test_iti_is_independent_from_edge_transfer_delay(self):
        base = self.make_equal_rate_instance()
        base_result = self.solve(base)
        changed_iti = copy.deepcopy(base)
        changed_iti["iti"]["min_start_lag_minutes"] = 3
        changed_result = self.solve(changed_iti)
        self.assertGreaterEqual(
            changed_result["first_processing_slot"]["stage2"],
            changed_result["first_processing_slot"]["stage1"] + 3,
        )
        self.assertGreaterEqual(
            changed_result["completion_time_minutes"],
            base_result["completion_time_minutes"],
        )

        delayed_edge = copy.deepcopy(base)
        next(edge for edge in delayed_edge["edges"] if edge["source"] == "stage1")[
            "transfer_delay_minutes"
        ] = 2
        delayed_result = self.solve(delayed_edge)
        self.assertGreaterEqual(
            delayed_result["completion_time_minutes"],
            base_result["completion_time_minutes"],
        )

    def test_zero_capacity_cross_route_edge_is_infeasible(self):
        instance = self.make_equal_rate_instance()
        instance["stages"]["branch_b_stage3"]["rate_kg_per_hour"] = 0
        with self.assertRaises(ValueError):
            validate_flow_instance(instance)

    def test_non_grid_rate_is_rejected_instead_of_rounded_up(self):
        instance = self.make_equal_rate_instance()
        instance["stages"]["stage1"]["rate_kg_per_hour"] = 61
        with self.assertRaisesRegex(ValueError, "not exactly representable"):
            validate_flow_instance(instance)

    def test_checker_rejects_mass_loss_and_over_rate(self):
        instance = self.make_equal_rate_instance()
        result = self.solve(instance)
        corrupted = copy.deepcopy(result)
        corrupted["processing_kg_per_slot"]["stage5"][0]["kg"] += 1
        valid, errors = validate_flow_solution(instance, corrupted)
        self.assertFalse(valid)
        self.assertTrue(errors)

    def test_checker_rejects_per_slot_stage5_merge_mismatch(self):
        instance = self.make_equal_rate_instance()
        result = self.solve(instance)
        corrupted = copy.deepcopy(result)
        process_rows = corrupted["processing_kg_per_slot"]["stage5"]
        a_rows = corrupted["stage5_consumption_by_branch_kg_per_slot"][
            "branch_a_stage4"
        ]
        b_rows = corrupted["stage5_consumption_by_branch_kg_per_slot"][
            "branch_b_stage4"
        ]
        self.assertGreaterEqual(len(process_rows), 2)
        self.assertGreaterEqual(len(a_rows), 1)
        self.assertGreaterEqual(len(b_rows), 1)
        first_slot = process_rows[0]["slot"]
        second_slot = process_rows[-1]["slot"]
        self.assertNotEqual(first_slot, second_slot)
        corrupted["stage5_consumption_by_branch_kg_per_slot"][
            "branch_a_stage4"
        ] = [
            ({"slot": second_slot, "kg": 10.0} if row["slot"] == second_slot else row)
            for row in a_rows
            if row["slot"] != first_slot
        ]
        valid, errors = validate_flow_solution(instance, corrupted)
        self.assertFalse(valid)
        self.assertTrue(any("merged flow mismatch" in error for error in errors))

    def test_checker_rejects_duplicate_out_of_range_and_negative_rows(self):
        instance = self.make_equal_rate_instance()
        result = self.solve(instance)
        for corrupt in (
            {"slot": 0, "kg": 1},
            {"slot": 24, "kg": 1},
            {"slot": 1, "kg": -1},
        ):
            changed = copy.deepcopy(result)
            changed["processing_kg_per_slot"]["stage1"].append(corrupt)
            valid, errors = validate_flow_solution(instance, changed)
            self.assertFalse(valid, (corrupt, errors))

    def test_negative_buffer_capacity_is_rejected(self):
        instance = self.make_equal_rate_instance()
        instance["stages"]["stage2"]["input_buffer_capacity_kg"] = -1
        with self.assertRaisesRegex(ValueError, "must be positive"):
            validate_flow_instance(instance)

    def test_prompt_and_target_include_units_and_branch_binding(self):
        instance = self.make_equal_rate_instance()
        prompt = flow_prompt(instance, "zh")
        completion = build_flow_completion(instance)
        self.assertIn("kg/小时", prompt)
        self.assertIn("ITI", prompt)
        self.assertIn("不允许跨支线流转", prompt)
        self.assertIn("物料总量守恒", prompt)
        self.assertIn("def solve_flow(", completion)
        self.assertNotIn("from fjsp_forge", completion)

    def test_embedded_cp_sat_program_is_self_contained_and_validates_output(self):
        instance = self.make_equal_rate_instance()
        completion = build_flow_completion(instance)
        code = completion.split("```python\n", 1)[1].rsplit("\n```", 1)[0]
        self.assertNotIn("from fjsp_forge", code)
        namespace = {"__name__": "embedded_flow_test"}
        with contextlib.redirect_stdout(io.StringIO()):
            exec(compile(code, "<embedded-flow-test>", "exec"), namespace)
        output = namespace["RESULT"]
        self.assertEqual(output["status"], "OPTIMAL")
        self.assertTrue(validate_flow_solution(instance, output)[0])

    def test_zero_delay_does_not_allow_new_mass_to_cross_same_slot(self):
        instance = self.make_equal_rate_instance()
        result = self.solve(instance)
        starts = result["first_processing_slot"]
        self.assertGreaterEqual(starts["stage2"], starts["stage1"] + 1)
        self.assertGreaterEqual(starts["branch_a_stage3"], starts["stage2"] + 1)
        self.assertGreaterEqual(starts["branch_a_stage4"], starts["branch_a_stage3"] + 1)
        self.assertGreaterEqual(starts["stage5"], starts["branch_a_stage4"] + 1)
        self.assertLess(starts["stage2"], max(row["slot"] for row in result["processing_kg_per_slot"]["stage1"]) + 1)

    def test_rate_increase_cannot_worsen_optimum(self):
        instance = self.make_equal_rate_instance()
        baseline = self.solve(instance)
        faster = copy.deepcopy(instance)
        faster["stages"]["stage5"]["rate_kg_per_hour"] = 1200
        self.assertLessEqual(self.solve(faster)["objective"], baseline["objective"])

    def test_solver_and_checker_enforce_no_interruption(self):
        instance = self.make_equal_rate_instance()
        result = self.solve(instance)
        for rows in result["processing_kg_per_slot"].values():
            slots = [row["slot"] for row in rows]
            self.assertEqual(slots, list(range(min(slots), max(slots) + 1)))
        changed = copy.deepcopy(result)
        first = changed["processing_kg_per_slot"]["stage1"][0]
        changed["processing_kg_per_slot"]["stage1"].append({"slot": first["slot"] + 4, "kg": first["kg"]})
        changed["processing_kg_per_slot"]["stage1"] = [row for row in changed["processing_kg_per_slot"]["stage1"] if row is not first]
        valid, errors = validate_flow_solution(instance, changed)
        self.assertFalse(valid)
        self.assertTrue(any("interruption" in error for error in errors))

    def test_split_grid_and_fractional_slot_are_rejected(self):
        instance = self.make_equal_rate_instance()
        instance["slot_minutes"] = 10.5
        with self.assertRaises(ValueError):
            validate_flow_instance(instance)
        instance = self.make_equal_rate_instance()
        result = self.solve(instance)
        result["processing_kg_per_slot"]["stage1"][0]["slot"] = 0.5
        self.assertFalse(validate_flow_solution(instance, result)[0])

    def test_output_buffer_can_dispatch_old_stock_and_receive_new_production(self):
        instance = self.make_equal_rate_instance()
        instance["stages"]["stage1"]["output_buffer_capacity_kg"] = 10
        result = self.solve(instance)
        self.assertEqual(result["objective"], 6)

    def test_declared_topology_has_seven_process_edges(self):
        self.assertEqual(len(EDGES), 7)
        self.assertEqual(len(STAGES), 7)


if __name__ == "__main__":
    unittest.main()
