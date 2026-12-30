"""Seven-machine sampling, language, calendar counterfactuals and repair evidence."""

import copy
import json
import random
import unittest
from unittest.mock import Mock

from ortools.sat.python import cp_model

from fjsp_forge.common.deepseek import DeepSeekError
from fjsp_forge.yarn_flow.modeling import STAGES, solve_flow_instance, validate_flow_solution
from fjsp_forge.yarn_flow.program import build_standalone_flow_code, parse_instance_from_code
from fjsp_forge.yarn_flow.texts import flow_mathematical_model, flow_prompt, from_physical_ir, physical_ir
from fjsp_forge.yarn_flow.wording import clarification, generate_question, validate_question
from generators.YarnFlow.Generator import Generator, generate_instances, without_breaks
from generators.YarnFlow.code_repairs import _rules
from generators.YarnFlow.corrections import make_example
from generators.YarnFlow.infeasibility import _change, source_diagnosis


def sample(**options):
    return Generator(options, seed=20261217).generate_instance()


class YarnSamplerTests(unittest.TestCase):
    def test_sampling_grid_and_per_edge_precedence(self):
        p = dict(tier="transfer", quantity_kg_range=[3.1, 5.7], branch_a_fixed_percent=60,
                 blend_ratio=[3, 2], iti_minutes_range=[1, 4], transfer_delay_minutes=1,
                 stage_rates_kg_per_hour={"stage1": [18, 30]}, stage_rate_choices_kg_per_hour=[48],
                 buffer_capacity_kg=3, output_buffer_capacity_kg={"stage1": 2.3},
                 input_buffer_capacity_kg={"stage2": 1.4}, merge_input_buffer_capacity_kg={"branch_a": 1.2},
                 minimum_branch_startup_kg={"branch_a": 0.5, "branch_b": 0.2},
                 edge_overrides={"stage1->stage2": {"transfer_delay_minutes": 0, "transit_capacity_kg": 1,
                                                   "transport_rate_kg_per_hour": 12}})
        samples = list(generate_instances(10, 28, p))
        self.assertEqual(samples, list(generate_instances(10, 28, p)))
        self.assertGreater(len({x["lot"]["quantity_kg"] for x in samples}), 1)
        for x in samples:
            self.assertEqual(x["split"]["mode"], "fixed")
            self.assertEqual(x["split"]["branch_a_fixed_percent"], 60)
            self.assertEqual(x["merge"]["blend_ratio"], {"branch_a_parts": 3, "branch_b_parts": 2})
            self.assertIn(x["lot"]["quantity_kg"], [3.5, 4, 4.5, 5, 5.5])
            self.assertIn(x["iti"]["min_start_lag_minutes"], range(1, 5))
            self.assertIn(x["stages"]["stage1"]["rate_kg_per_hour"], [18, 24, 30])
            self.assertEqual(x["stages"]["stage2"]["rate_kg_per_hour"], 48)
            self.assertEqual(x["stages"]["stage1"]["output_buffer_capacity_kg"], 2.3)
            self.assertEqual(x["stages"]["stage2"]["input_buffer_capacity_kg"], 1.4)
            self.assertEqual(x["merge"]["input_buffer_capacity_kg"], {"branch_a": 1.2, "branch_b": 3})
            self.assertEqual(x["merge"]["minimum_branch_startup_kg"], p["minimum_branch_startup_kg"])
            self.assertEqual(x["edges"][0]["transfer_delay_minutes"], 0)
            self.assertEqual(x["edges"][1]["transfer_delay_minutes"], 1)
            self.assertEqual(x["edges"][0]["transport_rate_kg_per_hour"], 12)
            self.assertEqual(x["edges"][0]["transit_capacity_kg"], 1)

    def test_calendar_sampling_manual_priority_and_pairing(self):
        p = dict(shift_calendar_probability=1, break_count_range=2, break_duration_range=3,
                 working_period_range=5, downtime_probability=1, downtime_machine_ratio_range=0.5,
                 downtime_windows_per_machine=2, downtime_duration_range=1, downtime_start_range=[2, 7],
                 release_time_range=3, setup_probability=1, setup_time_range=1, restart_time_range=2,
                 machine_available_from={"stage2": 3}, shared_resources={"operators": 3})
        x = sample(**p)
        self.assertEqual(x["pause_policy"], "calendar_only")
        self.assertEqual(x["shift_calendar"], [[5, 8], [13, 16]])
        self.assertEqual(x["release_time_minutes"], 3)
        self.assertEqual(x["setup_times"], dict.fromkeys(STAGES, 1))
        self.assertEqual(x["restart_times"], dict.fromkeys(STAGES, 2))
        self.assertEqual(len(x["downtimes"]), 4)
        for a, b in x["downtimes"].values():
            self.assertTrue(2 <= a[0] < a[1] < b[0] <= 7)
        original = copy.deepcopy(x)
        paired = without_breaks(x)
        self.assertEqual(physical_ir(paired), dict(physical_ir(x), shift_calendar=[]))
        self.assertEqual(x, original)
        self.assertEqual(paired, sample(**p, shift_calendar=[]))
        manual = sample(**p, shift_calendar=[], downtimes={}, setup_times={}, restart_times={})
        self.assertFalse(any(manual[k] for k in ("shift_calendar", "downtimes", "setup_times", "restart_times")))

    def test_invalid_override_maps_and_impossible_ranges(self):
        for p in ({"pause_policy": "sometimes"}, {"shift_calendar": [[5, 5]]},
                  {"stage_rates_kg_per_hour": {"stage2": [12, 31]}},
                  {"setup_times": {"stage3": 2}}, {"setup_probability": True},
                  {"shared_resources": {"operators": 0}}, {"shared_resources": {"transport_rate_kg_per_hour": 19}},
                  {"edge_overrides": {"stage1->stage5": {}}}, {"blend_ratio": [2, 0]},
                  {"quantity_kg_range": [2.1, 2.1]}, {"branch_a_fixed_percent": 0},
                  {"minimum_branch_startup_kg": {"branch_a": 1}}, {"deadline_minutes": -1},
                  {"downtime_probability": 1, "downtime_windows_per_machine": 2, "downtime_start_range": [1, 1]}):
            with self.subTest(p=p), self.assertRaises(ValueError):
                sample(**p)

    def test_automatic_bound_never_appears_in_prediction_targets(self):
        x = sample(shift_calendar=[[20, 25]], due_date_minutes=60)
        ir = physical_ir(x)
        self.assertIsNone(ir["horizon_slots"])
        self.assertEqual(from_physical_ir(ir), ir)
        self.assertEqual(parse_instance_from_code(build_standalone_flow_code(x)), ir)
        other = dict(x, horizon_slots=1234567, _auto_bound=1234567)
        self.assertEqual(physical_ir(other), ir)
        for lang in ("en", "zh"):
            for render in (flow_prompt, flow_mathematical_model, build_standalone_flow_code):
                self.assertEqual(render(other, lang), render(x, lang))
                self.assertNotIn("1234567", render(x, lang))
                self.assertIn("1234567", render(sample(horizon_slots=1234567), lang))
        for seed in range(12):
            changed, ask, _, _ = _change(other, random.Random(seed), True, False, finish=60)
            self.assertEqual(changed["iti"], other["iti"])
            self.assertNotIn("1234567", ask)
        self.assertEqual(without_breaks(sample(horizon_slots=80))["horizon_slots"], 80)


class YarnWordingTests(unittest.TestCase):
    def setUp(self):
        self.x = sample(tier="transport", shift_calendar=[[7, 9]], downtimes={"stage1": [[10, 12]]},
                        stage_rates_kg_per_hour={"stage1": 42, "stage2": 60},
                        setup_times={"stage2": 1}, restart_times={"stage5": 2}, allow_anticipatory_setup=False,
                        shared_resources={"operators": 2, "transport_rate_kg_per_hour": 96},
                        dispatch_during_downtime=False, due_date_minutes=53, deadline_minutes=80,
                        secondary_objective="inventory")

    def test_templates_preserve_keyed_facts_and_reject_swapped_assignments(self):
        other = copy.deepcopy(self.x)
        other["stages"]["stage1"]["rate_kg_per_hour"] = 60
        other["stages"]["stage2"]["rate_kg_per_hour"] = 42
        for lang in ("en", "zh"):
            styles = set()
            for i in range(20):
                text, source, _ = generate_question(self.x, lang, seed=i, synonyms=6)
                self.assertEqual(source, "template")
                self.assertEqual(validate_question(text, physical_ir(self.x), lang), (True, []))
                self.assertFalse(validate_question(text, other, lang)[0])
                self.assertFalse(validate_question(text.replace("[7,9)", "[7,10)"), self.x, lang)[0])
                styles.add(text.splitlines()[0])
            self.assertEqual(len(styles), 4)
            equation = flow_mathematical_model(self.x, lang)
            for term in (r"\sum_s z_{s,t}\le 2", r"C_5\le 80", r"\sum_e d_{e,t}\le 96/6", r"C_5-53"):
                self.assertIn(term, equation)

    def test_critic_after_each_revision_and_each_substitution(self):
        text = flow_prompt(self.x, "en")
        client = Mock()
        client.complete.side_effect = [text.replace("[7,9)", "[7,10)"), text, "Incomplete Instance: check",
                                       text, "Complete Instance", "Complete Instance"]
        response, source, _ = generate_question(self.x, "en", client, "deepseek", synonyms=3)
        self.assertEqual(client.complete.call_count, 6)
        self.assertEqual(source, "deepseek")
        self.assertNotEqual(response, text)
        client.complete.side_effect = [text, "Complete Instance", "not approved"]
        with self.assertRaises(DeepSeekError):
            generate_question(self.x, "en", client, "deepseek", max_attempts=1, synonyms=1)
        client.complete.side_effect = DeepSeekError("offline")
        self.assertEqual(generate_question(self.x, "en", client, "auto", max_attempts=1)[1], "template-fallback")

    def test_clarification_preserves_the_source_and_hides_the_requested_value(self):
        for seed in range(15):
            zh, answer = clarification(self.x, "zh", seed)
            en, _ = clarification(self.x, "en", seed)
            body = json.loads(zh.splitlines()[-1])
            self.assertEqual(body, json.loads(en.splitlines()[-1]))
            self.assertEqual(json.dumps(body).count('"?"'), 1)
            self.assertIsNone(body["horizon_slots"])
            self.assertIn("请", answer)


class YarnEvidenceTests(unittest.TestCase):
    def test_partial_dose_witness_remains_excluded_under_either_flag_assignment(self):
        x = sample(quantity_kg=0.4, stage_rates_kg_per_hour=dict.fromkeys(STAGES, 30),
                   iti_minutes=1, minimum_branch_startup_kg=0.1, horizon_slots=8, pause_policy="flexible")
        plan = solve_flow_instance(x)
        self.assertEqual(validate_flow_solution(x, plan), (True, []))
        rule = next(r for r in _rules(x, plan, False) if "R[s]*p" in r.correct)
        self.assertEqual(rule.candidate, "m.add(q[s][t] == R[s]*p)")
        dose = min(round(10 * d["kg"]) for d in plan["processing_kg_per_slot"]["stage1"])
        for op, status in (("old", cp_model.OPTIMAL), ("new", cp_model.INFEASIBLE)):
            model = cp_model.CpModel()
            flag = model.new_bool_var("p")
            model.add(dose >= flag)
            model.add(dose >= 5 * flag if op == "old" else dose == 5 * flag)
            self.assertEqual(cp_model.CpSolver().solve(model), status)

    def test_calendar_repairs_do_not_require_an_uninterrupted_span(self):
        x = sample(quantity_kg=2, iti_minutes=2, stage_rates_kg_per_hour=dict.fromkeys(STAGES, 24),
                   minimum_branch_startup_kg=0.1, shift_calendar=[[4, 6]], setup_times={"stage1": 1},
                   restart_times={"stage1": 1}, release_time_minutes=1, shared_resources={"operators": 1},
                   due_date_minutes=11, deadline_minutes=20, secondary_objective="restarts")
        schedule = solve_flow_instance(x)
        self.assertEqual(schedule["status"], "OPTIMAL")
        self.assertEqual(validate_flow_solution(physical_ir(x), schedule), (True, []))
        candidates = _rules(x, schedule, False)
        self.assertFalse(any("sum(running" in r.correct for r in candidates))
        self.assertTrue(any("release" in r.correct for r in candidates))
        self.assertTrue(any("deadline_minutes" in r.correct for r in candidates))
        for seed in range(15):
            make_example("code_repair", x, schedule, "zh", seed)
        conflict = dict(x, deadline_minutes=5)
        self.assertEqual(solve_flow_instance(conflict)["status"], "INFEASIBLE")
        _, answer = source_diagnosis(conflict, "", "zh")
        self.assertIn("硬截止", answer)
        self.assertNotIn("规划期", answer)

    def test_structural_conflict_has_an_arithmetic_certificate_without_deadline(self):
        x = sample(quantity_kg=2, blend_ratio=[2, 1], minimum_branch_startup_kg=0.1)
        self.assertEqual(solve_flow_instance(x)["status"], "INFEASIBLE")
        _, answer = source_diagnosis(x, "", "en")
        self.assertIn("20 quanta", answer)
        self.assertIn("2:1", answer)
        self.assertNotIn("horizon", answer)


if __name__ == "__main__":
    unittest.main()
