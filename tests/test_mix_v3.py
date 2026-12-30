"""Sampling, solver-message masks and integration with the SFT exporter."""

import io
import json
import unittest
from contextlib import redirect_stdout
from itertools import product
from pathlib import Path
from unittest.mock import patch

from fjsp_forge.common.dataset_io import read_rows, record
from fjsp_forge.common.dialogue import training_messages
from fjsp_forge.common.lengths import assistant_mask, chat_lengths, encode_for_sft, measure
from fjsp_forge.common.sampling import WEIGHTS
from fjsp_forge.common.splitting import DIFFICULTIES
from fjsp_forge.common.training import LANGUAGES
from fjsp_forge.loader import FAMILIES
from fjsp_forge.pipeline import Options, build
from scripts.mix_training import main, mix
from tests.support import scratch


class CharacterTokenizer:
    """Make the expected label positions explicit without downloading model files."""

    is_fast = True

    def apply_chat_template(self, turns, *, tokenize, add_generation_prompt, enable_thinking):
        assert not tokenize and not add_generation_prompt and not enable_thinking
        return ''.join(f"<{turn['role']}>{turn['content']}|" for turn in turns)

    def __call__(self, text, *, add_special_tokens, truncation, return_offsets_mapping):
        assert not add_special_tokens and not truncation and return_offsets_mapping
        return {"input_ids": list(map(ord, text)), "offset_mapping": [(i, i + 1) for i in range(len(text))]}

    def encode(self, text, **kwargs):
        return list(map(ord, text))


class MaskTests(unittest.TestCase):
    def setUp(self):
        self.messages = [dict(role=role, content=text) for role, text in (
            ("user", "reply"), ("assistant", "call()"), ("tool", "reply" * 50), ("assistant", "reply"))]

    def test_both_assistant_turns_supervised_not_the_receipt(self):
        for fast in (True, False):
            tok = CharacterTokenizer()
            tok.is_fast = fast
            data = encode_for_sft(tok, self.messages)
            tokens = data["labels"]
            self.assertEqual(''.join(chr(t) for t in tokens if t != -100), "call()|reply|")
            self.assertEqual(assistant_mask(tok, self.messages), [t != -100 for t in tokens])
            ignored, answer, total = chat_lengths(tok, self.messages)
            self.assertEqual((answer, ignored + answer), (13, total))
            self.assertGreater(ignored, 250)
        with self.assertRaises(ValueError):
            chat_lengths(tok, self.messages[:-1])

    def test_truncating_the_tool_does_not_remove_the_first_answer(self):
        with scratch() as root:
            source = root / "tool.jsonl"
            source.write_text(json.dumps({"messages": self.messages}) + "\n", encoding="utf-8")
            report = measure(source, CharacterTokenizer(), 50)["overall"]
            self.assertEqual(report["answer_fully_truncated"], 0)
            self.assertEqual(report["last_answer_fully_truncated"], 1)
            self.assertEqual(report["assistant_turns"], 2)
            self.assertEqual(report["assistant_tokens_truncated"], 6)

    def test_template_cannot_silently_omit_solver_input(self):
        class NoTools(CharacterTokenizer):
            def apply_chat_template(self, turns, **options):
                return super().apply_chat_template([m for m in turns if m['role'] != 'tool'], **options)

        with self.assertRaisesRegex(ValueError, "tool response"):
            encode_for_sft(NoTools(), self.messages)


def sample(i, task="clarification", family="FJSP", language="zh", level="basic", length=4):
    row = record(family, f"{i:024x}", f"{i:024x}", task, language, "main", f"question {i}", "a" * length, level=level)
    return row, level


class MixingTests(unittest.TestCase):
    def test_joint_row_weights_seed_and_no_duplicates(self):
        report = {}
        tasks = ("clarification", "data_repair")
        pool = [sample(i, t, family, lang, level) for i, (t, family, lang, level, _) in enumerate(
            product(tasks, FAMILIES, LANGUAGES, DIFFICULTIES, range(4)))]
        options = dict(count=40, weights=dict(zip(tasks, (1, 3))), report=report,
                       family_weights={"FJSP": 2, "YarnFlow": 1, "YarnNetwork": 1},
                       language_weights={"zh": 3, "en": 1},
                       difficulty_weights={"basic": 1, "intermediate": 1, "advanced": 2})
        with patch("scripts.mix_training._bank_rows", return_value=pool):
            first = mix(Path("."), **options)
            self.assertEqual(first, mix(Path("."), **options))
            self.assertNotEqual(first, mix(Path("."), seed=43, **options))
        self.assertEqual(len({r["id"] for r in first}), 40)
        self.assertEqual(report["rows"], report["targets"])
        self.assertEqual(report["rows"]["family"], {"FJSP": 20, "YarnFlow": 10, "YarnNetwork": 10})

    def test_eight_task_defaults_and_implicit_marginals(self):
        pool = [sample(i, task, family, lang, level) for i, (task, family, lang, level, _) in enumerate(
            product(WEIGHTS, FAMILIES, LANGUAGES, DIFFICULTIES, range(5)))]
        report = {}
        with patch("scripts.mix_training._bank_rows", return_value=pool), patch(
                "scripts.mix_training.training_messages", side_effect=lambda r: r['messages']):
            mix(Path("."), count=100, report=report)
        self.assertEqual(report["rows"]["task"], WEIGHTS)
        self.assertEqual(report["rows"]["language"], {"zh": 70, "en": 30})
        self.assertEqual(report["rows"]["family"], {"FJSP": 40, "YarnFlow": 30, "YarnNetwork": 30})
        self.assertEqual(report["rows"]["difficulty"], {"basic": 40, "intermediate": 40, "advanced": 20})

    def test_marginal_targets_do_not_collapse_task_language_pairs(self):
        tasks = ("data_repair", "clarification")
        pool = [sample(i, task, language=lang) for i, (task, lang, _) in enumerate(
            product(tasks, LANGUAGES, range(25)))]
        with patch("scripts.mix_training._bank_rows", return_value=pool):
            rows = mix(Path("."), count=40, weights=dict.fromkeys(tasks, 1), language_weights={"en": 1, "zh": 1})
        for task, lang in product(tasks, LANGUAGES):
            self.assertEqual(sum(row["id"].split(".")[3:5] == [task, lang] for row in rows), 10)

    def test_missing_positive_weights_and_impossible_intersections_are_errors(self):
        with patch("scripts.mix_training._bank_rows", return_value=[sample(1)]):
            for options in ({"weights": {"modeling": 99, "clarification": 1}},
                            {"weights": {"clarification": 1}, "family_weights": {"FJSP": 1, "YarnFlow": 1}},
                            {"weights": {"clarification": 1}, "count": 2},
                            {"weights": {"clarification": True}}, {"weights": {"clarification": 0}},
                            {"language_weights": {"other": 1}}, {"token_budget": 1}, {"max_length": -1},
                            {"token_budget": 1, "count": 1, "tokenizer": CharacterTokenizer()}):
                with self.subTest(options=options), self.assertRaises(ValueError):
                    mix(Path("."), **options)
        tied = [sample(i, family="FJSP" if i < 5 else "YarnFlow", language="zh" if i < 5 else "en")
                for i in range(10)]
        with patch("scripts.mix_training._bank_rows", return_value=tied), self.assertRaisesRegex(ValueError, "joint quotas"):
            mix(Path("."), count=4, weights={"clarification": 1}, family_weights={"FJSP": 1, "YarnFlow": 3},
                language_weights={"zh": 3, "en": 1})

    def test_token_ceiling_charges_both_answers_and_never_splits_a_row(self):
        tok = CharacterTokenizer()
        report = {}
        pool = [sample(i, "clarification" if i < 3 else "data_repair", length=n)
                for i, n in enumerate([2, 3, 20, 6, 5, 150])]
        with patch("scripts.mix_training._bank_rows", return_value=pool):
            chosen = mix(Path("."), weights={"clarification": 1, "data_repair": 1}, token_budget=15,
                         max_length=100, tokenizer=tok, report=report)
            with self.assertRaisesRegex(ValueError, "shortest answer"):
                mix(Path("."), weights={"clarification": 1, "data_repair": 1}, token_budget=8, tokenizer=tok)
        self.assertEqual(report["assistant_tokens"]["task"], {"clarification": 7, "data_repair": 7})
        self.assertEqual(report["loss_tokens"], 14)
        self.assertEqual(report["remaining"], 1)
        self.assertEqual(report["excluded_over_length"], 1)
        self.assertEqual(len(chosen), 3)
        self.assertTrue(all(row in [r for r, _ in pool] for row in chosen))

    def test_sft_file_contains_verified_solver_turns_but_no_record_ids(self):
        with scratch() as root:
            bank = root / "bank"
            build(Options("FJSP", num=1, seed=42, parameters={"preset": "basic"}, tasks=("modeling", "schedule"),
                          output_dir=bank, verbose=False))
            args = ["--data-dir", str(bank), "--output", str(root / "mix.jsonl"), "--weights",
                    '{"modeling":1,"schedule":1}', "--language", "zh", "--difficulty", "basic"]
            with patch("scripts.mix_training.training_messages", wraps=training_messages) as converter, \
                    redirect_stdout(io.StringIO()) as result:
                main(args)
            self.assertEqual(converter.call_count, 2)
            self.assertEqual(json.loads(result.getvalue())["count"], 2)
            rows = list(read_rows(root / "mix.jsonl"))
            self.assertEqual(len(rows), 2)
            for row in rows:
                self.assertEqual(set(row), {"messages"})
                self.assertEqual([m["role"] for m in row["messages"]], ["user", "assistant", "tool", "assistant"])
            with self.assertRaisesRegex(ValueError, "Missing positive-weight"):
                mix(bank)

    def test_analysis_requires_train_lineage_and_explicit_weights(self):
        row, level = sample(1, task="rescheduling")
        row.update(split="train", difficulty=level)
        row["messages"].extend([{"role": "tool", "content": "operation"}, {"role": "assistant", "content": "output"}])
        with scratch() as root:
            (root / "FJSP").mkdir()
            with patch("fjsp_forge.analysis.read_analysis", return_value=[row]) as reader:
                actual = mix(root, weights={"rescheduling": 1}, analysis=root / "analysis.jsonl")
                self.assertEqual(actual[0]["messages"], row["messages"])
                reader.assert_called_once_with(root / "analysis.jsonl", split="train")
                with self.assertRaisesRegex(ValueError, "positive analysis"):
                    mix(root, analysis=root / "analysis.jsonl")
                with patch("scripts.mix_training.audit_family", return_value=({row["id"].split(".")[1]: "val"}, set(), {})), \
                        self.assertRaisesRegex(ValueError, "held-out"):
                    mix(root, weights={"rescheduling": 1}, analysis=root / "analysis.jsonl")

    def test_analysis_speedup_trial_cannot_share_held_out_main_bank_inputs(self):
        row, level = sample(1, task="improvement")
        row.update(split="train", difficulty=level)
        baseline = row["id"].split(".")[1]
        assignments = {baseline: "train", "variant": "ood_test"}
        with scratch() as root:
            (root / "FJSP").mkdir()
            with (patch("fjsp_forge.analysis.read_analysis", return_value=[row]),
                  patch("fjsp_forge.analysis.related_groups", return_value={baseline, "variant"}),
                  patch("scripts.mix_training.audit_family", return_value=(assignments, set(), {})),
                  self.assertRaisesRegex(ValueError, "trial variant overlaps a held-out")):
                mix(root, weights={"improvement": 1}, analysis=root / "analysis.jsonl")
