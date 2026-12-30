from pathlib import Path
import unittest
from unittest.mock import patch

from fjsp_forge.common.config import ROOT
from fjsp_forge.fjsp import modeling
from fjsp_forge.fjsp.modeling import (
    merge_intervals, solve_cp_model, run_generated_program, build_python_code, validate_schedule,
)


def instance(objective="makespan"):
    return {
        "context_en": "A flexible job shop",
        "context_zh": "某柔性作业车间",
        "question_style": {"en": 0, "zh": 0},
        "variant": "basic",
        "features": [],
        "time_unit": "minute",
        "machines": ["M1"],
        "jobs": [{
            "name": "J1", "release": 0,
            "due": 10 if objective == "total_tardiness" else None,
            "operations": [{
                "name": "J1-O1", "eligible": {"M1": 2},
                "setup": {"M1": 0}, "fixture": None,
            }],
        }],
        "fixtures": [], "fixture_capacities": {},
        "downtimes": {}, "shift_calendar": [], "objective": objective,
    }


class ParserQualityTests(unittest.TestCase):
    def output(self, newline="\n", objective="makespan", value=2):
        return newline.join([
            "Status: OPTIMAL", "TimeUnit: minute", f"ObjectiveType: {objective}",
            f"ObjectiveValue: {value}", "Makespan: 2",
            "Schedule: J1-O1: machine=M1, start=0, end=2", "",
        ])

    def test_windows_and_classic_mac_newlines_are_normalized(self):
        expected = modeling.parse_program_output(self.output())
        self.assertEqual(modeling.parse_program_output(self.output("\r\n")), expected)
        self.assertEqual(modeling.parse_program_output(self.output("\r")), expected)
        self.assertEqual(expected["status"], "OPTIMAL")
        self.assertEqual(len(expected["schedule"]), 1)

    def test_zero_objective_is_not_missing(self):
        parsed = modeling.parse_program_output(self.output("\r\n", "total_tardiness", 0))
        self.assertEqual(parsed["objective_value"], 0)

    def test_duplicate_fields_fail_closed(self):
        text = self.output() + "ObjectiveValue: 2\n"
        with patch.object(modeling, "execute_python_code", return_value=text):
            with self.assertRaisesRegex(modeling.GeneratedProgramError, "ambiguous"):
                modeling.run_generated_program("unused", "duplicate")

    def test_missing_schedule_is_rejected(self):
        text = self.output().split("Schedule:")[0]
        with patch.object(modeling, "execute_python_code", return_value=text):
            with self.assertRaises(modeling.GeneratedProgramError):
                modeling.run_generated_program("unused", "missing-schedule")

    def test_public_gate_rejects_forged_solver_output(self):
        with self.assertRaises(modeling.GeneratedProgramError):
            modeling.execute_python_code("print('Status: OPTIMAL')", "forged")

    def test_canonical_source_passes_integrity_gate(self):
        modeling._validate_generated_program_source(
            modeling.build_python_code(instance()), "canonical"
        )


class RunnerQualityTests(unittest.TestCase):
    """Actual subprocess smoke tests. They require writable project .tmp."""

    def test_canonical_build_run_and_independent_schedule_check(self):
        current = instance()
        parsed = modeling.run_generated_program(modeling.build_python_code(current), "pipeline-unit")
        self.assertEqual(parsed["objective_value"], 2)
        self.assertEqual(modeling.validate_schedule(current, parsed), [])

    def test_verified_runner_timeout(self):
        with self.assertRaisesRegex(TimeoutError, "wall-clock"):
            modeling._execute_verified_python(
                "import time\ntime.sleep(2)\n", "timeout-unit", timeout_seconds=0.15
            )

    def test_verified_runner_output_limit(self):
        with self.assertRaisesRegex(modeling.GeneratedProgramError, "output size"):
            modeling._execute_verified_python(
                "print('x' * 10000)\n", "output-limit-unit", max_output_bytes=64
            )

    def test_verified_runner_nonzero_exit(self):
        with self.assertRaisesRegex(modeling.GeneratedProgramError, "exited 7"):
            modeling._execute_verified_python("raise SystemExit(7)\n", "exit-unit")

    def test_runner_uses_inherited_uuid_directory_and_removes_it(self):
        created = []
        original_mkdir = Path.mkdir

        def track_mkdir(path, *args, **kwargs):
            if path.name.startswith("fjsp-generated-"):
                created.append(path)
                self.assertNotIn("mode", kwargs)
                self.assertEqual(args, ())
            return original_mkdir(path, *args, **kwargs)

        with patch.object(Path, "mkdir", track_mkdir):
            self.assertEqual(modeling._execute_verified_python("print('ok')\n", "uuid-unit").strip(), "ok")
        self.assertEqual(len(created), 1)
        self.assertEqual(created[0].parent, ROOT / ".tmp" / "generated-execution")
        self.assertFalse(created[0].exists())


class CalendarRegressionTests(unittest.TestCase):
    def test_merge_overlapping_and_adjacent_windows(self):
        self.assertEqual(merge_intervals([(5, 8), (6, 9), (9, 10), (2, 3)]), [(2, 3), (5, 10)])

    def test_reject_invalid_windows(self):
        for windows in [[(2, 2)], [(-1, 2)], [(5, 4)]]:
            with self.subTest(windows=windows), self.assertRaises(ValueError):
                merge_intervals(windows)

    def test_overlapping_global_and_machine_breaks_remain_feasible(self):
        instance = {
            'time_unit': 'minute',
            "machines": ["M1"],
            "jobs": [{"name": "J1", "release": 0, "due": None, "operations": [
                {"name": "J1-O1", "eligible": {"M1": 1}, "setup": {"M1": 0}, "fixture": None}
            ]}],
            "fixtures": [], "fixture_capacities": {},
            "downtimes": {"M1": [(6, 9)]}, "shift_calendar": [(5, 8)],
            "objective": "makespan",
        }
        self.assertEqual(solve_cp_model(instance, time_limit=3, num_workers=1)[0:2], ("OPTIMAL", 1))
        self.assertEqual(run_generated_program(build_python_code(instance), "overlap") ["objective_value"], 1)

    def test_horizon_extends_past_multiple_late_windows(self):
        instance = {
            'time_unit': 'minute',
            "machines": ["M1"],
            "jobs": [{"name": "J1", "release": 0, "due": None, "operations": [
                {"name": "J1-O1", "eligible": {"M1": 10}, "setup": {"M1": 0}, "fixture": None}
            ]}],
            "fixtures": [], "fixture_capacities": {}, "downtimes": {},
            "shift_calendar": [(5, 6), (15, 16)], "objective": "makespan",
        }
        status, value, _ = solve_cp_model(instance, time_limit=3, num_workers=1)
        self.assertEqual((status, value), ("OPTIMAL", 26))
        parsed = run_generated_program(build_python_code(instance), "late-window")
        self.assertEqual(parsed["schedule"][0]["start"], 16)
        self.assertEqual(validate_schedule(instance, parsed), [])
