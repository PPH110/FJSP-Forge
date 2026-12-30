"""Calendar, resource, automatic-bound and frozen-history checks on the minute grid."""

import copy
import unittest

from fjsp_forge.yarn_flow.calendar import preparation_slots, explicit_horizon
from fjsp_forge.yarn_flow.modeling import (
    solve_flow_instance, validate_flow_solution, starter_feasible_schedule, validate_flow_instance,
)
from fjsp_forge.yarn_flow.program import build_standalone_flow_code, parse_instance_from_code
from fjsp_forge.yarn_flow.texts import physical_ir
from generators.YarnFlow.Generator import Generator, default_flow_instance
from tests.test_flow_fine_program import fine_instance, run_target


class FlowCalendarTests(unittest.TestCase):
    def compare(self, x, expected=None):
        first = solve_flow_instance(x, 12)
        second = run_target(x)
        for key in ("status", "objective", "secondary_value", "tardiness_minutes"):
            self.assertEqual(first.get(key), second.get(key), key)
        if expected == "INFEASIBLE":
            self.assertEqual(first["status"], expected)
        else:
            if expected is not None:
                self.assertEqual(first["objective"], expected)
            for answer in (first, second):
                self.assertEqual(answer["status"], "OPTIMAL")
                self.assertEqual(validate_flow_solution(x, answer), (True, []))
                self.assertEqual(validate_flow_solution(physical_ir(x), answer), (True, []))
        return first

    def test_pause_resume_half_open_and_hard_deadline(self):
        x = dict(fine_instance(), shift_calendar=[[2, 4], [3, 5], [4, 5]], due_date_minutes=10)
        r = self.compare(x, 12)
        self.assertEqual(r["tardiness_minutes"], 2)
        positive = {v["slot"] for v in r["processing_kg_per_slot"]["stage1"]}
        self.assertTrue({1, 5} <= positive)
        self.assertFalse(positive & {2, 3, 4})
        self.compare(dict(x, deadline_minutes=11), "INFEASIBLE")
        self.compare(dict(x, deadline_minutes=12), 12)
        self.compare(dict(x, pause_policy="non_interruptible"), 14)
        self.assertFalse(validate_flow_solution(dict(x, pause_policy="non_interruptible"), r)[0])

    def test_release_setup_and_shared_operators(self):
        x = dict(fine_instance(), release_time_minutes=3, setup_times={"stage1": 2, "stage2": 2},
                 machine_available_from={"stage1": 1}, shared_resources={"operators": 1})
        result = self.compare(x)
        prep = preparation_slots(x, result)
        self.assertFalse(prep["stage1"] & prep["stage2"])
        self.assertEqual(len(prep["stage1"]), 2)
        late = self.compare(dict(x, allow_anticipatory_setup=False))
        self.assertGreaterEqual(late["first_processing_slot"]["stage1"], 5)
        self.assertGreater(late["objective"], result["objective"])
        self.assertFalse(validate_flow_solution(dict(x, allow_anticipatory_setup=False), result)[0])

    def test_restarts_and_resource_replay(self):
        x = dict(fine_instance(), shift_calendar=[[2, 4]], restart_times={"stage1": 2},
                 secondary_objective="restarts", dispatch_during_downtime=False)
        r = self.compare(x)
        self.assertIsInstance(r["secondary_value"], int)
        for rows in r["departures_kg_per_slot"].values():
            self.assertFalse(any(2 <= v["slot"] < 4 for v in rows))
        self.assertFalse(validate_flow_solution(x, dict(r, secondary_value=r["secondary_value"] + 1))[0])
        y = dict(fine_instance(), secondary_objective="inventory")
        plan = self.compare(y, 9)
        self.assertEqual(plan["secondary_value"], 80)
        self.assertFalse(validate_flow_solution(dict(y, shared_resources={"transport_rate_kg_per_hour": 12}), plan)[0])
        self.compare(dict(fine_instance(), shared_resources={"transport_rate_kg_per_hour": 48},
                          pause_policy="flexible"))

    def test_recovery_and_no_automatic_bound_in_code_or_ir(self):
        low = Generator(dict(tier="basic", quantity_kg=2, iti_minutes=1,
                             stage_rates_kg_per_hour={"stage1": 6}), seed=42).generate_instance()
        odd = default_flow_instance("odd", 1, tier="transfer", quantity_kg=2.1,
                                    transfer_delay_minutes=0, iti_minutes=10)
        for x, finish in ((low, 28), (odd, 19)):
            self.assertIsNone(explicit_horizon(x))
            self.assertIsNone(parse_instance_from_code(build_standalone_flow_code(x))["horizon_slots"])
            self.assertEqual(validate_flow_solution(x, starter_feasible_schedule(x)), (True, []))
            self.compare(x, finish)
            self.compare(dict(x, horizon_slots=finish-1), "INFEASIBLE")

    def test_twenty_kg_calendar_counterfactual_and_expansion(self):
        x = default_flow_instance("demo", 178596106)
        self.compare(x, 55)
        pause = default_flow_instance("demo", 178596106, shift_calendar=[[20, 25]])
        self.compare(pause, 60)
        continuous = dict(pause, pause_policy="non_interruptible")
        self.assertLess(continuous["horizon_slots"], 80)
        self.compare(continuous, 80)
        self.compare(dict(continuous, auto_horizon=False), "INFEASIBLE")

    def test_restart_must_fit_before_the_next_outage(self):
        x = dict(fine_instance(), downtimes={"stage1": [[2, 3], [4, 5]]}, restart_times={"stage1": 2})
        r = self.compare(x)
        self.assertGreaterEqual(r["first_processing_slot"]["stage1"], 3)

    def test_history_freezes_doses_and_setup_before_cut(self):
        x = dict(fine_instance(), setup_times={"stage1": 2})
        r = self.compare(x)
        y = dict(x, shift_calendar=[[5, 7]])
        for cut in (1, 5):
            updated = solve_flow_instance(y, history=r, freeze_until=cut)
            self.assertEqual(validate_flow_solution(y, updated), (True, []))
            for group in ("processing_kg_per_slot", "departures_kg_per_slot", "stage5_consumption_by_branch_kg_per_slot"):
                for s in r[group]:
                    def past(plan):
                        return [v for v in plan[group][s] if v["slot"] < cut]
                    self.assertEqual(past(r), past(updated))
            self.assertEqual(preparation_slots(y, updated)["stage1"], {0, 1})

    def test_input_guards_and_calendar_on_stage_one(self):
        x = dict(fine_instance(), downtimes={"stage1": [[0, 2], [1, 3]]})
        self.compare(x, 12)
        for opts in ({"shift_calendar": [[5, 5]]}, {"downtimes": {"invalid": [[0, 1]]}},
                     {"shift_calender": [[1, 2]]}, {"downtime": {"stage2": [[0, 1]]}},
                     {"machine_available_from": {"stage1": True}}, {"setup_times": {"stage5": -1}},
                     {"shared_resources": {"operators": 0}}, {"shared_resources": {"transport_rate_kg_per_hour": 7}},
                     {"secondary_objective": "other"}, {"release_time_minutes": 1.0}):
            with self.subTest(opts=opts), self.assertRaises(ValueError):
                validate_flow_instance(dict(copy.deepcopy(x), **opts))
