"""Small CP-SAT sensitivity, history and analysis export checks."""

import copy
import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from fjsp_forge.analysis import (
    ANALYSIS_TASKS, analyze_cpsat, classify_effect, frozen_state, generate_analysis,
    read_analysis, related_groups, run_analysis_tool, solve_experiments, validate_analysis, verify_history,
)
from fjsp_forge.common.codec import expand_solution
from fjsp_forge.common.splitting import digest, source_keys
from fjsp_forge.fjsp.modeling import solve_frozen_schedule
from fjsp_forge.yarn_flow.modeling import STAGES, solve_flow_instance
from generators.FJSP.Generator import Generator as Shop
from generators.YarnFlow.Generator import Generator as Flow
from scripts.generate_analysis import main
from tests.support import scratch


def source(family, x, plan, split="train"):
    return {"id": source_keys(family, x)[1], "family": family, "split": split,
            "instance": x, "solution": plan}


def shop(**changes):
    params = dict(preset="basic", num_jobs=1, num_machines=1, operations_per_job=2,
                  processing_time_range=10, pause_policy="calendar_only")
    gen = Shop({**params, **changes}, seed=42)
    gen.generate_instance()
    return source("FJSP", gen.instance, solve_frozen_schedule(gen.instance, None, 0))


class ShopAnalysisTests(unittest.TestCase):
    def test_partial_work_and_real_upgrade_trials(self):
        example = shop()
        baseline = copy.deepcopy(example)
        results = solve_experiments("FJSP", example["instance"], history=example["solution"], cut=13)
        event = results["rescheduling"]
        self.assertEqual((event["baseline"], event["objective"], event["effect"]), (20, 25, "objective_changed"))
        state = event["state_before_arrivals"]
        self.assertEqual(state["completed"]["J1-O1"]["completed_at"], 10)
        self.assertEqual(state["in_progress"]["J1-O2"]["worked"], 3)
        self.assertEqual(results["bottleneck_analysis"]["trials"], results["improvement"]["trials"])
        self.assertEqual(results["improvement"]["gain"], 2)
        self.assertEqual(results["improvement"]["selected_machine"], "M1")
        self.assertEqual(example, baseline)

    def test_frozen_work_prevents_reassignment_after_an_outage(self):
        e = shop(num_machines=2, eligible_machines_per_operation=2, operations_per_job=1)
        machine = e["solution"]["schedule"][0]["machine"]
        tasks = ("counterfactual", "rescheduling", "improvement")
        res = solve_experiments("FJSP", e["instance"], tasks, history=e["solution"], cut=3, machine=machine)
        self.assertEqual(res["counterfactual"]["effect"], "schedule_changed")
        self.assertNotEqual(res["counterfactual"]["schedule"]["schedule"][0]["machine"], machine)
        self.assertEqual(res["rescheduling"]["schedule"]["schedule"][0]["machine"], machine)
        self.assertEqual(res["rescheduling"]["objective"], 15)
        self.assertEqual(res["improvement"]["best_machines"], ["M1", "M2"])

    def test_unchanged_and_impossible_and_unknown(self):
        e = shop(deadlines={"J1": 20})
        inactive = analyze_cpsat("FJSP", e["instance"], "counterfactual", cut=30)
        self.assertEqual(inactive["effect"], "unchanged")
        impossible = analyze_cpsat("FJSP", e["instance"], "rescheduling", history=e["solution"], cut=4)
        self.assertEqual(impossible["effect"], "infeasible")
        self.assertNotIn("schedule", impossible)
        for status in ("FEASIBLE", "UNKNOWN", "MODEL_INVALID"):
            with self.assertRaises(ValueError):
                classify_effect(1, None, False, status=status)
            with patch("fjsp_forge.fjsp.modeling.solve_frozen_schedule", return_value={"status": status}):
                with self.assertRaises(RuntimeError):
                    generate_analysis(e)

    def test_no_gain_no_upgrade_and_unsubstantiated_optimum(self):
        e = shop(processing_time_range=1)
        result = analyze_cpsat("FJSP", e["instance"], "improvement")
        self.assertEqual(result["best_machines"], [])
        self.assertIsNone(result["selected_machine"])
        plan = e["solution"]
        plan["schedule"][-1].update(start=2, end=3)
        plan.update(objective_value=3, makespan=3)
        with self.assertRaisesRegex(ValueError, "not optimal"):
            generate_analysis(e)


class YarnAnalysisTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        x = Flow({"quantity_kg": 2, "tier": "basic", "stage_rates_kg_per_hour": dict.fromkeys(STAGES, 24),
                  "iti_minutes": 3, "minimum_branch_startup_kg": 0.1, "transfer_delay_minutes": 2,
                  "horizon_slots": 40}, seed=42).generate_instance()
        cls.example = source("YarnFlow", x, solve_flow_instance(x))

    def test_frozen_mass_before_arrival_and_reschedule(self):
        x, history = self.example["instance"], self.example["solution"]
        result = analyze_cpsat("YarnFlow", x, "rescheduling", history=history, cut=3, duration=2)
        self.assertEqual((result["baseline"], result["objective"]), (17, 19))
        state = result["state_before_arrivals"]
        self.assertEqual(state["pending_arrivals"]["stage1->stage2"], [[3, 4], [4, 4]])
        self.assertEqual(state["in_transit"]["stage1->stage2"], 8)
        self.assertEqual(state["raw"], 8)
        self.assertEqual(state["output_by_stage"]["stage1"], 4)
        self.assertEqual(state["input_by_edge"]["stage1->stage2"], 0)
        plan = expand_solution(result["schedule"])
        self.assertEqual(frozen_state("YarnFlow", x, plan, 3), state)
        self.assertFalse(any(3 <= row["slot"] < 5 for rows in plan["processing_kg_per_slot"].values() for row in rows))
        plan["departures_kg_per_slot"]["stage1->stage2"][0]["kg"] = 0.2
        with self.assertRaisesRegex(ValueError, "rewrote"):
            verify_history("YarnFlow", x, history, x, plan, 3)

    def test_all_machines_tested_and_schedule_replayed(self):
        rows = generate_analysis(self.example, languages=("zh",), cut=3, duration=2)
        self.assertEqual(len(rows), len(ANALYSIS_TASKS))
        for row in rows:
            validate_analysis(row)
            self.assertNotIn("solver_wall_time_seconds", row["messages"][0]["content"])
        trials = json.loads(rows[1]["messages"][2]["content"])["trials"]
        self.assertEqual({trial["machine"] for trial in trials}, set(STAGES))
        validate_analysis(rows[-1], replay=True)


class AnalysisExportTests(unittest.TestCase):
    def test_upgrade_cannot_reveal_held_out_problem(self):
        original = generate_analysis(shop(), tasks=("improvement",), languages=("zh",))[0]
        alternate = shop(processing_time_range=9)
        alternate["split"] = "test"
        held = generate_analysis(alternate, tasks=("counterfactual",), languages=("zh",))[0]
        self.assertIn(held["id"].split(".")[1], related_groups(original))
        with scratch() as tmp:
            path = tmp / "mixed.jsonl"
            path.write_text(json.dumps(original) + "\n" + json.dumps(held) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "crosses analysis splits"):
                list(read_analysis(path))

    def test_bound_tool_dispatch_rejects_a_changed_request(self):
        request = generate_analysis(shop(), tasks=("rescheduling",), cut=13)[0]["messages"][:2]
        self.assertEqual(json.loads(run_analysis_tool(request)["content"])["objective"], 25)
        request[1]["content"] = request[1]["content"].replace('"cut":13', '"cut":14')
        with self.assertRaisesRegex(ValueError, "approved request"):
            run_analysis_tool(request)

    def test_roles_replay_and_integrity(self):
        example = shop()
        rows = generate_analysis(example, cut=13)
        self.assertEqual(len(rows), 8)
        for row in rows:
            m = row["messages"]
            self.assertEqual([turn["role"] for turn in m], ["user", "assistant", "tool", "assistant"])
            self.assertTrue(m[1]["content"].endswith("</tool_call>"))
            self.assertNotIn('"objective":', m[1]["content"])
            self.assertIn(m[2]["content"], m[3]["content"])
            validate_analysis(row, replay=True)
        modified = copy.deepcopy(rows[-1])
        modified["messages"][-1]["content"] = "wrong"
        parts = modified["id"].split(".")
        parts[6] = digest(modified["messages"])
        modified["id"] = ".".join(parts)
        modified["lineage"] = digest([modified["id"], modified["split"]])
        with self.assertRaisesRegex(ValueError, "inconsistent"):
            validate_analysis(modified)
        rows[0]["split"] = "test"
        with self.assertRaises(ValueError):
            validate_analysis(rows[0])

    def test_export_split_filter_and_refuse_contamination(self):
        with scratch() as tmp, redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            samples = tmp / "samples"
            samples.mkdir()
            (samples / "a.json").write_text(json.dumps(shop()), encoding="utf-8")
            held = shop(processing_time_range=6)
            held["split"] = "test"
            (samples / "b.json").write_text(json.dumps(held), encoding="utf-8")
            output = tmp / "analysis.jsonl"
            args = ["--examples", str(samples), "--output", str(output), "--split", "test"]
            main(args)
            self.assertEqual(len(list(read_analysis(output, split="test"))), 8)
            self.assertFalse(list(read_analysis(output)))
            with self.assertRaises(SystemExit):
                main(args)
            conflict = shop(shift_calendar=[[2, 4]])
            conflict["split"] = "test"
            (samples / "c.json").write_text(json.dumps(conflict), encoding="utf-8")
            args[3] = str(tmp / "new.jsonl")
            with self.assertRaises(SystemExit):
                main(args)
            self.assertFalse((tmp / "new.jsonl").exists())


if __name__ == "__main__":
    unittest.main()
