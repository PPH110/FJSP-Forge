"""Read-only visualization and local text-tokenization regression tests."""

import contextlib
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, mock_open, patch
from xml.etree import ElementTree as ET

from fjsp_forge.common.lengths import chat_lengths, load_local_tokenizer, measure
from fjsp_forge.common.visuals import fjsp_svg, flow_svg, gantt_main, write_artifact
from fjsp_forge.fjsp.texts import build_mathematical_model
from fjsp_forge.yarn_flow.modeling import starter_feasible_schedule
from fjsp_forge.yarn_flow.texts import flow_mathematical_model
from generators.YarnFlow.Generator import default_flow_instance
from scripts import measure_tokens
from scripts.preview import _body, preview


def fjsp_case():
    op = {"name": "A<&1", "fixture": "F1", "eligible": {"M1": 3}, "setup": {"M1": 1}}
    instance = {
        "time_unit": "minute", "machines": ["M1"], "fixtures": ["F1"], "fixture_capacities": {"F1": 1},
        "jobs": [{"name": "J1", "operations": [op], "release": 0, "due": 6, "deadline": 8}],
        "objective": "total_tardiness", "downtimes": {"M1": [[0, 1]]}, "shift_calendar": [[1, 3]],
    }
    result = {
        "status": "FEASIBLE", "time_unit": "minute", "makespan": 7,
        "objective_type": "total_tardiness", "objective_value": 1,
        "schedule": [{"operation": op["name"], "machine": "M1", "start": 3, "end": 7}],
    }
    return instance, result


def row(prompt, answer):
    return {"messages": [{"role": "user", "content": prompt}, {"role": "assistant", "content": answer}]}


class VisualTests(unittest.TestCase):
    def test_breaks_are_continuous_visible_and_not_hidden_by_machine_outages(self):
        x, plan = fjsp_case()
        x['machines'].append('M2')
        x['downtimes']['M2'] = [[0, 2]]
        for lang, caption in [('zh', '全车间休息时段：从第 1 分钟到第 3 分钟（共 2 分钟）'),
                              ('en', 'Shop-wide break: from minute 1 to minute 3 (2 min)')]:
            svg = fjsp_svg(x, plan, lang)
            bands = ET.fromstring(svg).findall('.//*[@data-break-start]')
            self.assertEqual(len(bands), 1)
            self.assertEqual(bands[0][0].text, caption)
            self.assertIn(caption, [e.text for e in ET.fromstring(svg).iter() if e.tag.endswith('}text')])
            self.assertGreater(float(bands[0][1].get('height')), 100)
            self.assertAlmostEqual(float(bands[0][1].get('width')), 1040 * 2 / 7, places=3)
            self.assertGreater(svg.index('data-break-start'), svg.index('url(#down)'))
        self.assertNotIn('data-break-start', fjsp_svg(dict(x, shift_calendar=[]), plan))

    def test_close_breaks_have_separate_callouts_and_out_of_range_breaks_are_hidden(self):
        x, plan = fjsp_case()
        x['shift_calendar'] = [[0, 1], [2, 3], [10, 12], [200, 201]]
        x['jobs'][0]['deadline'] = 100
        plan.update(makespan=100, objective_value=94)
        plan['schedule'][0].update(start=96, end=100)
        root = ET.fromstring(fjsp_svg(x, plan))
        self.assertEqual([b.get('data-break-start') for b in root.findall('.//*[@data-break-start]')], ['0', '2', '10'])
        self.assertEqual(len({b.get('data-label-row') for b in root.findall('.//*[@data-label-row]')}), 3)

    def test_discrete_uses_checked_times_and_escaped_identifiers(self):
        x, solution = fjsp_case()
        for unit, text in (("second", "秒"), ("minute", "分钟"), ("hour", "小时")):
            x["time_unit"] = solution["time_unit"] = unit
            svg = fjsp_svg(x, solution)
            node = ET.fromstring(svg).find(".//*[@data-operation]")
            self.assertEqual((node.get("data-operation"), node.get("data-start"), node.get("data-end")), ("A<&1", "3", "7"))
            self.assertIn(f"总拖期 1 {text}", svg)
            self.assertIn("url(#setup)", svg)
            self.assertIn("url(#down)", svg)
        self.assertIn("Total tardiness", fjsp_svg(x, solution, "en"))
        with self.assertRaises(ValueError):
            fjsp_svg(x, dict(solution, time_unit="minute"))
        solution["schedule"][0].update(start=0, end=4)
        with self.assertRaisesRegex(ValueError, "Invalid FJSP"):
            fjsp_svg(x, solution)

    def test_yarn_bars_match_each_sparse_slot_and_mass(self):
        x = default_flow_instance("demo", 7)
        result = starter_feasible_schedule(x)
        for lang in ("en", "zh"):
            svg = flow_svg(x, result, lang)
            self.assertNotIn("OPTIMAL", svg)
            bars = ET.fromstring(svg).findall(".//*[@data-stage]")
            expected = dict(result["processing_kg_per_slot"])
            for b in ("a", "b"):
                expected[f"intake_{b}"] = result["stage5_consumption_by_branch_kg_per_slot"][f"branch_{b}_stage4"]
            self.assertEqual([(n.get("data-stage"), int(n.get("data-slot")), float(n.get("data-kg"))) for n in bars],
                             [(key, item["slot"], item["kg"]) for key, lane in expected.items() for item in lane if item["kg"]])
        result["completion_time_minutes"] += 1
        with self.assertRaisesRegex(ValueError, "Invalid yarn"):
            flow_svg(x, result)

    def test_chart_cli_accepts_only_data_and_protects_existing_files(self):
        x, result = fjsp_case()
        data = json.dumps({"instance": x, "solution": result})
        with (patch.object(Path, "read_text", return_value=data), patch.object(Path, "open", mock_open()) as output,
              patch.object(Path, "mkdir"), contextlib.redirect_stdout(io.StringIO())):
            gantt_main(fjsp_svg, ["--input", "sample.json", "--output", "chart.svg", "--lang", "en"])
            self.assertEqual(output.call_args.args[0], "x")
            content = output().write.call_args.args[0]
            self.assertEqual(ET.fromstring(content).tag, "{http://www.w3.org/2000/svg}svg")
            with self.assertRaises(ValueError):
                write_artifact(Path("generated_data/chart.svg"), "test", (".svg",))

    def test_preview_language_fences_formulas_and_json(self):
        x, _ = fjsp_case()
        example = build_mathematical_model(x, "zh") + '\n\n```python\n# 中文注释\nprint(r"\\(x\\)")\n```'
        rows = [row("<script>alert(1)</script>\n| A | B |\n| --- | --- |\n| 1 | 2 |", example), row("Q", '{"answer":2}')]
        paths = [Path("en/train.jsonl"), Path("zh/train.jsonl")]
        with (patch("scripts.preview.jsonl_files", return_value=paths), patch("scripts.preview.read_rows", return_value=rows) as source,
              patch("scripts.preview.write_artifact") as write):
            preview(Path("."), Path("sample.md"), 2, "zh")
            source.assert_called_once_with(paths[1])
            content = write.call_args.args[1]
            self.assertEqual(content.count("### 输入问题"), 2)
            self.assertIn("$$\n", content)
            self.assertNotIn("~~~~markdown", content)
            self.assertIn('print(r"\\(x\\)")', content)
            self.assertIn('```json\n{\n  "answer": 2', content)
            preview(Path("."), Path("sample.html"), 1, "en")
            source.assert_called_with(paths[0])
            content = write.call_args.args[1]
            self.assertEqual(content.count("<article "), 1)
            self.assertIn("<h3>Reference answer</h3>", content)
            self.assertIn("<table>", content)
            self.assertIn("<munder>", content)
            self.assertIn("<msub>", content)
            self.assertIn("中文注释", content)
            self.assertNotIn("<script>", content)
            self.assertNotIn("\\sum", content)

    def test_aligned_yarn_balances_render_as_native_math(self):
        x = default_flow_instance("demo", 7, tier="blend")
        for lang in ("zh", "en"):
            html = _body(flow_mathematical_model(x, lang), True)
            self.assertIn("<mtable>", html)
            self.assertIn("<mtext>(if specified)</mtext>" if lang == "en" else "给定限速时", html)
            self.assertNotIn("\\begin", html)
            ET.fromstring(f"<root>{html}</root>")


class FakeTokenizer:
    """One token per character plus explicit turn delimiters; no external files."""

    chat_template = "fake"
    is_fast = True

    def apply_chat_template(self, turns, *, tokenize, add_generation_prompt, enable_thinking):
        assert not tokenize and not enable_thinking
        prefix = "U:" + turns[0]["content"] + ";A:"
        return prefix if add_generation_prompt else prefix + turns[1]["content"] + ";"

    def __call__(self, text, *, add_special_tokens, truncation, return_offsets_mapping):
        assert not truncation and not add_special_tokens and return_offsets_mapping
        return {"input_ids": list(map(ord, text)), "offset_mapping": [(i, i + 1) for i in range(len(text))]}


class TokenTests(unittest.TestCase):
    def test_template_prefix_may_differ_from_inference(self):
        class Different(FakeTokenizer):
            def apply_chat_template(self, turns, **kwargs):
                result = super().apply_chat_template(turns, **kwargs)
                return result + "<think></think>" if kwargs["add_generation_prompt"] else result

        self.assertEqual(chat_lengths(Different(), row("Q", "Q")["messages"]), (6, 2, 8))

    def test_combined_turn_percentiles_truncation_and_optional_output(self):
        root = Path(".")
        path = root / "train.jsonl"
        rows = [row("Q", "A"), row("你好", "A"), row("abc", "answer")]
        with (patch("fjsp_forge.common.lengths.jsonl_files", return_value=[path]),
              patch.object(Path, "open", mock_open(read_data="\n".join(map(json.dumps, rows))))):
            results = measure(root, FakeTokenizer(), 8)
            stats = results["overall"]
            self.assertEqual((stats["truncated"], stats["answer_fully_truncated"]), (2, 1))
            self.assertEqual([stats[k]["p50"] for k in ("prompt", "answer", "total")], [7, 2, 9])
            self.assertEqual(stats["total"]["p99"], 15)
            self.assertEqual(results["files"]["train.jsonl"], stats)
            with (patch.object(measure_tokens, "load_local_tokenizer", return_value=FakeTokenizer()),
                  patch.object(measure_tokens, "write_artifact") as write, contextlib.redirect_stdout(io.StringIO())):
                measure_tokens.main(["--input", str(path), "--tokenizer-local", str(root), "--max-length", "8", "--output", "tokens.json"])
                self.assertEqual(json.loads(write.call_args.args[1]), results)

    def test_no_remote_model_code_or_downloads(self):
        module = Mock()
        module.AutoTokenizer.from_pretrained.return_value = FakeTokenizer()
        with patch.dict(sys.modules, {"transformers": module}):
            path = Path(__file__).parent
            with self.assertRaises(ValueError):
                load_local_tokenizer(path / "missing")
            load_local_tokenizer(path)
            module.AutoTokenizer.from_pretrained.assert_called_once_with(
                str(path.resolve()), local_files_only=True, trust_remote_code=False, use_fast=True,
            )


if __name__ == "__main__":
    unittest.main()
