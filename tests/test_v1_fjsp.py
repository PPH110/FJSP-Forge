"""V1 FJSP generation, calendar pairing, modeling and independent checks."""

import ast
import copy
import json
import unittest
from unittest.mock import patch

from ortools.sat.python import cp_model

from generators.FJSP.Generator import DEFAULT_PARAMETERS, Generator, resolve_parameters, without_breaks
from fjsp_forge.fjsp import modeling
from fjsp_forge.fjsp.schema import physical_ir, validate_fjsp_instance


def sample(seed=0, **parameters):
    generator = Generator(parameters, seed)
    model = generator.generate_instance()
    assert isinstance(model, cp_model.CpModel)
    return generator.instance


def small(**overrides):
    config = {"num_jobs": 1, "operations_per_job": 1, "num_machines": 1,
              "processing_time_range": 5, "release_time_range": 0, "preset": "basic"}
    return sample(**(config | overrides))


def one_row():
    return {"status": "OPTIMAL", "objective_type": "makespan", "objective_value": 5,
            "time_unit": "minute", "makespan": 5,
            "schedule": [{"operation": "J1-O1", "machine": "M1", "start": 0, "end": 5}]}


class GeneratorTests(unittest.TestCase):
    def test_defaults_and_precedence(self):
        self.assertEqual(resolve_parameters(), DEFAULT_PARAMETERS)
        self.assertEqual(resolve_parameters()["time_unit"], "minute")
        for level, jobs in [("basic", (2, 4)), ("intermediate", (4, 8)), ("advanced", (8, 15))]:
            self.assertEqual(resolve_parameters({"preset": level})["num_jobs"], jobs)
            x = sample(preset=level, num_jobs=4, downtime_probability=0)
            self.assertEqual(len(x["jobs"]), 4)
            self.assertFalse(x["downtimes"])
        self.assertTrue(any(sample(i)["features"] for i in range(10)))

    def test_seed_replay_and_reuse(self):
        first = Generator(seed=None)
        first.generate_instance()
        self.assertIs(type(first.seed), int)
        self.assertEqual(first.instance, sample(first.seed))
        self.assertEqual(first.instance, json.loads(json.dumps(first.instance)))
        generator = Generator({"preset": "basic"}, seed=31)
        generator.generate_instance()
        generator.solve(time_limit=3, num_workers=1)
        self.assertEqual(generator.to_optmath_instance()["status"], "OPTIMAL")
        sizes = set()
        for _ in range(10):
            generator.generate_instance()
            self.assertIsNone(generator.objective)
            self.assertIsNone(generator.status)
            self.assertIsNone(generator.solve_time)
            sizes.add(len(generator.instance["jobs"]))
        self.assertGreater(len(sizes), 1)

    def test_invalid_options_never_silently_ignored(self):
        cases = [
            {"preset": "extended"}, {"fixture_second_copy_probability": 0.5},
            {"force_features": {}}, {"positive_setup": True}, {"setup_probability": True},
            {"setup_probability": float("nan")}, {"downtime_probability": 1.5},
            {"time_unit": "abstract time units"}, {"num_jobs": 1.5},
            {"processing_time_range": [2, 1]}, {"break_count_range": -1},
            {"working_period_range": 0}, {"deadlines": {"J1": False}},
            {"downtime_machine_ratio_range": (0.7, 0.3)}, {"fixture_capacity_range": (0, 3)},
        ]
        for options in cases:
            with self.subTest(options=options), self.assertRaises(ValueError):
                Generator(options)

    def test_setup_is_sampled_per_alternative(self):
        def values(probability):
            x = small(num_jobs=3, num_machines=3, eligible_machines_per_operation=3,
                      setup_probability=probability, setup_time_range=2)
            return {t for job in x["jobs"] for t in job["operations"][0]["setup"].values()}
        self.assertEqual(values(0), {0})
        self.assertEqual(values(1), {2})
        self.assertEqual(values(0.5), {0, 2})
        self.assertEqual(values(1e-12), {0})

    def test_machine_and_fixture_manual_inputs(self):
        manual = {"F1": {"capacity": 3, "operations": [f"J{i}-O1" for i in range(1, 5)]},
                  "F2": {"capacity": 1, "operations": ["J1-O2"]}}
        x = small(num_jobs=4, num_machines=4, operations_per_job=2, eligible_machines_per_operation=4,
                  fixture_config=manual)
        self.assertEqual(x["fixture_capacities"], {"F1": 3, "F2": 1})
        self.assertEqual([job["operations"][1]["fixture"] for job in x["jobs"]], ["F2", None, None, None])
        self.assertEqual(len(x["jobs"][0]["operations"][0]["eligible"]), 4)
        for invalid in (dict(manual, F3={"capacity": 1, "operations": ["J1-O1"]}),
                        {"F1": {"capacity": 1, "operations": ["J8-O1"]}},
                        {"F1": {"capacity": 0, "operations": ["J1-O1"]}}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                small(num_jobs=4, operations_per_job=2, fixture_config=invalid)

    def test_random_fixture_competition_or_exclusive_allocation(self):
        p = {"num_jobs": 5, "operations_per_job": 2, "fixture_probability": 1,
             "fixture_capacity_range": 3, "num_fixture_types": 1, "fixture_assignment_probability": 0}
        x = sample(**p, dedicated_fixture_probability=0)
        self.assertEqual(sum(any(o["fixture"] for o in j["operations"]) for j in x["jobs"]), 4)
        x = sample(**(p | {"num_fixture_types": 3, "fixture_assignment_probability": 1}),
                   dedicated_fixture_probability=1)
        bound = [o["fixture"] for j in x["jobs"] for o in j["operations"] if o["fixture"]]
        self.assertCountEqual(bound, ["F1", "F2", "F3"])

    def test_outage_windows_distinct_machines_and_separate_durations(self):
        x = sample(num_machines=5, downtime_probability=1, downtime_machine_ratio_range=1,
                   downtime_windows_per_machine=3, downtime_duration_range=4, downtime_start_range=(2, 14))
        self.assertEqual(len(x["downtimes"]), 5)
        for windows in x["downtimes"].values():
            self.assertEqual(len(windows), 3)
            self.assertTrue(all(2 <= a <= 14 and b - a == 4 for a, b in windows))
            self.assertTrue(all(b < c for (_, b), (c, _) in zip(windows, windows[1:])))
        with self.assertRaisesRegex(ValueError, "downtime_start_range"):
            sample(downtime_probability=1, downtime_windows_per_machine=3, downtime_start_range=3)

    def test_break_counts_exact_and_paired_instances_independent(self):
        for count in (0, 1, 3):
            x = small(shift_calendar_probability=1, break_count_range=count, working_period_range=4,
                      break_duration_range=2, downtimes={"M1": [[0, 1]]})
            self.assertEqual(x["shift_calendar"], [[4 + 6 * i, 6 + 6 * i] for i in range(count)])
            y = without_breaks(x)
            self.assertEqual(physical_ir(y), dict(physical_ir(x), shift_calendar=[]))
            self.assertNotIn("shift_calendar", y["features"])
            self.assertEqual(y["variant"], "downtime")
            y["jobs"][0]["release"] = 8
            self.assertEqual(x["jobs"][0]["release"], 0)

    def test_auto_break_can_delay_an_active_job(self):
        x = small(shift_calendar_probability=1, break_count_range=1, break_duration_range=2)
        self.assertLess(x["shift_calendar"][0][0], 5)
        self.assertGreater(modeling.solve_cp_model(x, 2, 1)[1],
                           modeling.solve_cp_model(without_breaks(x), 2, 1)[1])


class SolverTests(unittest.TestCase):
    def test_bilingual_roundtrip_and_exact_templates(self):
        x = small(num_jobs=3, num_machines=3, operations_per_job=2,
                  fixture_config={"F1": {"capacity": 2, "operations": ["J1-O1", "J2-O1", "J3-O1"]},
                                  "F2": {"capacity": 1, "operations": ["J2-O2"]}},
                  downtimes={"M1": [(2, 5)]}, shift_calendar=[(4, 7)],
                  deadlines={"J1": 50}, tardiness_probability=1)
        en, zh = (modeling.build_python_code(x, lang) for lang in ("en", "zh"))
        self.assertIn("准备", zh)
        self.assertIn("Apache License 2.0", zh)
        self.assertNotEqual(en, zh)
        self.assertEqual(ast.dump(ast.parse(en)), ast.dump(ast.parse(zh)))
        for program in (en, zh):
            self.assertEqual(modeling.parse_instance_from_code(program), physical_ir(x))
            parsed = modeling.run_generated_program(program, "v1-fjsp-check")
            self.assertEqual(modeling.validate_schedule(x, parsed), [])
            self.assertEqual((parsed["status"], parsed["objective_value"]),
                             modeling.solve_cp_model(x, 5, 1)[:2])
        with patch.object(modeling, "_execute_verified_python") as run:
            with self.assertRaises(modeling.GeneratedProgramError):
                modeling.run_generated_program(en + "\nprint(1)", "noncanonical")
            run.assert_not_called()

    def test_hard_deadline_and_soft_due_date_are_different(self):
        x = small(release_time_range=1, deadlines={"J1": 0}, tardiness_probability=1)
        self.assertEqual(modeling.solve_cp_model(x, 2, 1)[:2], ("INFEASIBLE", None))
        result = modeling.run_generated_program(modeling.build_python_code(x, "zh"), "v1-fjsp-conflict")
        self.assertEqual(result["status"], "INFEASIBLE")
        self.assertIsNone(result["objective_value"])
        self.assertFalse(result["schedule"])
        x["jobs"][0].update(deadline=6, due=0)
        self.assertEqual(modeling.solve_cp_model(x, 2, 1)[:2], ("OPTIMAL", 6))
        x["jobs"][0]["due"] = 10
        self.assertEqual(modeling.solve_cp_model(x, 2, 1)[:2], ("OPTIMAL", 0))

    def test_validation_rejects_invalid_data_without_coercion(self):
        for field, value in (("time_unit", "hours"), ("fixtures", [[]]),
                             ("shift_calendar", [[2, 2]]), ("downtimes", {"M2": [[1, 3]]})):
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate_fjsp_instance(dict(small(), **{field: value}))
        x = small()
        for invalid in (True, -1, 0.5):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                x["jobs"][0]["deadline"] = invalid
                modeling.build_python_code(x)

    def test_independent_checker_schedule_and_deadline(self):
        result = one_row()
        self.assertEqual(modeling.validate_schedule(small(deadlines={"J1": 5}), result), [])
        self.assertTrue(modeling.validate_schedule(small(deadlines={"J1": 4}), result))
        self.assertTrue(modeling.validate_schedule(small(shift_calendar=[[4, 6]]), result))
        self.assertFalse(modeling.validate_schedule(small(shift_calendar=[[5, 6]]), result))
        for key, bad in (("time_unit", "hour"), ("status", "UNKNOWN"), ("makespan", 5.0),
                         ("objective_value", 5.0), ("schedule", [None]), ("schedule", [])):
            with self.subTest(key=key):
                self.assertTrue(modeling.validate_schedule(small(), dict(result, **{key: bad})))
        altered = copy.deepcopy(result)
        altered["schedule"][0]["start"] = False
        self.assertTrue(modeling.validate_schedule(small(), altered))

    def test_capacity_and_machine_occupancy(self):
        x = small(num_jobs=4, num_machines=4, eligible_machines_per_operation=4,
                  fixture_config={"F1": {"capacity": 3, "operations": [f"J{i}-O1" for i in range(1, 5)]}})
        result = one_row()
        result["schedule"] = [dict(result["schedule"][0], operation=f"J{i}-O1", machine=f"M{i}")
                              for i in range(1, 5)]
        self.assertIn("fixture capacity exceeded for F1", modeling.validate_schedule(x, result))
        self.assertEqual(modeling.solve_cp_model(x, 2, 1)[:2], ("OPTIMAL", 10))
        x["fixture_capacities"]["F1"] = 4
        self.assertFalse(modeling.validate_schedule(x, result))
        self.assertEqual(modeling.solve_cp_model(x, 2, 1)[:2], ("OPTIMAL", 5))
        result["schedule"][1]["machine"] = "M1"
        self.assertTrue(any("machine overlap" in e for e in modeling.validate_schedule(x, result)))

    def test_unsuccessful_status_is_not_a_schedule(self):
        for status in ("UNKNOWN", "MODEL_INVALID", "INFEASIBLE"):
            parsed = modeling.parse_program_output(f"Status: {status}\r\nTimeUnit: hour\r\nObjectiveType: makespan\r\n")
            self.assertEqual(parsed["status"], status)
            self.assertIsNone(parsed["objective_value"])
            self.assertFalse(parsed["schedule"])


if __name__ == "__main__":
    unittest.main()
