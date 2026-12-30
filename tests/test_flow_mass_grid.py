"""Small, hand-built material-flow schedules independent of either solver."""

import copy
import json
import unittest
from fractions import Fraction

from fjsp_forge.yarn_flow.modeling import EDGES, SCHEMA_VERSION, STAGES, validate_flow_solution


def grid_witness(*, a=(1, 2), b=(3, 0), slot_minutes=1, quantum=0.1, feeder_lag=0):
    """Send each processed dose at the next boundary, with tight buffers."""
    def kg(n):
        return float(n * Fraction(str(quantum)))

    def rate(n):
        return float(n * Fraction(str(quantum)) * 60 / slot_minutes)

    def rows(start, units):
        return [{"slot": start + i, "kg": kg(n)} for i, n in enumerate(units) if n]

    full = [left + right for left, right in zip(a, b, strict=True)]
    starts = {"stage1": 0, "stage2": 1, "branch_a_stage3": 2, "branch_b_stage3": 2,
              "branch_a_stage4": 3, "branch_b_stage4": 3, "stage5": 4 + feeder_lag}
    doses = {s: a if s.startswith("branch_a") else b if s.startswith("branch_b") else full
             for s in STAGES}
    finish = starts["stage5"] + len(full)
    percent = 100 * sum(a) // sum(full)
    edges, departures = [], {}
    for source, target in EDGES:
        amounts = doses[target] if source == "stage2" else doses[source]
        delay = feeder_lag if target == "stage5" else 0
        edges.append({"source": source, "target": target,
                      "transfer_delay_minutes": delay * slot_minutes,
                      "transit_capacity_kg": kg(max(amounts)),
                      "transport_rate_kg_per_hour": rate(max(amounts))})
        departures[f"{source}->{target}"] = rows(starts[source] + 1, amounts)
    instance = {
        "schema_version": SCHEMA_VERSION,
        "time_unit": "minute", "mass_unit": "kg", "slot_minutes": slot_minutes,
        "mass_quantum_kg": quantum, "lot": {"quantity_kg": kg(sum(full))},
        "objective": "minimize_completion_time", "horizon_slots": finish,
        "stages": {
            stage: {"rate_kg_per_hour": rate(max(dose)),
                    **({"input_buffer_capacity_kg": kg(max(dose))} if stage not in ("stage1", "stage5") else {}),
                    **({"output_buffer_capacity_kg": kg(max(dose))} if stage != "stage5" else {})}
            for stage, dose in doses.items()
        },
        "edges": edges,
        "iti": {"from_stage": "stage1", "to_stage": "stage2", "mode": "not_before",
                "min_start_lag_minutes": slot_minutes},
        "split": {"mode": "fixed", "branch_a_min_percent": percent,
                  "branch_a_max_percent": percent, "branch_a_fixed_percent": percent},
        "merge": {"startup_threshold_kg": kg(full[0]),
                  "input_buffer_capacity_kg": {"branch_a": kg(max(a)), "branch_b": kg(max(b))},
                  "minimum_branch_startup_kg": {"branch_a": kg(a[0]), "branch_b": kg(b[0])},
                  "blend_ratio": {"branch_a_parts": sum(a), "branch_b_parts": sum(b)}},
        "assumptions": {"lossless": True, "machines_can_pause_between_slots": False,
                        "require_pipeline_overlap": True, "require_parallel_branches": True},
    }
    solution = {
        "status": "FEASIBLE", "objective": finish, "completion_time_minutes": finish * slot_minutes,
        "first_processing_slot": starts,
        "processing_kg_per_slot": {s: rows(starts[s], dose) for s, dose in doses.items()},
        "departures_kg_per_slot": departures,
        "stage5_consumption_by_branch_kg_per_slot": {
            s: rows(starts["stage5"], doses[s]) for s in ("branch_a_stage4", "branch_b_stage4")
        },
        "branch_a_total_kg": kg(sum(a)), "branch_b_total_kg": kg(sum(b)),
    }
    return instance, solution


class FlowMassGridTests(unittest.TestCase):
    def test_equal_blend_different_decimal_groupings(self):
        instance, schedule = grid_witness()
        instance["merge"]["blend_ratio"] = {"branch_a_parts": 1, "branch_b_parts": 1}
        self.assertNotEqual(0.1 + 0.2, 0.3)
        self.assertEqual(validate_flow_solution(instance, schedule), (True, []))

    def test_asymmetric_blend_and_tight_buffer_limits(self):
        instance, schedule = grid_witness(a=(3, 0), b=(1, 1), feeder_lag=1)
        self.assertNotEqual(3 * 0.2, 2 * 0.3)
        self.assertEqual(validate_flow_solution(instance, schedule), (True, []))
        for path, expected in (
            (("stages", "stage1", "output_buffer_capacity_kg"), "stage1 output buffer capacity violated"),
            (("stages", "stage2", "input_buffer_capacity_kg"), "stage2 input buffer capacity violated"),
            (("merge", "input_buffer_capacity_kg", "branch_a"), "stage5 branch_a buffer capacity violated"),
        ):
            changed = copy.deepcopy(instance)
            dest = changed
            for component in path[:-1]:
                dest = dest[component]
            dest[path[-1]] = round(dest[path[-1]] - 0.1, 1)
            with self.subTest(path=path):
                self.assertIn(expected, validate_flow_solution(changed, schedule)[1])

    def test_transfer_and_startup_limits_are_in_integer_quanta(self):
        instance, schedule = grid_witness(feeder_lag=1)
        self.assertEqual(validate_flow_solution(instance, schedule), (True, []))
        for key, value, reason in (("transit_capacity_kg", 0.2, "transit capacity violated"),
                                   ("transport_rate_kg_per_hour", 12, "transfer rate exceeded")):
            changed = copy.deepcopy(instance)
            edge = next(e for e in changed["edges"] if e["source"] == "branch_b_stage4")
            edge[key] = value
            self.assertIn(f"branch_b_stage4->stage5 {reason}", validate_flow_solution(changed, schedule)[1])
        instance["merge"]["startup_threshold_kg"] = 0.5
        instance["merge"]["minimum_branch_startup_kg"]["branch_a"] = 0.2
        valid, errors = validate_flow_solution(instance, schedule)
        self.assertFalse(valid)
        self.assertIn("stage5 started before minimum branch_a startup stock", errors)
        self.assertIn("stage5 started before total startup threshold", errors)

    def test_float_multiplication_and_accumulation_roundtrip(self):
        instance, schedule = grid_witness()
        schedule["branch_a_total_kg"] = 0.1 + 0.2
        schedule["branch_b_total_kg"] = 0.4 - 0.1
        for field in ("processing_kg_per_slot", "departures_kg_per_slot", "stage5_consumption_by_branch_kg_per_slot"):
            for entries in schedule[field].values():
                for entry in entries:
                    entry["kg"] = round(entry["kg"] * 10) * 0.1
        self.assertEqual(validate_flow_solution(instance, json.loads(json.dumps(schedule))), (True, []))

    def test_long_legacy_summary_is_tied_to_checked_doses(self):
        instance, schedule = grid_witness(a=(1,) * 1000, b=(1,) * 1000)
        total = 0.0
        for _ in range(1000):
            total += 0.1
        self.assertNotEqual(total, 100.0)
        schedule["branch_a_total_kg"] = total
        schedule["branch_b_total_kg"] = total
        self.assertEqual(validate_flow_solution(instance, schedule), (True, []))
        schedule["branch_a_total_kg"] = total + 1e-9
        self.assertIn("mass grid", validate_flow_solution(instance, schedule)[1][0])

    def test_rejects_hidden_off_grid_mass_in_each_representation(self):
        instance, schedule = grid_witness()
        for field in ("processing_kg_per_slot", "departures_kg_per_slot", "stage5_consumption_by_branch_kg_per_slot"):
            for offset in (0.05, 1e-9, -1e-12):
                changed = copy.deepcopy(schedule)
                next(iter(changed[field].values()))[0]["kg"] += offset
                with self.subTest(field=field, offset=offset):
                    valid, errors = validate_flow_solution(instance, changed)
                    self.assertFalse(valid)
                    self.assertIn("mass grid", errors[0])
        for branch in ("branch_a_total_kg", "branch_b_total_kg"):
            with self.subTest(branch=branch):
                changed = dict(schedule, **{branch: 0.30000000001})
                self.assertIn("mass grid", validate_flow_solution(instance, changed)[1][0])

    def test_nonzero_sub_quantum_input_cannot_round_to_zero(self):
        instance, schedule = grid_witness()
        for tiny in (1e-10, 1e-30, 5e-324):
            changed = copy.deepcopy(schedule)
            changed["processing_kg_per_slot"]["stage1"].append({"slot": 2, "kg": tiny})
            self.assertIn("mass grid", validate_flow_solution(instance, changed)[1][0])

    def test_exact_comparison_rejects_wrong_ratio_and_one_quantum_mismatch(self):
        instance, schedule = grid_witness()
        instance["merge"]["blend_ratio"] = {"branch_a_parts": 1, "branch_b_parts": 2}
        self.assertIn("stage5 cumulative consumption violates blend ratio",
                      validate_flow_solution(instance, schedule)[1])
        schedule["stage5_consumption_by_branch_kg_per_slot"]["branch_a_stage4"][1]["kg"] = 0.1
        valid, errors = validate_flow_solution(instance, schedule)
        self.assertFalse(valid)
        self.assertIn("stage-5 merged flow mismatch in slot 5", errors)
        self.assertIn("stage5 did not consume the full lot", errors)

    def test_unsupported_grids_are_not_silently_reinterpreted(self):
        for quantum in (1, 0.5):
            with self.subTest(quantum=quantum):
                self.assertFalse(validate_flow_solution(*grid_witness(slot_minutes=10, quantum=quantum))[0])


if __name__ == "__main__":
    unittest.main()
