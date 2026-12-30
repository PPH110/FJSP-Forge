"""Minute-grid boundary witnesses and gold constructions."""

from __future__ import annotations

import copy
import math
import unittest

from ortools.sat.python import cp_model

from fjsp_forge.yarn_flow.modeling import (
    SCHEMA_VERSION,
    EDGES,
    STAGES,
    build_flow_model,
    solve_flow_instance,
    validate_flow_instance,
    validate_flow_solution,
)
from scripts.build_flow_gold_benchmark import gold_analytical_witness, gold_cases


def boundary_instance(*, quantity=8, capacity=2, lag=0, iti=1, pausable=False):
    """Keep buffers generous so the tested overlap rule is the only obstacle."""
    return {
        "schema_version": SCHEMA_VERSION,
        "time_unit": "minute",
        "mass_unit": "kg",
        "slot_minutes": 1,
        "mass_quantum_kg": 0.1,
        "lot": {"quantity_kg": quantity},
        "stages": {
            stage: {
                "rate_kg_per_hour": capacity * 60,
                **({"input_buffer_capacity_kg": quantity}
                   if stage not in {"stage1", "stage5"} else {}),
                **({"output_buffer_capacity_kg": quantity}
                   if stage != "stage5" else {}),
            }
            for stage in STAGES
        },
        "edges": [
            {"source": source, "target": target,
              "transfer_delay_minutes": lag,
             "transit_capacity_kg": quantity,
             "transport_rate_kg_per_hour": None}
            for source, target in EDGES
        ],
        "iti": {"from_stage": "stage1", "to_stage": "stage2",
                "mode": "not_before", "min_start_lag_minutes": iti},
        "split": {"mode": "fixed", "branch_a_min_percent": 50,
                  "branch_a_max_percent": 50, "branch_a_fixed_percent": 50},
        "merge": {"startup_threshold_kg": 0,
                  "input_buffer_capacity_kg": {"branch_a": quantity, "branch_b": quantity},
                  "minimum_branch_startup_kg": {"branch_a": 1, "branch_b": 1},
                  "blend_ratio": None},
        "assumptions": {"lossless": True,
                        "machines_can_pause_between_slots": pausable,
                        "require_pipeline_overlap": True,
                        "require_parallel_branches": True},
        "objective": "minimize_completion_time",
        "horizon_slots": 24,
    }


def block(start, count=4, kg=1):
    return {slot: kg for slot in range(start, start + count)}


def witness(process):
    """Hand-construct transfers one slot after production and a 50/50 merge."""
    def rows(values):
        return [{"slot": slot, "kg": kg} for slot, kg in sorted(values.items())]

    depart = {}
    for source, target in EDGES:
        factor = 0.5 if source == "stage2" else 1
        depart[f"{source}->{target}"] = rows(
            {slot + 1: kg * factor for slot, kg in process[source].items()}
        )
    finish = max(process["stage5"]) + 1
    branch_mass = sum(process["stage2"].values()) / 2
    return {
        "status": "FEASIBLE",
        "objective": finish,
        "completion_time_minutes": finish,
        "first_processing_slot": {stage: min(values) for stage, values in process.items()},
        "processing_kg_per_slot": {stage: rows(values) for stage, values in process.items()},
        "departures_kg_per_slot": depart,
        "stage5_consumption_by_branch_kg_per_slot": {
            feeder: rows({slot: kg / 2 for slot, kg in process["stage5"].items()})
            for feeder in ("branch_a_stage4", "branch_b_stage4")
        },
        "branch_a_total_kg": branch_mass,
        "branch_b_total_kg": branch_mass,
    }


def ordinary_process(*, start2=1):
    return {
        "stage1": block(0, kg=2),
        "stage2": block(start2, kg=2),
        "branch_a_stage3": block(start2 + 1),
        "branch_b_stage3": block(start2 + 1),
        "branch_a_stage4": block(start2 + 2),
        "branch_b_stage4": block(start2 + 2),
        "stage5": block(start2 + 3, kg=2),
    }


def full_rate_witness(instance):
    """Hand-constructed full-rate witness for the one-minute grid."""
    capacity = instance["stages"]["stage1"]["rate_kg_per_hour"] / 60
    periods = int(instance["lot"]["quantity_kg"] / capacity)
    lag = math.ceil(instance["edges"][0]["transfer_delay_minutes"])
    start2 = max(1 + lag, math.ceil(instance["iti"]["min_start_lag_minutes"]))
    return witness({
        "stage1": block(0, periods, capacity),
        "stage2": block(start2, periods, capacity),
        "branch_a_stage3": block(start2 + 1 + lag, periods, capacity / 2),
        "branch_b_stage3": block(start2 + 1 + lag, periods, capacity / 2),
        "branch_a_stage4": block(start2 + 2 * (1 + lag), periods, capacity / 2),
        "branch_b_stage4": block(start2 + 2 * (1 + lag), periods, capacity / 2),
        "stage5": block(start2 + 3 * (1 + lag), periods, capacity),
    })


def replace_path(value, path, replacement):
    for part in path[:-1]:
        value = value[part]
    value[path[-1]] = replacement


class FlowOverlapBoundaryTests(unittest.TestCase):
    def assert_fixed_schedule(self, instance, result, expected_errors=()):
        valid, errors = validate_flow_solution(instance, result)
        self.assertEqual(errors, list(expected_errors))
        self.assertEqual(valid, not expected_errors)

        built = build_flow_model(instance)
        vectors = []
        for stage in STAGES:
            vectors.append((built["processed"][stage], result["processing_kg_per_slot"][stage]))
        for source, target in EDGES:
            vectors.append((built["departures"][(source, target)],
                            result["departures_kg_per_slot"][f"{source}->{target}"]))
        for variable, feeder in (("consume_a", "branch_a_stage4"),
                                 ("consume_b", "branch_b_stage4")):
            vectors.append((built[variable],
                            result["stage5_consumption_by_branch_kg_per_slot"][feeder]))
        for variables, rows in vectors:
            self.assertTrue(all(row["kg"] == int(row["kg"]) for row in rows))
            amounts = {row["slot"]: int(row["kg"] * 10) for row in rows}
            for slot, variable in enumerate(variables):
                built["model"].add(variable == amounts.get(slot, 0))
        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = 5
        solver.parameters.num_search_workers = 1
        status = solver.solve(built["model"])
        expected_status = cp_model.INFEASIBLE if expected_errors else cp_model.OPTIMAL
        self.assertEqual(status, expected_status, solver.status_name(status))

    def test_machine2_may_start_in_machine1_final_positive_slot(self):
        result = witness(ordinary_process(start2=3))
        self.assertEqual(result["first_processing_slot"]["stage2"], 3)
        self.assertEqual(result["processing_kg_per_slot"]["stage1"][-1]["slot"], 3)
        self.assert_fixed_schedule(boundary_instance(), result)

    def test_startup_after_machine1_finishes_requires_overlap_switch_off(self):
        instance = boundary_instance()
        result = witness(ordinary_process(start2=4))
        self.assert_fixed_schedule(instance, result, ["stage1 must be processing at stage2 startup"])
        instance["assumptions"]["require_pipeline_overlap"] = False
        self.assert_fixed_schedule(instance, result)

    def test_each_branch_level_must_independently_have_a_shared_slot(self):
        for missing_level in (3, 4):
            with self.subTest(missing_level=missing_level):
                instance = boundary_instance()
                process = ordinary_process()
                if missing_level == 3:
                    process["branch_b_stage3"] = block(6)
                    process["branch_a_stage4"] = block(7)
                    process["branch_b_stage4"] = block(7)
                else:
                    process["branch_b_stage4"] = block(7)
                process["stage5"] = block(8, kg=2)
                result = witness(process)
                self.assert_fixed_schedule(instance, result,
                                           [f"stage{missing_level} branches never process in parallel"])
                instance["assumptions"]["require_parallel_branches"] = False
                self.assert_fixed_schedule(instance, result)

    def test_branch_levels_may_use_different_parallel_witness_slots(self):
        process = ordinary_process()
        process["branch_a_stage4"] = block(6)
        process["branch_b_stage4"] = block(6)
        process["stage5"] = block(7, kg=2)
        self.assertFalse(set(process["branch_a_stage3"]) & set(process["branch_a_stage4"]))
        self.assert_fixed_schedule(boundary_instance(), witness(process))

    def test_overlap_and_parallel_switches_are_independent(self):
        process = ordinary_process(start2=4)
        process["branch_b_stage3"] = block(9)
        process["branch_b_stage4"] = block(10)
        process["stage5"] = block(14, kg=2)
        result = witness(process)
        for overlap in (False, True):
            for parallel in (False, True):
                with self.subTest(overlap=overlap, parallel=parallel):
                    instance = boundary_instance()
                    instance["assumptions"].update(require_pipeline_overlap=overlap,
                                                   require_parallel_branches=parallel)
                    errors = ["stage1 must be processing at stage2 startup"] if overlap else []
                    if parallel:
                        errors += [f"stage{level} branches never process in parallel" for level in (3, 4)]
                    self.assert_fixed_schedule(instance, result, errors)

    def test_pausable_machine1_must_actually_process_at_machine2_startup(self):
        instance = boundary_instance(pausable=True)
        process = {
            "stage1": {0: 2, 1: 2, 4: 2, 5: 2},
            "stage2": {2: 2, 3: 2, 5: 2, 6: 2},
            "branch_a_stage3": {3: 1, 4: 1, 6: 1, 7: 1},
            "branch_b_stage3": {3: 1, 4: 1, 6: 1, 7: 1},
            "branch_a_stage4": {4: 1, 5: 1, 7: 1, 8: 1},
            "branch_b_stage4": {4: 1, 5: 1, 7: 1, 8: 1},
            "stage5": {5: 2, 6: 2, 8: 2, 9: 2},
        }
        self.assertTrue(set(process["stage1"]) & set(process["stage2"]))
        self.assertNotIn(min(process["stage2"]), process["stage1"])
        result = witness(process)
        self.assert_fixed_schedule(instance, result, ["stage1 must be processing at stage2 startup"])
        instance["assumptions"]["require_pipeline_overlap"] = False
        self.assert_fixed_schedule(instance, result)

    def test_pausable_branch_envelopes_do_not_establish_actual_parallel_processing(self):
        for missing_level in (3, 4):
            with self.subTest(missing_level=missing_level):
                instance = boundary_instance(pausable=True)
                process = ordinary_process()
                if missing_level == 3:
                    process["branch_a_stage3"] = dict.fromkeys((2, 4, 6, 8), 1)
                    process["branch_b_stage3"] = dict.fromkeys((3, 5, 7, 9), 1)
                    process["branch_a_stage4"] = block(10)
                    process["branch_b_stage4"] = block(10)
                    process["stage5"] = block(14, kg=2)
                else:
                    process["branch_a_stage4"] = dict.fromkeys((3, 5, 7, 9), 1)
                    process["branch_b_stage4"] = dict.fromkeys((4, 6, 8, 10), 1)
                    process["stage5"] = block(11, kg=2)
                left, right = (set(process[f"branch_{branch}_stage{missing_level}"])
                               for branch in ("a", "b"))
                self.assertLess(max(min(left), min(right)), min(max(left), max(right)))
                self.assertFalse(left & right)
                result = witness(process)
                self.assert_fixed_schedule(instance, result,
                                           [f"stage{missing_level} branches never process in parallel"])
                instance["assumptions"]["require_parallel_branches"] = False
                self.assert_fixed_schedule(instance, result)

    def test_pauses_remain_legal_when_both_actual_overlap_requirements_hold(self):
        process = ordinary_process()
        process["branch_a_stage3"] = dict.fromkeys((2, 4, 6, 8), 1)
        process["branch_b_stage3"] = dict.fromkeys((3, 4, 7, 9), 1)
        process["branch_a_stage4"] = block(10)
        process["branch_b_stage4"] = block(10)
        process["stage5"] = block(14, kg=2)
        self.assertEqual(set(process["branch_a_stage3"]) & set(process["branch_b_stage3"]), {4})
        self.assert_fixed_schedule(boundary_instance(pausable=True), witness(process))


class FlowInputBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.instance = boundary_instance()
        self.result = witness(ordinary_process())
        self.assertEqual(validate_flow_solution(self.instance, self.result), (True, []))

    def assert_rejected_result(self, result):
        valid, errors = validate_flow_solution(self.instance, result)
        self.assertFalse(valid)
        self.assertTrue(errors)

    def test_instance_numeric_fields_reject_booleans_text_and_nonfinite_values(self):
        paths = (
            ("mass_quantum_kg",), ("lot", "quantity_kg"),
            ("stages", "stage1", "rate_kg_per_hour"),
            ("stages", "stage2", "input_buffer_capacity_kg"),
            ("stages", "stage1", "output_buffer_capacity_kg"),
            ("edges", 0, "transfer_delay_minutes"), ("edges", 0, "transit_capacity_kg"),
            ("edges", 0, "transport_rate_kg_per_hour"),
            ("iti", "min_start_lag_minutes"), ("merge", "startup_threshold_kg"),
            ("merge", "input_buffer_capacity_kg", "branch_a"),
            ("merge", "minimum_branch_startup_kg", "branch_a"),
        )
        for path in paths:
            for value in (True, False, "1", "12", "invalid", [], {}, 1j, float("inf"), float("nan")):
                with self.subTest(path=path, value=value):
                    instance = copy.deepcopy(self.instance)
                    replace_path(instance, path, value)
                    with self.assertRaises(ValueError):
                        validate_flow_instance(instance)

    def test_instance_time_grid_and_integer_fields_reject_coercible_values(self):
        paths = (("slot_minutes",), ("horizon_slots",),
                 ("split", "branch_a_min_percent"), ("split", "branch_a_max_percent"),
                 ("split", "branch_a_fixed_percent"))
        for path in paths:
            for value in (True, False, 10.0, 50.0, "10", "50", None, float("inf"), float("nan")):
                with self.subTest(path=path, value=value):
                    instance = copy.deepcopy(self.instance)
                    replace_path(instance, path, value)
                    with self.assertRaises(ValueError):
                        validate_flow_instance(instance)

    def test_required_assumptions_are_explicit_booleans(self):
        for field in ("lossless", "machines_can_pause_between_slots",
                      "require_pipeline_overlap", "require_parallel_branches"):
            for value in (None, 0, 1, "true", "false", [], {}):
                with self.subTest(field=field, value=value):
                    instance = copy.deepcopy(self.instance)
                    instance["assumptions"][field] = value
                    with self.assertRaises(ValueError):
                        validate_flow_instance(instance)

    def test_all_sparse_slot_fields_reject_noninteger_types_without_raising(self):
        paths = (("processing_kg_per_slot", "stage1"),
                 ("departures_kg_per_slot", "stage1->stage2"),
                 ("stage5_consumption_by_branch_kg_per_slot", "branch_a_stage4"))
        for group, stage in paths:
            path = (group, stage, 0, "slot")
            slot = self.result[group][stage][0]["slot"]
            for value in (True, False, float(slot), str(slot), None, [], float("inf"), float("nan")):
                with self.subTest(path=path, value=value):
                    result = copy.deepcopy(self.result)
                    replace_path(result, path, value)
                    self.assert_rejected_result(result)

    def test_all_sparse_mass_fields_reject_boolean_text_and_nonnumeric_values(self):
        paths = (("processing_kg_per_slot", "branch_a_stage3", 0, "kg"),
                 ("departures_kg_per_slot", "stage2->branch_a_stage3", 0, "kg"),
                 ("stage5_consumption_by_branch_kg_per_slot", "branch_a_stage4", 0, "kg"))
        for path in paths:
            for value in (True, False, "1", "invalid", None, [], {}, 1j,
                          float("inf"), float("nan"), 10 ** 400):
                with self.subTest(path=path, value=value):
                    result = copy.deepcopy(self.result)
                    replace_path(result, path, value)
                    self.assert_rejected_result(result)

    def test_first_slots_and_completion_claims_require_actual_integers(self):
        claims = {("first_processing_slot", "stage1"): 0,
                  ("first_processing_slot", "stage2"): 1,
                  ("objective",): self.result["objective"],
                  ("completion_time_minutes",): self.result["completion_time_minutes"]}
        for path, claim in claims.items():
            for value in (True, False, float(claim), str(claim), None, [], float("inf"), float("nan")):
                with self.subTest(path=path, value=value):
                    result = copy.deepcopy(self.result)
                    replace_path(result, path, value)
                    self.assert_rejected_result(result)
        for value in (-1, self.instance["horizon_slots"]):
            with self.subTest(first_slot=value):
                result = copy.deepcopy(self.result)
                result["first_processing_slot"]["stage1"] = value
                self.assert_rejected_result(result)

    def test_reported_branch_totals_reject_invalid_types_without_raising(self):
        self.instance = boundary_instance(quantity=2)
        self.instance["assumptions"]["require_pipeline_overlap"] = False
        self.result = full_rate_witness(self.instance)
        self.assertEqual(validate_flow_solution(self.instance, self.result), (True, []))
        for field in ("branch_a_total_kg", "branch_b_total_kg"):
            # True would otherwise compare equal to the actual 1 kg total.
            for value in (True, False, "1", None, [], {}, 1j, float("inf"), float("nan"), 10 ** 400):
                with self.subTest(field=field, value=value):
                    result = copy.deepcopy(self.result)
                    result[field] = value
                    self.assert_rejected_result(result)

    def test_positive_sub_quantum_mass_cannot_fake_startup_overlap(self):
        result = witness(ordinary_process(start2=4))
        self.assertEqual(validate_flow_solution(self.instance, result),
                         (False, ["stage1 must be processing at stage2 startup"]))
        result["processing_kg_per_slot"]["stage1"].append({"slot": 4, "kg": 1e-9})
        valid, errors = validate_flow_solution(self.instance, result)
        self.assertFalse(valid)
        self.assertTrue(any("mass grid" in error for error in errors), errors)

    def test_integer_and_float_mass_values_preserve_the_existing_format(self):
        for value in (1, 1.0):
            with self.subTest(value=value):
                result = copy.deepcopy(self.result)
                result["processing_kg_per_slot"]["branch_a_stage3"][0]["kg"] = value
                self.assertEqual(validate_flow_solution(self.instance, result), (True, []))
        instance = copy.deepcopy(self.instance)
        instance["mass_quantum_kg"] = 1.0
        with self.assertRaises(ValueError):
            validate_flow_instance(instance)


class AnalyticFlowDomainBoundaryTests(unittest.TestCase):
    def test_every_gold_case_admits_its_full_rate_construction_with_startup_overlap(self):
        for case in gold_cases():
            with self.subTest(case=case["id"]):
                instance = case["instance"]
                capacity = instance["stages"]["stage1"]["rate_kg_per_hour"] // 6
                duration, remainder = divmod(instance["lot"]["quantity_kg"] * 10, capacity)
                self.assertEqual(remainder, 0)
                self.assertEqual(capacity % 2, 0)
                self.assertTrue(all(stage["rate_kg_per_hour"] == capacity * 6
                                    for stage in instance["stages"].values()))
                self.assertEqual(len({edge["transfer_delay_minutes"] for edge in instance["edges"]}), 1)
                self.assertTrue(all(edge["transport_rate_kg_per_hour"] is None for edge in instance["edges"]))
                self.assertEqual(instance["mass_quantum_kg"], 0.1)
                self.assertEqual(instance["slot_minutes"], 1)
                self.assertEqual(instance["split"]["branch_a_fixed_percent"], 50)
                self.assertIsNone(instance["merge"]["blend_ratio"])
                self.assertEqual(instance["merge"]["startup_threshold_kg"], 0)
                self.assertEqual(instance["merge"]["minimum_branch_startup_kg"], {"branch_a": 1, "branch_b": 1})
                self.assertTrue(instance["assumptions"]["require_pipeline_overlap"])
                self.assertTrue(instance["assumptions"]["require_parallel_branches"])
                result = gold_analytical_witness(instance)
                self.assertLess(result["first_processing_slot"]["stage2"], duration)
                self.assertEqual(result["objective"], case["expected_completion_slots"])
                self.assertEqual(validate_flow_solution(instance, result), (True, []))

    def test_one_minute_gold_waits_for_each_preserved_one_kg_feeder_minimum(self):
        case = gold_cases()[0]
        instance = case["instance"]
        result = gold_analytical_witness(instance)
        ready = 13  # Stage-2 start at minute 10, then three zero-delay handoffs.
        self.assertEqual(result["first_processing_slot"]["stage5"], 22)
        self.assertEqual(result["objective"], 72)
        self.assertEqual(result["processing_kg_per_slot"]["branch_a_stage4"][0]["kg"], 0.1)
        self.assertAlmostEqual(sum(r["kg"] for r in result["departures_kg_per_slot"]["branch_a_stage4->stage5"]
                                   if r["slot"] <= ready + 8), 0.9)
        too_early = copy.deepcopy(result)
        for field in ("processing_kg_per_slot", "stage5_consumption_by_branch_kg_per_slot"):
            for stage, rows in too_early[field].items():
                if field == "stage5_consumption_by_branch_kg_per_slot" or stage == "stage5":
                    for row in rows:
                        row["slot"] -= 1
        too_early["first_processing_slot"]["stage5"] -= 1
        too_early["objective"] -= 1
        too_early["completion_time_minutes"] -= 1
        valid, errors = validate_flow_solution(instance, too_early)
        self.assertFalse(valid)
        self.assertIn("stage5 started before minimum branch_a startup stock", errors)
        self.assertIn("stage5 started before minimum branch_b startup stock", errors)

    def test_analytic_full_rate_formula_is_not_a_general_overlap_oracle(self):
        # With n=1 and S2=1, the full-rate machine 1 has already finished.
        # A valid overlapping schedule must throttle and completes one slot later.
        instance = boundary_instance(quantity=2)
        result = full_rate_witness(instance)
        self.assertEqual(result["objective"], 5)
        self.assertEqual(validate_flow_solution(instance, result),
                         (False, ["stage1 must be processing at stage2 startup"]))
        overlapping = solve_flow_instance(instance, time_limit_seconds=5)
        self.assertEqual(overlapping["status"], "OPTIMAL")
        self.assertEqual(overlapping["objective"], 6)
        self.assertEqual(validate_flow_solution(instance, overlapping), (True, []))
        instance["assumptions"]["require_pipeline_overlap"] = False
        self.assertEqual(validate_flow_solution(instance, result), (True, []))
        relaxed = solve_flow_instance(instance, time_limit_seconds=5)
        self.assertEqual(relaxed["status"], "OPTIMAL")
        self.assertEqual(relaxed["objective"], 5)


if __name__ == "__main__":
    unittest.main()
