"""Check yarn-flow repair targets, negative controls and infeasibility evidence."""

import ast
import copy
import json
import random
import re
import unittest
from unittest.mock import patch

from fjsp_forge.yarn_flow.modeling import solve_flow_instance, validate_flow_solution
from fjsp_forge.yarn_flow.program import build_standalone_flow_code, parse_instance_from_code
from fjsp_forge.yarn_flow.texts import physical_ir
from generators.YarnFlow import infeasibility
from generators.YarnFlow.Generator import default_flow_instance
from generators.YarnFlow.corrections import make_example


def block(text, tag="json"):
    payload, = re.findall(r"```" + tag + r"\n(.*?)\n```", text, re.S)
    return json.loads(payload) if tag == "json" else payload


def apply_one(candidate, patch_ops):
    edit, = patch_ops
    if edit["op"] != "replace":
        raise ValueError("Expected one replacement")
    obj = copy.deepcopy(candidate)
    path = edit["path"].removeprefix("/").split("/")
    parent = obj
    for part in path[:-1]:
        parent = parent[int(part) if isinstance(parent, list) else part]
    parent[path[-1]] = edit["value"]
    return obj


class FlowRepairTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.x = default_flow_instance("flow-repair-check", 178596106)
        cls.plan = solve_flow_instance(cls.x, 15)
        if cls.plan["status"] != "OPTIMAL" or not validate_flow_solution(cls.x, cls.plan)[0]:
            raise RuntimeError("No checked optimum for the test source")

    def example(self, task, seed, lang="zh", **kwargs):
        return make_example(task, self.x, self.plan, lang, seed, **kwargs)

    def test_parameter_and_schedule_roundtrip(self):
        source = copy.deepcopy((self.x, self.plan))
        for task in ("data_repair", "schedule_repair"):
            paths = set()
            for seed in range(15):
                with self.subTest(task=task, seed=seed):
                    query, answer = self.example(task, seed, local=True)
                    en_query, en_answer = self.example(task, seed, "en")
                    self.assertNotIn("solver_wall_time_seconds", query)
                    self.assertNotIn("flow-repair-check", query)
                    candidate, corrected = block(query), block(en_answer)
                    self.assertEqual(candidate, block(en_query))
                    self.assertNotEqual(candidate, corrected)
                    self.assertEqual(apply_one(candidate, block(answer)), corrected)
                    paths.add(block(answer)[0]["path"].split("/")[1])
                    if task == "data_repair":
                        self.assertEqual(corrected, physical_ir(self.x))
                    else:
                        self.assertFalse(validate_flow_solution(self.x, candidate)[0])
                        self.assertTrue(validate_flow_solution(self.x, corrected)[0])
            self.assertGreaterEqual(len(paths), 4)
        self.assertEqual(source, (self.x, self.plan))

    def test_correct_controls(self):
        for task in ("data_repair", "schedule_repair", "code_repair"):
            tag = "python" if task == "code_repair" else "json"
            for lang in ("en", "zh"):
                with self.subTest(task=task, lang=lang):
                    q, a = self.example(task, 3, lang, no_error=True)
                    self.assertEqual(block(q, tag), block(a, tag))
                    q, a = self.example(task, 3, lang, no_error=True, local=True)
                    self.assertEqual(block(a, tag), block(q, tag) if tag == "python" else [])

    def test_code_edit_changes_one_active_constraint_not_the_input(self):
        source = build_standalone_flow_code(self.x, "zh").rstrip()
        changes = set()
        for seed in range(7):
            q, a = self.example("code_repair", seed)
            short_q, short_a = self.example("code_repair", seed, "en", local=True)
            candidate = block(q, "python")
            wrong = block(short_q, "python")
            correct = block(short_a, "python")
            self.assertEqual(block(a, "python"), source)
            self.assertEqual(source.replace(correct, wrong, 1), candidate)
            self.assertNotEqual(ast.dump(ast.parse(wrong)), ast.dump(ast.parse(correct)))
            self.assertFalse(any(isinstance(n, ast.Pass) for n in ast.walk(ast.parse(candidate))))
            self.assertEqual(parse_instance_from_code(candidate, verify_template=False), physical_ir(self.x))
            self.assertIn("可行排程", a)
            self.assertNotIn("pass", wrong)
            changes.add(wrong)
        self.assertGreaterEqual(len(changes), 2)

    def test_actual_conflicts_and_feasible_controls(self):
        infeasibility._prove_infeasible.cache_clear()
        for seed in (0, 1, 3, 4):
            with self.subTest(seed=seed):
                query, answer = self.example("infeasibility", seed)
                self.assertIn("INFEASIBLE", answer)
                self.assertIn("恢复", answer)
                self.assertEqual(block(answer)["first_processing_slot"], self.plan["first_processing_slot"])
                self.assertNotIn("INFEASIBLE", query)
                hits = infeasibility._prove_infeasible.cache_info().hits
                _, english = self.example("infeasibility", seed, "en", local=True)
                self.assertEqual(infeasibility._prove_infeasible.cache_info().hits, hits+1)
                self.assertIn("INFEASIBLE", english)
                updated, *_ = infeasibility._change(self.x, random.Random(seed), True, True)
                self.assertNotEqual(updated, self.x)
                self.assertTrue(validate_flow_solution(updated, self.plan)[0])
                _, control = self.example("infeasibility", seed, no_error=True)
                self.assertIn("（FEASIBLE）", control)

    def test_nonproofs_never_get_infeasible_labels_or_cached(self):
        infeasibility._prove_infeasible.cache_clear()
        for status in ("FEASIBLE", "OPTIMAL", "UNKNOWN", "MODEL_INVALID"):
            with self.subTest(status=status), patch.object(infeasibility, "solve_flow_instance", return_value={"status": status}):
                with self.assertRaisesRegex(ValueError, "infeasibility proof"):
                    self.example("infeasibility", 0)
        self.assertEqual(infeasibility._prove_infeasible.cache_info().currsize, 0)

    def test_invalid_sources_and_options_fail_closed(self):
        for task in ("data_repair", "code_repair", "schedule_repair", "infeasibility"):
            with self.subTest(task=task), self.assertRaisesRegex(ValueError, "verified optimal"):
                make_example(task, self.x, dict(self.plan, completion_time_minutes=0), "zh", 0)
        with self.assertRaises(ValueError):
            self.example("unrecognized", 0)
        with self.assertRaises(ValueError):
            self.example("code_repair", 0, "unsupported")


if __name__ == "__main__":
    unittest.main()
