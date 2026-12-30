"""Cross-check net work clocks, operation boundaries, and replanning history."""

import ast
import copy
import random
import unittest

from fjsp_forge.common.backtranslation import validate_question
from fjsp_forge.common.execution import _execute_verified_python
from fjsp_forge.fjsp.modeling import (
    build_python_code, parse_instance_from_code, parse_program_output, run_generated_program,
    solve_cp_model, solve_frozen_schedule, validate_schedule, work_segments,
)
from fjsp_forge.fjsp.schema import PAUSE_POLICIES, physical_ir
from fjsp_forge.fjsp.texts import STYLE_COUNT, build_mathematical_model, build_question_body
from generators.FJSP import code_repairs, corrections, infeasibility
from generators.FJSP.Generator import Generator, without_breaks


def shop(**overrides):
    params = dict(preset="basic", num_jobs=1, num_machines=1, operations_per_job=1,
                  release_time_range=5, processing_time_range=10, shift_calendar=[[8, 13]])
    gen = Generator(params | overrides, seed=42)
    gen.generate_instance()
    return gen.instance


class ShopCalendarTests(unittest.TestCase):
    def both(self, x, objective):
        state = "OPTIMAL" if objective is not None else "INFEASIBLE"
        self.assertEqual(solve_cp_model(x, 5, 1)[:2], (state, objective))
        programs = [build_python_code(x, language) for language in ("en", "zh")]
        self.assertEqual(*[ast.dump(ast.parse(program)) for program in programs])
        self.assertEqual(parse_instance_from_code(programs[1]), physical_ir(x))
        result = run_generated_program(programs[1], "shop-calendar")
        self.assertEqual((result["status"], result["objective_value"]), (state, objective))
        if objective is not None:
            self.assertEqual(validate_schedule(x, result), [])
        return result

    def test_resume_example_and_legacy_strict_semantics(self):
        x = shop()
        self.assertEqual(x["pause_policy"], "calendar_only")
        row = self.both(x, 20)["schedule"][0]
        self.assertEqual(work_segments(x, row), [(5, 8), (13, 20)])
        self.assertEqual(solve_cp_model(without_breaks(x), 5, 1)[1], 15)
        self.both(dict(x, pause_policy="non_interruptible"), 23)
        del x["pause_policy"]
        self.both(x, 23)
        self.assertNotIn("pause_policy", physical_ir(x))
        self.assertNotIn("pause_policy", build_python_code(x))
        self.assertIn("不可中断", build_question_body(x, "zh"))
        self.assertIn(r"I_o\cap D_m=\varnothing", build_mathematical_model(x))

    def test_overlapping_windows_both_setup_and_processing(self):
        # Work 5-6 (setup), 10-13 (setup), then 13-15 and 17-21 (processing).
        x = shop(setup_probability=1, setup_time_range=4, processing_time_range=6,
                 shift_calendar=[[6, 9], [15, 17]], downtimes={"M1": [[8, 10], [6, 7]]})
        row = self.both(x, 21)["schedule"][0]
        self.assertEqual(work_segments(x, row), [(5, 6), (10, 15), (17, 21)])
        self.assertEqual(solve_cp_model(without_breaks(x), 5, 1)[1], 18)
        x["jobs"][0]["deadline"] = 20
        self.both(x, None)
        x["jobs"][0].update(deadline=21, due=19)
        self.both(dict(x, objective="total_tardiness"), 2)

    def test_boundaries_cannot_hide_idle_or_blocked_ticks(self):
        x = shop(processing_time_range=3)
        result = self.both(x, 8)
        for a, b in ((5, 13), (5, 9), (8, 16), (5, 14)):
            bad = copy.deepcopy(result)
            bad["schedule"][0].update(start=a, end=b)
            bad.update(makespan=b, objective_value=b)
            self.assertTrue(validate_schedule(x, bad))
        x = shop(release_time_range=8, processing_time_range=3)
        self.assertEqual(solve_frozen_schedule(x, None, 0)["schedule"][0]["start"], 13)
        result = solve_frozen_schedule(x, None, 0)
        result["schedule"][0]["segments"] = [[8, 11]]
        self.assertTrue(validate_schedule(x, result))

    def test_machine_specific_calendar_can_change_the_optimal_assignment(self):
        x = shop(num_machines=2, eligible_machines_per_operation=2, shift_calendar=[[8, 10]],
                 downtimes={"M1": [[7, 12]]})
        x["jobs"][0]["operations"][0]["eligible"] = {"M1": 8, "M2": 9}
        row = self.both(x, 16)["schedule"][0]
        self.assertEqual(row["machine"], "M2")
        self.assertEqual(work_segments(x, row), [(5, 8), (10, 16)])
        self.assertEqual(infeasibility.deadline_bounds(x)[0].earliest, 16)

    def test_calendar_deadline_certificate_accounts_for_work_already_done(self):
        x = shop()
        plan = solve_frozen_schedule(x, None, 0)
        self.assertEqual(infeasibility.deadline_bounds(x)[0].earliest, 20)
        self.assertEqual(infeasibility.deadline_bounds(without_breaks(x))[0].earliest, 15)
        for lang in ("zh", "en"):
            _, proof = corrections.make_example("infeasibility", x, plan, lang, 2)
            self.assertIn("J1-O1=20", proof)
            self.assertIn("CP-SAT", proof)
        # A machine already closed at release can delay later operations too.
        y = shop(operations_per_job=2, shift_calendar=[[0, 6], [5, 9], [17, 20]])
        self.assertEqual(infeasibility.deadline_bounds(y)[0].earliest, 32)
        self.assertEqual(solve_cp_model(y, 3, 1)[:2], ("OPTIMAL", 32))

    def test_flexible_pauses_allow_interleaving_but_keep_the_machine(self):
        # The urgent second job must run in [1,2); the first must yield that tick.
        x = shop(num_jobs=2, shift_calendar=[], release_time_range=0, processing_time_range=4,
                 deadlines={"J1": 5, "J2": 2}, pause_policy="flexible")
        x["jobs"][1]["release"] = 1
        x["jobs"][1]["operations"][0]["eligible"]["M1"] = 1
        s = self.both(x, 5)
        self.assertEqual(s["schedule"][0]["segments"], [[0, 1], [2, 5]])
        for corrupt in (None, [], [[0, 1], [1, 4]], [[0, 2], [1, 5]], [[0, True], [2, 5]]):
            changed = copy.deepcopy(s)
            changed["schedule"][0]["segments"] = corrupt
            self.assertTrue(validate_schedule(x, changed))
        self.assertTrue(validate_schedule(dict(x, shift_calendar=[[2, 3]]), s))
        for policy in ("non_interruptible", "calendar_only"):
            self.assertEqual(solve_cp_model(dict(x, pause_policy=policy), 5, 1)[0], "INFEASIBLE")
        x.update(fixtures=["F1"], fixture_capacities={"F1": 1})
        for job in x["jobs"]:
            job["operations"][0]["fixture"] = "F1"
        self.assertIn("fixture capacity exceeded for F1", validate_schedule(x, s))
        self.both(x, None)

    def test_freeze_started_work_and_completed_operations(self):
        for policy in ("calendar_only", "flexible"):
            x = shop(pause_policy=policy, operations_per_job=2, num_machines=2,
                     eligible_machines_per_operation=2)
            base = solve_frozen_schedule(x, None, 0)
            original = copy.deepcopy(base)
            first, second = base["schedule"]
            self.assertEqual((first["end"], second["end"]), (20, 30))
            y = dict(x, downtimes={second["machine"]: [[24, 26]]})
            adjusted = solve_frozen_schedule(y, base, 23)
            done, running = adjusted["schedule"]
            self.assertEqual(done, first)
            self.assertEqual((running["machine"], running["start"], running["end"]), (second["machine"], 20, 32))
            self.assertEqual(work_segments(y, running), [(20, 24), (26, 32)])
            self.assertEqual(base, original)
            self.assertEqual(solve_frozen_schedule(y, base, 0)["makespan"], 30)
            self.assertEqual(solve_frozen_schedule(y, base["schedule"], 20)["makespan"], 30)
        with self.assertRaises(ValueError):
            solve_frozen_schedule(x, base, -1)
        with self.assertRaises(ValueError):
            solve_frozen_schedule(x, base["schedule"] * 2, 21)

    def test_frozen_flexible_preserves_voluntary_gaps(self):
        x = shop(pause_policy="flexible", release_time_range=0, processing_time_range=5,
                 shift_calendar=[[5, 7]])
        history = [{"operation": "J1-O1", "machine": "M1", "start": 0, "end": 7,
                    "segments": [[0, 1], [3, 7]]}]
        revised = solve_frozen_schedule(x, history, 4)
        self.assertEqual(revised["schedule"][0]["segments"], [[0, 1], [3, 5], [7, 9]])
        self.assertEqual(solve_frozen_schedule(x, [], 50)["makespan"], 55)

    def test_calendar_aware_repair_has_a_real_counterexample(self):
        x = physical_ir(shop())
        broken = corrections.apply_fault(x, "change_pause_policy", random.Random(1))
        self.assertEqual(broken["pause_policy"], "non_interruptible")
        self.assertEqual(solve_cp_model(broken, 5, 1)[1], 23)
        fault = "count_closure_as_work"
        code, wrong, _, _ = code_repairs._render(x, "zh", 3, fault)
        result = parse_program_output(_execute_verified_python(wrong, "calendar-counterexample"))
        self.assertEqual(result["objective_value"], 15)
        self.assertTrue(validate_schedule(x, result))
        evidence = code_repairs._witness(x, result, fault)
        self.assertIn("5 working ticks", evidence[1])
        repaired = parse_program_output(_execute_verified_python(code, "calendar-repaired"))
        self.assertEqual(repaired["objective_value"], 20)
        self.assertIsNone(code_repairs._witness(x, repaired, fault))

    def test_policy_text_is_mandatory_and_bilingual(self):
        for policy in PAUSE_POLICIES:
            x = shop(pause_policy=policy)
            for lang in ("zh", "en"):
                math = build_mathematical_model(x, lang)
                self.assertEqual("W_o" in math, policy != "non_interruptible")
                for style in range(STYLE_COUNT):
                    prompt = build_question_body(dict(x, question_style=style), lang)
                    self.assertEqual(validate_question(prompt, x, lang), (True, []))
                    other = "calendar_only" if policy != "calendar_only" else "flexible"
                    self.assertFalse(validate_question(prompt, dict(x, pause_policy=other), lang)[0])
        for bad in (None, False, "pause", [], {}):
            with self.assertRaises(ValueError):
                Generator({"pause_policy": bad})
            with self.assertRaises(ValueError):
                physical_ir(dict(x, pause_policy=bad))


if __name__ == "__main__":
    unittest.main()
