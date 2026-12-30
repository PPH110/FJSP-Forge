"""Restart points must be bound to inputs and reject corrupted local results."""
import copy
import json
from tests.support import scratch
import unittest
from pathlib import Path
from unittest.mock import patch

from fjsp_forge.yarn_flow import modeling as flow
from fjsp_forge.yarn_flow.checkpoints import solve_checked
from tests.test_flow_mass_grid import grid_witness


class FlowCheckpointTests(unittest.TestCase):
    def setUp(self):
        self.instance, self.result = grid_witness()
        self.instance['instance_id'] = 'checkpoint-unit'
        self.result['status'] = 'OPTIMAL'

    def test_reference_resume_skips_solver_but_rechecks_schedule(self):
        with scratch() as tmp, patch.object(
            flow, 'solve_flow_instance', return_value=self.result
        ) as solve:
            cache = Path(tmp)
            first = solve_checked(self.instance, 10, cache, target=False)
            self.assertEqual(solve_checked(self.instance, 120, cache, target=False), first)
            solve.assert_called_once()
            file = next(cache.glob('reference-*.json'))
            saved = json.loads(file.read_text(encoding='utf-8'))
            saved['result']['objective'] += 1
            file.write_text(json.dumps(saved), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'Invalid local'):
                solve_checked(self.instance, 120, cache, target=False)

    def test_target_cache_is_separate_and_input_change_requires_execution(self):
        with scratch() as tmp, patch.object(
            flow, 'solve_flow_instance', return_value=self.result
        ) as reference, patch.object(flow, 'execute_flow_target', return_value=self.result) as target:
            cache = Path(tmp)
            solve_checked(self.instance, 10, cache, target=False)
            solve_checked(self.instance, 10, cache, target=True)
            solve_checked(self.instance, 10, cache, target=True)
            self.assertEqual((reference.call_count, target.call_count), (1, 1))
            changed = copy.deepcopy(self.instance)
            changed['horizon_slots'] += 1
            solve_checked(changed, 10, cache, target=True)
            self.assertEqual(target.call_count, 2)
            self.assertEqual(len(list(cache.glob('*.json'))), 3)

    def test_unproven_or_invalid_result_is_never_cached(self):
        with scratch() as tmp:
            cache = Path(tmp)
            for change in ({'status': 'FEASIBLE'}, {'objective': self.result['objective'] + 1}):
                result = dict(self.result, **change)
                with patch.object(flow, 'solve_flow_instance', return_value=result):
                    with self.assertRaises((ValueError, RuntimeError)):
                        solve_checked(self.instance, 10, cache, target=False)
                self.assertEqual(list(cache.iterdir()), [])


if __name__ == '__main__':
    unittest.main()
