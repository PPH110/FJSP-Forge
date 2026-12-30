"""Offline regression tests for verified FJSP repair examples."""

import ast
import copy
import json
import random
import re
import unittest
from unittest.mock import patch

from fjsp_forge.fjsp.modeling import (
    build_python_code, parse_instance_from_code, run_generated_program, solve_cp_model, validate_schedule,
)
from fjsp_forge.fjsp.schema import physical_ir
from generators.FJSP import code_repairs, corrections, infeasibility
from generators.FJSP.corrections import make_example


def _example():
    return physical_ir({
        "machines": ["M/1", "M2"], "time_unit": "minute", "objective": "total_tardiness",
        "fixtures": ["A~1", "B"], "fixture_capacities": {"A~1": 2, "B": 1},
        "downtimes": {"M/1": [[3, 4]]}, "shift_calendar": [[5, 7]],
        "jobs": [
            {"name": f"J{i}", "release": i, "due": 3 * i, "deadline": 100,
             "operations": [
                 {"name": f"J{i}-O1", "eligible": {"M/1": 3, "M2": 2}, "setup": {"M/1": 1}, "fixture": "A~1"},
                 {"name": f"J{i}-O2", "eligible": {"M/1": 4}, "fixture": "B"},
             ]} for i in (1, 2, 3)
        ],
    })


def _block(text, language="json"):
    matches = re.findall(r"```" + language + r"\n(.*?)\n```", text, re.S)
    if len(matches) != 1:
        raise AssertionError("Expected one answer block")
    return json.loads(matches[0]) if language == "json" else matches[0]


def _apply(candidate, edits):
    """Independent JSON Patch reader for the add/remove/replace subset."""
    result = copy.deepcopy(candidate)
    for edit in edits:
        where = result
        keys = [k.replace("~1", "/").replace("~0", "~") for k in edit["path"].split("/")[1:]]
        for key in keys[:-1]:
            where = where[int(key) if isinstance(where, list) else key]
        last = int(keys[-1]) if isinstance(where, list) else keys[-1]
        if edit["op"] == "remove":
            del where[last]
        elif edit["op"] in ("replace", "add"):
            where[last] = edit["value"]
        else:
            raise AssertionError(edit)
    return result


class FjspRepairTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.x = _example()
        cls.solution = run_generated_program(build_python_code(cls.x), "fjsp-repair-source")
        if cls.solution["status"] != "OPTIMAL" or validate_schedule(cls.x, cls.solution):
            raise AssertionError("Invalid test source")

    def test_all_fourteen_data_faults_are_solvable_and_exactly_reversible(self):
        seen = set()
        for objective in ("total_tardiness", "makespan"):
            x = _example()
            x["objective"] = objective
            if objective == "makespan":
                for job in x["jobs"]:
                    job["due"] = None
            immutable = copy.deepcopy(x)
            for kind in corrections.applicable_faults(x):
                with self.subTest(kind=kind, objective=objective):
                    candidate = corrections.apply_fault(x, kind, random.Random(21))
                    self.assertNotEqual(candidate, x)
                    self.assertEqual(x, immutable)
                    self.assertEqual(solve_cp_model(candidate, time_limit=5, num_workers=1)[0], "OPTIMAL")
                    self.assertEqual(_apply(candidate, corrections._patch(candidate, x)), x)
                    seen.add(kind)
        self.assertEqual(len(seen), 14)
        self.assertEqual(seen, set(corrections.FAULT_TYPES) - {"change_pause_policy"})

    def test_parameter_and_schedule_tasks_support_local_full_and_controls(self):
        for task in ("data_repair", "schedule_repair"):
            for seed in range(6):
                for control in (False, True):
                    with self.subTest(task=task, control=control, seed=seed):
                        prompt, local = make_example(task, self.x, self.solution, "zh", seed, local=True, no_error=control)
                        english, full = make_example(task, self.x, self.solution, "en", seed, no_error=control)
                        candidate, edits = _block(prompt), _block(local)
                        self.assertEqual(candidate, _block(english))
                        self.assertEqual(_apply(candidate, edits), _block(full))
                        self.assertEqual(not edits, control)
                        self.assertNotIn("status", candidate)
                        self.assertNotIn("fault_type", prompt)
                        self.assertRegex(local, r"[\u4e00-\u9fff]")
                        if task == "schedule_repair":
                            errors = validate_schedule(self.x, dict(candidate, status="FEASIBLE"))
                            self.assertEqual(bool(errors), not control)
                            self.assertFalse(validate_schedule(self.x, dict(_block(full), status="FEASIBLE")))
                        else:
                            self.assertEqual(_block(full), self.x)
        self.assertEqual(self.x, _example())

    def test_control_and_defective_code_have_no_obvious_label_marker(self):
        kinds = {"no_error", *code_repairs._program_edits(self.x)}
        self.assertEqual(kinds, set(code_repairs.FAULT_TYPES) - {"count_closure_as_work"})
        for style in range(4):
            for kind in kinds:
                with self.subTest(style=style, kind=kind):
                    correct, code, edit, line = code_repairs._render(self.x, "zh", style, kind)
                    self.assertNotIn(".maximize(", code)
                    self.assertFalse(any(isinstance(node, ast.Pass) for node in ast.walk(ast.parse(code))))
                    self.assertEqual(parse_instance_from_code(code), self.x)
                    self.assertEqual(code == correct, kind == "no_error")
                    self.assertIn("# 生产数据", code)
                    if edit:
                        lines = code.splitlines()
                        lines[line-1:line-1 + len(edit.candidate.splitlines())] = edit.correct.splitlines()
                        self.assertEqual(lines, correct.splitlines())
                        self.assertNotEqual(ast.dump(ast.parse(code)), ast.dump(ast.parse(correct)))

    def test_code_example_checks_actual_candidate_and_reuses_bilingual_evidence(self):
        code_repairs._checked_edit.cache_clear()
        code_repairs._checked_source.cache_clear()
        first, local = make_example("code_repair", self.x, self.solution, "zh", 8, local=True)
        second, full = make_example("code_repair", self.x, self.solution, "en", 8)
        self.assertEqual(code_repairs._checked_edit.cache_info().misses, 1)
        self.assertEqual(code_repairs._checked_edit.cache_info().hits, 1)
        self.assertEqual(code_repairs._checked_source.cache_info().misses, 1)
        self.assertEqual(code_repairs._checked_source.cache_info().hits, 1)
        self.assertEqual(ast.dump(ast.parse(_block(first, "python"))), ast.dump(ast.parse(_block(second, "python"))))
        self.assertLess(len(local), len(full))
        self.assertNotEqual(_block(second, "python"), _block(full, "python"))
        self.assertEqual(parse_instance_from_code(_block(full, "python")), self.x)
        control, unchanged = make_example("code_repair", self.x, self.solution, "zh", 12, no_error=True)
        self.assertEqual(_block(control, "python"), _block(unchanged, "python"))
        _, local_control = make_example("code_repair", self.x, self.solution, "zh", 12, local=True, no_error=True)
        self.assertIn("无需修改", local_control)
        self.assertNotIn("```", local_control)
        self.assertIsNone(code_repairs._witness(self.x, self.solution, "drop_release"))
        self.assertIsNone(code_repairs._witness(self.x, {"status": "UNKNOWN"}, "wrong_objective"))

    def test_all_repaired_variants_execute_and_reject_inconsistent_evidence(self):
        raw = json.dumps(self.x, ensure_ascii=False)
        target = self.solution["objective_value"]
        for style in range(4):
            with self.subTest(style=style):
                code_repairs._checked_source(raw, style, target)
        # An empty schedule with a superficially correct optimum is not a witness.
        fake = ("Status: OPTIMAL\nTimeUnit: minute\nObjectiveType: total_tardiness\n"
                f"ObjectiveValue: {target}\nMakespan: {self.solution['makespan']}\n")
        code_repairs._checked_source.cache_clear()
        with patch.object(code_repairs, "_execute_verified_python", return_value=fake):
            with self.assertRaisesRegex(ValueError, "independent"):
                code_repairs._checked_source(raw, 2, target)

    def test_deadline_bounds_exclude_late_solutions_and_accept_verified_controls(self):
        bounds = infeasibility.deadline_bounds(self.x)
        self.assertTrue(any("M/1" in b.en for b in bounds))
        self.assertTrue(any("A~1" in b.en for b in bounds))
        for b in bounds:
            y = infeasibility._constrain(self.x, b.jobs, b.earliest - 1)
            self.assertEqual(solve_cp_model(y, time_limit=5, num_workers=1)[0], "INFEASIBLE")
        for lang in ("zh", "en"):
            bad, proof = make_example("infeasibility", self.x, self.solution, lang, 4)
            good, witness = make_example("infeasibility", self.x, self.solution, lang, 4, no_error=True)
            self.assertNotEqual(bad, good)
            self.assertIn("CP-SAT", proof)
            self.assertIn("无需修改" if lang == "zh" else "No change", witness)
        self.assertEqual(self.x, _example())

    def test_timeouts_are_never_supervised_as_conflicts(self):
        infeasibility._require_infeasible.cache_clear()
        with patch.object(infeasibility, "solve_cp_model", return_value=("UNKNOWN", None, 0.0)):
            with self.assertRaisesRegex(ValueError, "not proven"):
                make_example("infeasibility", self.x, self.solution, "zh", 2026)
        with patch.object(corrections, "_candidate_status", return_value="UNKNOWN"):
            with self.assertRaisesRegex(ValueError, "No solvable"):
                make_example("data_repair", self.x, self.solution, "zh", 2026)
        for task in ("infeasibility", "data_repair", "code_repair", "schedule_repair"):
            with self.assertRaises(ValueError):
                make_example(task, self.x, dict(self.solution, objective_value=-1), "en", 1)


if __name__ == "__main__":
    unittest.main()
