"""Real solver turns, compact repair offsets, validation and user-facing figures."""

import copy
import json
import unittest
from xml.etree import ElementTree as ET
from unittest.mock import patch

from fjsp_forge.common.codec import compress_solution, expand_solution
from fjsp_forge.common.dataset_io import audit_family, read_rows
from fjsp_forge.common.dialogue import (
    assemble, complete_with_solver, run_submission, submission, training_messages, validate_exchange,
)
from fjsp_forge.common.training import make_turn, physical_ir, program, render_modeling, TASKS
from fjsp_forge.common.validation import _block
from fjsp_forge.common.visuals import fjsp_svg, flow_svg
from fjsp_forge.loader import load_generator
from fjsp_forge.pipeline import Options, build, solve_checked
from scripts.preview import _body, preview
from tests.support import scratch


SHOP = dict(preset="basic", num_jobs=1, operations_per_job=1, num_machines=1, release_time_range=5,
            processing_time_range=10, shift_calendar=[[8, 13]])
YARN = dict(tier="basic", quantity_kg=2, iti_minutes=1, minimum_branch_startup_kg=0.1,
            stage_rate_choices_kg_per_hour=[12], shift_calendar=[[4, 6]])
NETWORK = dict(topology="asymmetric", branch_lengths=[1, 2, 1], num_orders=2,
               quantity_kg=0.6, shift_calendar=[[2, 4]], objective="weighted_tardiness")


def instance(family, config):
    g = load_generator(family)(config, seed=41)
    g.generate_instance()
    return g.instance


class DialogueTests(unittest.TestCase):
    def test_model_receives_result_only_after_solving(self):
        from fjsp_forge.common.dialogue import tool_call
        from fjsp_forge.fjsp.texts import build_mathematical_model

        x = instance("FJSP", SHOP)
        calls = []

        def generate(turns):
            calls.append([m["role"] for m in turns])
            if len(turns) == 1:
                code = program("FJSP", x, "en").strip()
                return ("## Mathematical model\n\n" + build_mathematical_model(x, "en").strip() +
                        "\n\n## Solver code\n\n```python\n" + code + "\n```\n\n" + tool_call("FJSP"))
            result = json.loads(turns[-1]["content"])["result"]
            self.assertEqual(result["makespan"], 20)
            return "## Schedule" + render_modeling("FJSP", x, result, "en").split("## Schedule")[1]

        turns = complete_with_solver("Schedule my job.", "FJSP", "en", generate, expected=x)
        self.assertEqual(calls, [["user"], ["user", "assistant", "tool"]])
        _, plan = validate_exchange(turns, "FJSP", "modeling", "en")
        self.assertEqual(assemble(turns), render_modeling("FJSP", x, plan, "en"))
        self.assertIn("∖", _body(assemble(turns), True))
        svg = ET.fromstring(fjsp_svg(x, plan))
        self.assertEqual([(n.get("data-work-start"), n.get("data-work-end"))
                          for n in svg.findall(".//*[@data-work-start]")], [("5", "8"), ("13", "20")])
        corrupt = copy.deepcopy(turns)
        corrupt[-1]["content"] = corrupt[-1]["content"].replace('"makespan":20', '"makespan":19')
        with self.assertRaisesRegex(ValueError, "changed"):
            validate_exchange(corrupt, "FJSP", "modeling", "en")
        corrupt = copy.deepcopy(turns)
        corrupt[2]["content"] = corrupt[2]["content"].replace('"makespan":20', '"makespan":19')
        with self.assertRaises(ValueError):
            validate_exchange(corrupt, "FJSP", "modeling", "en")

    def test_wrong_program_wrong_input_and_early_output_are_rejected(self):
        x = instance("FJSP", SHOP)
        code = program("FJSP", x, "zh")
        with patch("fjsp_forge.pipeline.solve_checked", side_effect=AssertionError("unexpected run")):
            with self.assertRaises(ValueError):
                run_submission("FJSP", code + "\npass")
            with self.assertRaises(ValueError):
                run_submission("FJSP", code, expected=dict(x, shift_calendar=[]))
            with self.assertRaises(ValueError):
                submission("```json\n{}\n```", "FJSP")
            with self.assertRaisesRegex(ValueError, "Legacy schedule"):
                training_messages({"id": "FJSP.a.b.schedule.zh.main.h", "messages": [
                    {"role": "user", "content": "Q"}, {"role": "assistant", "content": "{}"}]})

    def test_roundtrip_pauses_and_local_repairs(self):
        x = instance("YarnFlow", YARN)
        r = solve_checked("YarnFlow", x, 12)
        packed = compress_solution(r)
        self.assertIsNone(physical_ir("YarnFlow", x)["horizon_slots"])
        self.assertEqual(expand_solution(packed), r)
        self.assertIn(0, packed["processing_kg_per_slot"]["stage1"][1])
        self.assertEqual(flow_svg(x, packed), flow_svg(x, r))
        for seed in range(16):
            query, answer = make_turn("YarnFlow", "schedule_repair", x, r, "en", "facts", seed, local=True)
            candidate = json.loads(_block(query, "json"))
            edit, = json.loads(_block(answer, "json"))
            current = candidate
            path = edit["path"].split("/")[1:]
            for key in path[:-1]:
                current = current[int(key) if isinstance(current, list) else key]
            current[int(path[-1]) if isinstance(current, list) else path[-1]] = edit["value"]
            self.assertEqual(expand_solution(candidate), r)
        packed["processing_kg_per_slot"]["stage1"][1][0] = True
        with self.assertRaises(ValueError):
            expand_solution(packed)

    def test_new_yarn_banks_with_paired_solver_messages_and_gantt(self):
        for family, params in (("YarnNetwork", NETWORK), ("YarnFlow", YARN)):
            with self.subTest(family=family), scratch() as root:
                report = build(Options(family, seed=41, num=1, output_dir=root, parameters=params,
                                       verbose=False, time_limit=30))
                self.assertEqual(set(report["added_by_task"]), set(TASKS))
                groups, keys, totals = audit_family(root / family, verify=True)
                self.assertEqual((len(groups), len(keys), totals["train"]), (1, 2, 44))
                path = root / family / "modeling/zh/train.jsonl"
                row = next(read_rows(path))
                messages = training_messages(row)
                x, result = validate_exchange(messages, family, "modeling", "zh")
                self.assertIn("data-break-start", flow_svg(x, result))
                ET.fromstring(flow_svg(x, result, "en"))
                preview(path, root / "sample.html", 1, "zh")
                self.assertIn("CP-SAT 回传", (root / "sample.html").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
