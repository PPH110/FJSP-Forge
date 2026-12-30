"""End-to-end tests for the standalone yarn source and bilingual solvers."""

import ast
import copy
import json
import re
import unittest

from generators.YarnFlow.Generator import CURRICULUM_TIERS, Generator, default_flow_instance, generate_instances
from fjsp_forge.yarn_flow.modeling import (
    EDGES, SCHEMA_VERSION, STAGES, execute_flow_target, flow_completion_lower_bound,
    solve_flow_instance, starter_feasible_schedule, validate_flow_instance, validate_flow_solution,
)
from fjsp_forge.yarn_flow.program import build_standalone_flow_code, parse_instance_from_code
from fjsp_forge.yarn_flow.texts import flow_mathematical_model, flow_prompt, from_physical_ir, physical_ir


class YarnSourceTests(unittest.TestCase):
    def test_same_dataset_seed_five_tiers_and_checked_witnesses(self):
        for profile, masses in (("iid", {20, 30, 40}), ("ood", {60, 80})):
            params = {"profile": profile}
            batch = list(generate_instances(15, 71, params))
            self.assertEqual(batch, list(generate_instances(15, 71, params)))
            self.assertEqual([x["tier"] for x in batch], list(CURRICULUM_TIERS) * 3)
            self.assertEqual({x["lot"]["quantity_kg"] for x in batch}, masses)
            for x in batch:
                self.assertEqual((x["schema_version"], x["slot_minutes"], x["mass_quantum_kg"]),
                                 (SCHEMA_VERSION, 1, 0.1))
                self.assertEqual((len(x["stages"]), len(x["edges"])), (7, 7))
                witness = starter_feasible_schedule(x)
                self.assertEqual(validate_flow_solution(x, witness), (True, []))
                self.assertLessEqual(flow_completion_lower_bound(x), witness["objective"])
                self.assertEqual(x, default_flow_instance(x["instance_id"], x["seed"], tier=x["tier"],
                                                         profile=profile, quantity_kg=x["lot"]["quantity_kg"]))

    def test_custom_inputs_preserve_zeroes_and_independent_assumptions(self):
        p = {"quantity_kg": 2, "stage_rates_kg_per_hour": {s: 24 for s in STAGES}, "iti_minutes": 0,
             "tier": "transport", "transfer_delay_minutes": 0, "transport_rate_kg_per_hour": 24,
             "startup_threshold_kg": 0, "minimum_branch_startup_kg": 0,
             "machines_can_pause_between_slots": True, "require_pipeline_overlap": False,
             "require_parallel_branches": False}
        generator = Generator(p, 0)
        x = generator.generate_instance()
        self.assertIs(x, generator.instance)
        self.assertEqual(x["iti"]["min_start_lag_minutes"], 0)
        self.assertEqual(x["merge"]["startup_threshold_kg"], 0)
        self.assertTrue(all(e["transfer_delay_minutes"] == 0 for e in x["edges"]))
        self.assertEqual(set(x["stages"]), set(STAGES))
        self.assertEqual([(e["source"], e["target"]) for e in x["edges"]], list(EDGES))
        self.assertIn("允许设备", flow_mathematical_model(x, "zh"))
        self.assertIn("不要求同时加工", flow_prompt(x, "zh"))
        self.assertNotEqual(x["seed"], generator.generate_instance()["seed"])

    def test_rejects_unknown_fields_bad_grid_and_invalid_types(self):
        for p in ({"mystery": 1}, {"profile": "unknown"}, {"tier": "none"}, {"slot_minutes": 10},
                  {"mass_quantum_kg": 1}, {"quantity_kg": 20.15}, {"quantity_kg": True}, {"quantity_kg": 20.1},
                  {"stage_rates_kg_per_hour": {"stage8": 36}}, {"stage_rates_kg_per_hour": {"stage1": 31}},
                  {"transfer_delay_minutes": -1}, {"iti_minutes": False}, {"require_parallel_branches": 1},
                  {"buffer_capacity_kg": 0}, {"transport_rate_kg_per_hour": 5.9999999999}):
            with self.subTest(p=p), self.assertRaises(ValueError):
                Generator(p, 3).generate_instance()

    def test_small_custom_lots_and_fractional_split(self):
        for x in generate_instances(5, 7, {"quantity_kg": 2}):
            self.assertEqual(validate_flow_solution(x, starter_feasible_schedule(x)), (True, []))
        x = default_flow_instance("fractional", 19, tier="transfer", quantity_kg=20.1)
        witness = starter_feasible_schedule(x)
        self.assertEqual((witness["branch_a_total_kg"], witness["branch_b_total_kg"]), (10.1, 10.0))


class YarnTrainingTests(unittest.TestCase):
    def setUp(self):
        self.x = default_flow_instance("must-not-appear", 178596106)

    def test_physical_ir_is_complete_independent_and_answer_free(self):
        source = copy.deepcopy(self.x)
        source["solution"] = {"objective": 55}
        source["lot"]["id"] = "secret-lot"
        source["stages"]["stage1"]["seed"] = 12345
        ir = physical_ir(source)
        self.assertNotRegex(json.dumps(ir), r'must-not-appear|secret-lot|"seed"|"tier"|"solution"')
        recovered = from_physical_ir(json.loads(json.dumps(ir)))
        self.assertEqual(ir, recovered)
        self.assertEqual(flow_prompt(self.x, "zh"), flow_prompt(ir, "zh"))
        self.assertEqual(validate_flow_solution(recovered, starter_feasible_schedule(self.x)), (True, []))
        recovered["stages"]["stage1"]["rate_kg_per_hour"] += 6
        self.assertNotEqual(ir["stages"], recovered["stages"])
        with self.assertRaises(ValueError):
            from_physical_ir(dict(ir, seed=1))

    def test_factual_prompts_math_and_localized_code(self):
        code = {}
        for language in ("en", "zh"):
            facts = flow_prompt(self.x, language)
            self.assertNotRegex(facts, r"请报告|请给出|给出程序|Provide a mathematical model|Report the slot-by-slot|Input -")
            model = flow_mathematical_model(self.x, language)
            self.assertIn("$$\n", model)
            self.assertIn("库存平衡" if language == "zh" else "Inventory balance", model)
            code[language] = build_standalone_flow_code(self.x, language)
            self.assertEqual(parse_instance_from_code(code[language]), physical_ir(self.x))
            comments = [s for s in code[language].splitlines() if s.lstrip().startswith("#")]
            self.assertTrue(comments)
            for line in comments:
                self.assertEqual(bool(re.search(r"[\u4e00-\u9fff]", line)), language == "zh")
        self.assertEqual(ast.dump(ast.parse(code["en"])), ast.dump(ast.parse(code["zh"])))

    def test_extraction_is_static_and_validates_the_template(self):
        code = build_standalone_flow_code(self.x, "zh", time_limit_seconds=5)
        self.assertEqual(parse_instance_from_code(code), physical_ir(self.x))
        altered = code.replace("m.minimize(", "m.maximize(")
        self.assertEqual(parse_instance_from_code(altered, verify_template=False), physical_ir(self.x))
        for bad in (altered, code + "\nINSTANCE = {}", code.replace("json.loads(", "not_a_literal("),
                    code + "\nraise RuntimeError('not executed')"):
            with self.assertRaises(ValueError):
                parse_instance_from_code(bad)

    def test_time_limits_only_change_the_declared_search_budget(self):
        canonical = build_standalone_flow_code(self.x)
        for limit in (0.25, 10, 120.0, 180):
            with self.subTest(limit=limit):
                en = build_standalone_flow_code(self.x, "en", time_limit_seconds=limit)
                zh = build_standalone_flow_code(self.x, "zh", time_limit_seconds=limit)
                self.assertEqual(en, canonical.replace("max_time_in_seconds = 120.0",
                                                       f"max_time_in_seconds = {float(limit)!r}"))
                self.assertEqual(ast.dump(ast.parse(en)), ast.dump(ast.parse(zh)))
                self.assertEqual(parse_instance_from_code(zh), physical_ir(self.x))
        for invalid in (True, 0, -1, float("nan"), float("inf")):
            with self.subTest(limit=invalid), self.assertRaises(ValueError):
                build_standalone_flow_code(self.x, time_limit_seconds=invalid)

    def test_independent_solvers_and_infeasible_input_pair(self):
        reference = solve_flow_instance(self.x, 15)
        target = execute_flow_target(self.x, "yarn-test", "zh", time_limit_seconds=15)
        for output in (reference, target):
            self.assertEqual((output["status"], output["objective"]), ("OPTIMAL", 55))
            self.assertEqual(validate_flow_solution(self.x, output), (True, []))
        self.x["merge"]["input_buffer_capacity_kg"]["branch_a"] = 0.9
        validate_flow_instance(self.x)
        self.assertEqual(solve_flow_instance(self.x, 15)["status"], "INFEASIBLE")
        self.assertFalse(validate_flow_solution(self.x, reference)[0])
        self.x["merge"]["input_buffer_capacity_kg"]["branch_a"] = 1.0
        fixed = solve_flow_instance(self.x, 15)
        self.assertEqual(validate_flow_solution(self.x, fixed), (True, []))
        self.assertEqual(fixed["objective"], 55)


if __name__ == "__main__":
    unittest.main()
