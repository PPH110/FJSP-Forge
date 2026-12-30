"""Compare independent minute-grid targets against the inventory model."""
from __future__ import annotations

import contextlib
import copy
import io
import json
import random
import unittest

from fjsp_forge.yarn_flow.modeling import (
    EDGES, STAGES, SCHEMA_VERSION, solve_flow_instance, validate_flow_instance, validate_flow_solution,
)
from fjsp_forge.yarn_flow.program import build_standalone_flow_code


def fine_instance():
    return {
        "schema_version": SCHEMA_VERSION, "time_unit": "minute", "mass_unit": "kg",
        "slot_minutes": 1, "mass_quantum_kg": 0.1, "horizon_slots": 30,
        "objective": "minimize_completion_time", "lot": {"quantity_kg": 2},
        "stages": {s: {"rate_kg_per_hour": 24,
                       **({"input_buffer_capacity_kg": 2} if s not in {"stage1", "stage5"} else {}),
                       **({"output_buffer_capacity_kg": 2} if s != "stage5" else {})} for s in STAGES},
        "edges": [{"source": a, "target": b, "transfer_delay_minutes": 0,
                   "transit_capacity_kg": 2, "transport_rate_kg_per_hour": None} for a, b in EDGES],
        "iti": {"from_stage": "stage1", "to_stage": "stage2", "mode": "not_before", "min_start_lag_minutes": 1},
        "split": {"mode": "fixed", "branch_a_min_percent": 50,
                  "branch_a_max_percent": 50, "branch_a_fixed_percent": 50},
        "merge": {"startup_threshold_kg": 0, "blend_ratio": None,
                  "minimum_branch_startup_kg": {"branch_a": 0.1, "branch_b": 0.1},
                  "input_buffer_capacity_kg": {"branch_a": 2, "branch_b": 2}},
        "assumptions": {"lossless": True, "machines_can_pause_between_slots": False,
                        "require_pipeline_overlap": True, "require_parallel_branches": True},
    }


def run_target(instance):
    code = build_standalone_flow_code(instance, time_limit_seconds=15)
    namespace = {}
    with contextlib.redirect_stdout(io.StringIO()):
        exec(compile(code, "<trusted-generated-test-target>", "exec"), namespace)
    return namespace["RESULT"]


class FineFlowProgramTests(unittest.TestCase):
    def compare(self, instance, expected=None):
        validate_flow_instance(instance)
        current = run_target(instance)
        prior = solve_flow_instance(instance, 15)
        self.assertEqual(current["status"], prior["status"], (current, prior))
        self.assertEqual(current["objective"], prior["objective"], (current, prior))
        if expected is not None:
            self.assertEqual(current["objective"], expected)
        if current["status"] == "OPTIMAL":
            self.assertEqual(validate_flow_solution(instance, current), (True, []))
            self.assertEqual(validate_flow_solution(instance, prior), (True, []))
        return current

    def test_unknown_schema_is_rejected_before_rendering(self):
        with self.assertRaises(ValueError):
            build_standalone_flow_code(dict(fine_instance(), schema_version="unknown"))

    def test_fine_equal_rates_independently_attain_the_pipeline_bound(self):
        self.compare(fine_instance(), expected=9)

    def test_omitted_iti_minimum_defaults_to_zero(self):
        x = fine_instance()
        del x["iti"]["min_start_lag_minutes"]
        result = run_target(x)
        x["iti"]["min_start_lag_minutes"] = 0
        self.assertEqual((result["status"], result["objective"]), ("OPTIMAL", 9))
        self.assertEqual(validate_flow_solution(x, result), (True, []))

    def test_fine_delay_and_transit_capacity(self):
        x = fine_instance()
        for edge in x["edges"]:
            edge.update(transfer_delay_minutes=2, transit_capacity_kg=0.5, transport_rate_kg_per_hour=18)
        self.compare(x)

    def test_fine_pause_asymmetric_blend_and_seeded_rates(self):
        x = fine_instance()
        x["assumptions"]["machines_can_pause_between_slots"] = True
        x["split"].update(mode="bounded", branch_a_min_percent=30, branch_a_max_percent=70)
        x["merge"].update(blend_ratio={"branch_a_parts": 3, "branch_b_parts": 2}, startup_threshold_kg=0.3)
        rng = random.Random(29)
        for values in x["stages"].values():
            values["rate_kg_per_hour"] = rng.choice((12, 18, 24, 30))
        for e in x["edges"]:
            e["transfer_delay_minutes"] = rng.choice((0, 1, 2))
        result = self.compare(x)
        self.assertEqual((result["branch_a_total_kg"], result["branch_b_total_kg"]), (1.2, 0.8))

    def test_minima_zero_and_overlap_switches(self):
        x = fine_instance()
        x["merge"]["minimum_branch_startup_kg"] = {"branch_a": 0, "branch_b": 0}
        x["assumptions"].update(require_pipeline_overlap=False, require_parallel_branches=False)
        x["iti"]["min_start_lag_minutes"] = 0
        x["edges"][-1]["transfer_delay_minutes"] = 7
        self.compare(x)

    def test_unrepresentable_blend_and_impossible_horizon(self):
        x = fine_instance()
        x["merge"]["blend_ratio"] = {"branch_a_parts": 3, "branch_b_parts": 2}
        self.compare(x)
        x = fine_instance()
        x["horizon_slots"] = 8
        result = self.compare(x)
        self.assertEqual(result["status"], "INFEASIBLE")

    def test_no_provenance_or_answer_literals_and_rounds_kg(self):
        x = fine_instance()
        alias = copy.deepcopy(x)
        alias.update(instance_id="hidden-id", tier="hidden-tier", seed=998877)
        alias["lot"]["id"] = "hidden-lot"
        code = build_standalone_flow_code(x)
        self.assertEqual(code, build_standalone_flow_code(alias))
        for forbidden in ("hidden-id", "hidden-tier", "998877", "hidden-lot", "import fjsp_forge", "from fjsp_forge"):
            self.assertNotIn(forbidden, code)
        self.assertIn("solver.parameters.max_time_in_seconds = 120.0", code)
        result = run_target(x)
        for group in ("processing_kg_per_slot", "departures_kg_per_slot", "stage5_consumption_by_branch_kg_per_slot"):
            for rows in result[group].values():
                for row in rows:
                    self.assertEqual(row["kg"], round(row["kg"], 10))


if __name__ == "__main__":
    unittest.main()
