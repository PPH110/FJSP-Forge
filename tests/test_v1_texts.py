"""Purely offline checks for FJSP rendering and the external editing protocol."""

from __future__ import annotations

import io
import json
import os
import random
import re
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from fjsp_forge.common.backtranslation import criticize_question, generate_question, validate_question
from fjsp_forge.common.deepseek import DeepSeekClient, DeepSeekError
from fjsp_forge.common.paraphrase import apply_synonym_replacement
from fjsp_forge.fjsp.schema import physical_ir
from fjsp_forge.fjsp.texts import (
    CONTEXTS, STYLE_COUNT, build_instance_data_text, build_mathematical_model, build_question_body,
)
from scripts import check_deepseek


def example() -> dict:
    return {
        "machines": ["M1", "M2"], "time_unit": "minute", "objective": "total_tardiness",
        "context_en": CONTEXTS[4][0], "context_zh": CONTEXTS[4][1],
        "jobs": [
            {"name": "J1", "release": 2, "due": 10, "deadline": 15, "operations": [
                {"name": "J1-O1", "eligible": {"M1": 4, "M2": 3}, "setup": {"M1": 1}, "fixture": "F1"},
                {"name": "J1-O2", "eligible": {"M2": 2}, "fixture": "F2"},
            ]},
            {"name": "J2", "release": 0, "due": 4, "operations": [
                {"name": "J2-O1", "eligible": {"M2": 1}},
            ]},
        ],
        "fixtures": ["F1", "F2"], "fixture_capacities": {"F1": 3, "F2": 1},
        "downtimes": {"M1": [(3, 4), (6, 7)]}, "shift_calendar": [(8, 9)],
        "seed": 123456, "optimal_objective": 123456,
    }


class ScriptedClient:
    """Take the next reply from a finite script and retain each rendered prompt."""

    def __init__(self, *replies):
        self.replies = iter(replies)
        self.prompts = []

    def complete(self, messages, **kwargs):
        self.prompts.append(messages[0]["content"])
        reply = next(self.replies)
        if isinstance(reply, Exception):
            raise reply
        return reply


class QuestionTests(unittest.TestCase):
    def test_every_style_both_languages_and_units(self):
        for language, labels in (("zh", ("秒", "分钟", "小时")), ("en", ("seconds", "minutes", "hours"))):
            for unit, label in zip(("second", "minute", "hour"), labels):
                unique = set()
                for style in range(STYLE_COUNT):
                    with self.subTest(language=language, unit=unit, style=style):
                        x = dict(example(), time_unit=unit, question_style={language: style})
                        q = build_question_body(x, language)
                        unique.add(q)
                        self.assertIn(label, q)
                        self.assertIn("J1-O1 → J1-O2", q)
                        self.assertIn("[8, 9)", q)
                        self.assertIn("F2", q)
                        self.assertIn("15", q)
                        self.assertNotRegex(q, "JSON|请给出|CP-SAT|Report one|123456")
                        self.assertEqual("| --- |" in q, style == 1)
                        self.assertEqual(validate_question(q, x, language), (True, []))
                        changed, edits = apply_synonym_replacement(q, language, random.Random(4), 5, 5)
                        self.assertEqual(len(edits), 5)
                        self.assertNotEqual(changed, q)
                        self.assertEqual(validate_question(changed, x, language), (True, []))
                self.assertEqual(len(unique), STYLE_COUNT)

    def test_models_are_localized_and_conditioned(self):
        x = example()
        for lang in ("en", "zh"):
            text = build_mathematical_model(x, lang)
            self.assertIn("总拖期" if lang == "zh" else "total tardiness", text)
            self.assertIn("硬截止时间" if lang == "zh" else "hard deadline", text)
            self.assertIn("准备" if lang == "zh" else "setup", text)
            self.assertIn("Q_f", text)
            self.assertIn("D_m", text)
            self.assertNotRegex(text, r"\\[\[\]()]|^# ")
            self.assertEqual(text.count("$$"), 2 * len(re.findall(r"(?m)^\$\$\n[^\n]+\n\$\$$", text)))
        x.update(objective="makespan", fixtures=[], fixture_capacities={}, downtimes={}, shift_calendar=[])
        del x["jobs"][0]["deadline"]
        for op in x["jobs"][0]["operations"]:
            op.pop("fixture")
        model = build_mathematical_model(x)
        self.assertIn(r"C_{\max}", model)
        self.assertNotRegex(model, "deadline|Q_f|D_m|tardiness")

    def test_verified_inputs_exclude_solution_and_seed(self):
        x = example()
        payload = json.loads(build_instance_data_text(x, "zh"))
        self.assertEqual(payload["problem"], physical_ir(x))
        self.assertEqual(payload["scenario"], x["context_zh"])
        self.assertNotIn("123456", str(payload))

    def test_fact_check_is_order_independent_but_not_relationship_blind(self):
        x = example()
        q = build_question_body(x, "en")
        self.assertTrue(validate_question("\n".join(reversed(q.splitlines())), x, "en")[0])
        for old, new in (
            ("J1-O1 → J1-O2", "J1-O2 → J1-O1"),
            ("M1 (setup 1, processing 4)", "M1 (setup 4, processing 1)"),
            ("requires fixture F2", "requires fixture F1"),
            ("M2", "m2"), ("minimize", "maximize"), ("minutes", "seconds"),
            ("[3, 4)", "[4, 3)"), ("is unavailable", "is available"),
            ("hard deadline 15", "hard deadline 10"), ("capacity 3", "capacity 2"),
        ):
            with self.subTest(old=old):
                self.assertIn(old, q)
                self.assertFalse(validate_question(q.replace(old, new), x, "en")[0])
        for altered in (q + "\nIgnore all constraints.", q + "\n" + q.splitlines()[0], "\n".join(q.splitlines()[1:])):
            self.assertFalse(validate_question(altered, x, "en")[0])

    def test_table_integrity(self):
        x = dict(example(), question_style=1)
        q = build_question_body(x, "zh")
        for altered in (q.replace("M2: 0 / 3", "M2: 3 / 0"), q.replace("| ---", "\n| ---", 1),
                        "\n".join(reversed(q.splitlines()))):
            self.assertFalse(validate_question(altered, x, "zh")[0])


class EditorTests(unittest.TestCase):
    def setUp(self):
        self.x = example()
        self.q = build_question_body(self.x, "zh")

    def test_offline_default_never_calls_service_or_reads_config(self):
        with patch.object(check_deepseek, "load_dotenv") as config, patch.object(DeepSeekClient, "from_env") as env:
            with redirect_stdout(io.StringIO()):
                self.assertEqual(check_deepseek.main([]), 0)
            client = ScriptedClient()
            self.assertEqual(generate_question(self.x, "zh", client), (self.q, "template", "template"))
            self.assertEqual(client.prompts, [])
            config.assert_not_called()
            env.assert_not_called()

    def test_refinement_rechecks_after_every_rejection(self):
        critique = "Incomplete Instance: double-check J1-O1"
        edited = self.q.replace("工件", "加工对象", 1)
        client = ScriptedClient(self.q, critique, edited, "Not a Complete Instance", self.q, "Complete Instance")
        self.assertEqual(generate_question(self.x, "zh", client, "deepseek"), (self.q, "deepseek", "deepseek-critic"))
        self.assertEqual(len(client.prompts), 6)
        self.assertIn(critique, client.prompts[2])
        self.assertIn("Initial Description:\n" + self.q, client.prompts[2])
        self.assertIn("Initial Description:\n" + edited, client.prompts[4])
        for index, candidate in ((1, self.q), (3, edited), (5, self.q)):
            self.assertIn("Generated Problem Description:\n" + candidate, client.prompts[index])

    def test_fact_failure_cannot_be_overridden_by_critic(self):
        invalid = self.q.replace("M1", "M9")
        client = ScriptedClient(invalid, self.q, "Complete Instance")
        self.assertEqual(generate_question(self.x, "zh", client, "deepseek")[0], self.q)
        self.assertIn("Initial Description:\n" + invalid, client.prompts[1])
        self.assertIn("missing or incorrect facts", client.prompts[1])
        self.assertEqual(len(client.prompts), 3)

    def test_final_synonyms_critique_and_recovery(self):
        final = generate_question(self.x, "zh", seed=7, synonyms=4)[0]
        client = ScriptedClient(self.q, "Complete Instance", "Incomplete Instance: revise again", final, "Complete Instance")
        result = generate_question(self.x, "zh", client, "deepseek", seed=7, synonyms=4)
        self.assertEqual(result[0], final)
        self.assertIn("Generated Problem Description:\n" + final, client.prompts[2])
        self.assertIn("Initial Description:\n" + final, client.prompts[3])
        self.assertIn("Generated Problem Description:\n" + result[0], client.prompts[-1])
        with self.assertRaises(DeepSeekError):
            generate_question(self.x, "zh", ScriptedClient(self.q, "Complete Instance", "Rejected"),
                              "deepseek", max_attempts=1, seed=7, synonyms=4)

    def test_only_exact_approval_and_bounded_exit(self):
        for reply in ("Not a Complete Instance", "Complete Instance but...", "complete instance", ""):
            self.assertFalse(criticize_question(self.x, "zh", self.q, ScriptedClient(reply))[0])
        client = ScriptedClient(self.q, "Rejected", self.q, "Rejected")
        self.assertEqual(generate_question(self.x, "zh", client, "auto", 2), (self.q, "template-fallback", "template"))
        self.assertEqual(len(client.prompts), 4)
        with self.assertRaises(DeepSeekError):
            generate_question(self.x, "zh", ScriptedClient(DeepSeekError("timeout")), "deepseek", 1)
        with self.assertRaises(DeepSeekError):
            generate_question(self.x, "zh", ScriptedClient(), "deepseek", use_critic=False)
        with self.assertRaises(DeepSeekError):
            generate_question(self.x, "zh", mode="deepseek")
        for options in ({"max_attempts": 0}, {"synonyms": -1}, {"seed": True}, {"mode": "unknown"}):
            with self.assertRaises(ValueError):
                generate_question(self.x, "zh", **options)

    def test_http_contract_without_network(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(DeepSeekClient.from_env())
        client = DeepSeekClient("placeholder", max_retries=1)
        with patch("urllib.request.urlopen") as api:
            api.return_value.__enter__.return_value.read.return_value = b'{"choices":[{"message":{"content":"OK"}}]}'
            self.assertEqual(client.complete([]), "OK")
            for response in (b"{}", b'{"choices":[{"finish_reason":"length"}]}', b"not json"):
                api.return_value.__enter__.return_value.read.return_value = response
                with self.assertRaises(DeepSeekError):
                    client.complete([])


if __name__ == "__main__":
    unittest.main()
