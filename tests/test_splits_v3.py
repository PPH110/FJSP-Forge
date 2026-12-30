"""Lineage, quotas and cursor recovery across short append runs."""

import copy
import unittest
from collections import Counter
from types import SimpleNamespace

from fjsp_forge.common.append import AppendState, assign_controls, append_state
from fjsp_forge.common.dataset_io import Publication, record
from fjsp_forge.common.splitting import assign_splits, difficulty, digest, legacy_source_keys, source_keys
from fjsp_forge.loader import load_generator
from tests.support import scratch


def source(i, *, ood=False, tier=None, conflict=False):
    return SimpleNamespace(group=digest(["group", i]), key=digest(["key", i]),
                           instance={} if tier is None else {"tier": tier},
                           ood=ood, repair={} if conflict else None)


class LineageTests(unittest.TestCase):
    def test_equal_calendars_and_orderings_have_identical_keys(self):
        gen = load_generator("FJSP")({"preset": "basic", "num_jobs": 2, "num_machines": 2,
                                      "operations_per_job": 2, "downtimes": {"M1": [[1, 4]]},
                                      "shift_calendar": [[5, 9]]}, seed=40)
        gen.generate_instance()
        x = gen.instance
        original = copy.deepcopy(x)
        y = copy.deepcopy(x)
        y["downtimes"] = {"M1": [[2, 3], [2, 4], [1, 2]], "M2": []}
        y["shift_calendar"] = [[6, 9], [5, 7], [5, 7]]
        y["machines"].reverse()
        y["jobs"].reverse()
        group, key = source_keys("FJSP", x)
        self.assertEqual(source_keys("FJSP", y), (group, key))
        equivalent = dict(x, shift_calendar=[], downtimes={"M1": [[1, 4], [5, 9]], "M2": [[5, 9]]})
        self.assertEqual(source_keys("FJSP", equivalent), (group, key))
        self.assertEqual(x, original)
        for modified in (dict(x, downtimes={}), dict(x, shift_calendar=[]),
                         dict(x, jobs=[dict(x["jobs"][0], deadline=12), x["jobs"][1]])):
            other, changed = source_keys("FJSP", modified)
            self.assertEqual(group, other)
            self.assertNotEqual(key, changed)
        y["jobs"][0]["operations"].reverse()
        self.assertNotEqual(source_keys("FJSP", y)[1], key)

    def test_old_shop_ids_still_auditable(self):
        x = {"machines": ["M1"], "jobs": [{"name": "J1", "release": 0, "due": None,
             "operations": [{"name": "J1-O1", "eligible": {"M1": 3}, "setup": {"M1": 0}, "fixture": None}]}],
             "fixtures": [], "fixture_capacities": {}, "downtimes": {"M1": [[1, 2], [2, 4]]},
             "time_unit": "minute", "objective": "makespan", "shift_calendar": [[7, 8]]}
        self.assertEqual(legacy_source_keys("FJSP", x), (digest(dict(x, shift_calendar=[])), digest(x)))

    def test_yarn_calendar_and_explicit_horizon_use_physical_input(self):
        from fjsp_forge.yarn_flow.texts import physical_ir

        gen = load_generator("YarnFlow")({"shift_calendar": [[2, 5]], "downtimes": {"stage1": [[0, 2]]}}, seed=42)
        x = gen.generate_instance()
        group, key = source_keys("YarnFlow", x)
        ir = physical_ir(x)
        self.assertIsNone(ir["horizon_slots"])
        ir["edges"].reverse()
        ir["shift_calendar"] = [[3, 5], [2, 3]]
        ir["downtimes"]["stage1"] = [[1, 2], [0, 1]]
        self.assertEqual(source_keys("YarnFlow", ir), (group, key))
        ir["downtimes"]["stage1"].append([2, 4])
        self.assertEqual(source_keys("YarnFlow", ir), (group, key))
        for changed in (gen.without_breaks(x), dict(ir, horizon_slots=100), dict(ir, deadline_minutes=100)):
            other, changed_key = source_keys("YarnFlow", changed)
            self.assertEqual(other, group)
            self.assertNotEqual(key, changed_key)

    def test_network_orders_edges_and_calendar_pairs(self):
        gen = load_generator("YarnNetwork")({"topology": "parallel", "shift_calendar": [[3, 6]]}, seed=12)
        x = gen.generate_instance()
        group, key = source_keys("YarnNetwork", x)
        y = copy.deepcopy(x)
        y["orders"].reverse()
        y["edges"].reverse()
        y["shift_calendar"] = [[4, 6], [3, 4]]
        y["downtimes"]["S1"] = [[3, 6]]
        self.assertEqual(source_keys("YarnNetwork", y), (group, key))
        y["orders"][0]["deadline"] = 30
        for changed in (y, gen.without_breaks(x)):
            other, changed_key = source_keys("YarnNetwork", changed)
            self.assertEqual(other, group)
            self.assertNotEqual(key, changed_key)

    def test_difficulty_uses_actual_source_curriculum(self):
        self.assertEqual(difficulty("FJSP", {"difficulty": "advanced"}), "advanced")
        self.assertEqual(difficulty("FJSP", {"difficulty": "default", "fixtures": ["F1"]}), "intermediate")
        self.assertEqual(difficulty("YarnNetwork", {"tier": "serial"}), "basic")
        self.assertEqual(difficulty("YarnNetwork", {"tier": "cascade"}), "advanced")
        levels = [difficulty("YarnFlow", {"tier": name})
                  for name in ("basic", "transfer", "buffered", "transport", "blend")]
        self.assertEqual(levels, ["basic", "intermediate", "intermediate", "advanced", "advanced"])


class AppendTests(unittest.TestCase):
    def test_cumulative_quotas_preserve_published_assignments(self):
        for family, expected in (("FJSP", (14, 3, 3)), ("YarnFlow", (16, 2, 2)), ("YarnNetwork", (16, 2, 2))):
            splits = {"held-out": "ood_test"}
            for i in range(20):
                updated = assign_splits([source(i)], 42, splits, family=family)
                self.assertEqual(updated.keys() - splits.keys(), {source(i).group})
                self.assertLessEqual(splits.items(), updated.items())
                splits = updated
                if i == 1:
                    self.assertEqual(Counter(splits.values()), {"train": 2, "ood_test": 1})
                if i == 9 and family == "FJSP":
                    self.assertEqual(Counter(splits.values()), {"train": 6, "val": 2, "test": 2, "ood_test": 1})
                if i == 14 and family != "FJSP":
                    self.assertEqual(Counter(splits.values()), {"train": 11, "val": 2, "test": 2, "ood_test": 1})
            self.assertEqual(Counter(splits.values()), dict(train=expected[0], val=expected[1],
                                                           test=expected[2], ood_test=1))

    def test_ood_and_siblings_never_cross_splits(self):
        items = [source(i, tier=("basic", "transfer", "blend")[i % 3]) for i in range(30)]
        twin = copy.copy(items[1])
        twin.key = digest("pair")
        items.append(twin)
        assignments = assign_splits(items, 42)
        self.assertEqual(assignments, assign_splits(reversed(items), 42))
        self.assertEqual(Counter(assignments.values()), {"train": 24, "val": 3, "test": 3})
        for split in ("val", "test"):
            self.assertEqual({item.instance["tier"] for item in items if assignments[item.group] == split},
                             {"basic", "transfer", "blend"})
        with self.assertRaisesRegex(ValueError, "cross splits"):
            assign_splits([source(1, ood=True)], 1, assignments)
        with self.assertRaisesRegex(ValueError, "overlap"):
            assign_splits([source(0), source(0, ood=True)], 1)

    def test_advance_counts_groups_not_rows_and_separates_ood(self):
        history = AppendState("YarnFlow", {"a": "train", "b": "test", "c": "ood_test"})
        for profile, expected in (("iid", 2), ("ood", 1)):
            gen = SimpleNamespace(parameters={"profile": profile}, _index=0)
            self.assertEqual(history.advance(gen), expected)
            self.assertEqual(gen._index, expected)
        gen = SimpleNamespace(parameters={})
        self.assertEqual(AppendState("FJSP", {"a": "train"}).advance(gen), 0)
        self.assertFalse(hasattr(gen, "_index"))

    def test_yarn_curriculum_survives_fifteen_one_source_appends(self):
        history = AppendState("YarnFlow")
        actual = []
        for seed in range(1, 16):
            generator = load_generator("YarnFlow")(seed=seed)
            history.advance(generator)
            x = generator.generate_instance()
            actual.append((x["tier"], x["lot"]["quantity_kg"]))
            group, key = source_keys("YarnFlow", x)
            item = SimpleNamespace(instance=x, group=group, key=key, ood=False)
            history.groups = assign_splits([item], 42, history.groups, tiers=history.tiers)
            history.tiers[item.group] = difficulty("YarnFlow", x)
        self.assertEqual(actual, [(tier, mass) for mass in (20, 30, 40)
                                  for tier in ("basic", "transfer", "buffered", "transport", "blend")])
        self.assertEqual(Counter(history.groups.values()), {"train": 11, "val": 2, "test": 2})

    def test_one_at_a_time_holdouts_do_not_lock_to_a_single_yarn_tier(self):
        history = AppendState("YarnFlow")
        for i in range(120):
            tier = ("basic", "transfer", "buffered", "transport", "blend")[i % 5]
            item = source(i, tier=tier)
            history.groups = assign_splits([item], 42, history.groups, tiers=history.tiers)
            history.tiers[item.group] = difficulty("YarnFlow", item.instance)
        for holdout in ("val", "test"):
            levels = {history.tiers[k] for k, split in history.groups.items() if split == holdout}
            self.assertEqual(levels, {"basic", "intermediate", "advanced"})

    def test_existing_rows_count_once_per_task_and_exclude_true_conflicts(self):
        with scratch() as folder, Publication(folder, "FJSP", "new") as out:
            def add(i, task, answer, level="basic"):
                item = source(i)
                for variant in (("full", "local") if task.endswith("repair") else ("main",)):
                    for lang in ("zh", "en"):
                        row = record("FJSP", item.group, item.key, task, lang, variant,
                                     f"question {i} {lang}", answer, level=level)
                        out.add(task, lang, "train", row)

            add(0, "data_repair", "No change is needed. The candidate agrees with the problem.")
            add(1, "code_repair", "The constraint matches the specification; no change is needed.")
            add(2, "schedule_repair", "Fix the finish time.", level=None)
            add(3, "infeasibility", "Feasible. A checked schedule gives completion times.")
            add(4, "infeasibility", "Infeasible. CP-SAT proved the deadlines cannot all be met.")
            add(5, "infeasibility", "Infeasible. A new requirement failed.")
            history = append_state(out.folder, "FJSP")
            self.assertEqual(len(history.groups), 6)
            self.assertEqual(len(history.tiers), 5)
            self.assertEqual(history.eligible["train", "infeasibility"], 2)
            self.assertEqual(history.eligible.total(), 5)
            self.assertEqual(history.controls.total(), 3)
            self.assertEqual(history.controls["train", "schedule_repair"], 0)

    def test_top_up_missing_controls_without_relabeling_old_rows(self):
        history = AppendState("FJSP")
        history.eligible["train", "code_repair"] = 2
        history.eligible["train", "data_repair"] = 2
        history.controls["train", "data_repair"] = 1
        a, b, c = source(3), source(4, conflict=True), source(5)
        splits = {a.group: "train", b.group: "train", c.group: "test"}
        controls = assign_controls([a, b, c], splits, 42, 0.2, history)
        self.assertEqual(controls, {(a.key, "code_repair")})
        self.assertEqual(assign_controls([a, b, c], splits, 42, 0, history), set())
        self.assertEqual(len(assign_controls([a, b, c], splits, 42, 1, history)), 8)

    def test_yarn_source_diagnoses_do_not_distort_control_quotas(self):
        with scratch() as folder, Publication(folder, "YarnFlow", "new") as out:
            for i, answer in enumerate(("Infeasible. The inventory and cumulative-flow models both rule out meeting all requirements.",
                                        "Infeasible. Both inventory and cumulative-flow models rule out completion.",
                                        "Feasible (FEASIBLE). This only relaxes a bound.",
                                        "Infeasible (INFEASIBLE). The startup minimum exceeds capacity.")):
                item = source(i)
                for lang in ("zh", "en"):
                    row = record("YarnFlow", item.group, item.key, "infeasibility", lang, "main",
                                 f"question {i} {lang}", answer, level="basic")
                    out.add("infeasibility", lang, "train", row)
            history = append_state(out.folder, "YarnFlow")
            self.assertEqual(history.eligible["train", "infeasibility"], 2)
            self.assertEqual(history.controls["train", "infeasibility"], 1)


if __name__ == "__main__":
    unittest.main()
