"""Physical units, tier sampling, and fine-grid timing regressions."""
import json
import unittest

from fjsp_forge.yarn_flow import modeling as flow
from fjsp_forge.yarn_flow.texts import flow_prompt
from generators.YarnFlow.Generator import default_flow_instance, CURRICULUM_TIERS
from fjsp_forge.common.training import make_turn
from fjsp_forge.common.codec import expand_solution, FORMAT
from tests.test_flow_fine_program import fine_instance


class MinuteGridTests(unittest.TestCase):
    def test_one_minute_and_one_tenth_kg_are_the_starter_defaults(self):
        x = default_flow_instance('demo', 178596106)
        self.assertEqual((x['schema_version'], x['slot_minutes'], x['mass_quantum_kg']),
                         (flow.SCHEMA_VERSION, 1, 0.1))
        self.assertEqual(flow._mass_units(20, 0.1), 200)
        self.assertEqual(flow._capacity_units_per_slot(30, 1, 0.1), 5)
        self.assertEqual(x['iti']['min_start_lag_minutes'], 10)
        self.assertEqual(x['merge']['minimum_branch_startup_kg'], {'branch_a': 1, 'branch_b': 1})
        self.assertIn('1-minute slots and 0.1 kg', flow_prompt(x, 'en'))
        self.assertIn('1 分钟的时间槽离散，质量量子为 0.1 kg', flow_prompt(x, 'zh'))
        self.assertEqual(flow.flow_completion_lower_bound(x), 55)
        self.assertGreaterEqual(x['horizon_slots'], 55)

    def test_grid_pair_must_be_supported(self):
        for dt, mass in ((1, 1), (10, 0.1), (True, 0.1), (1, True), (1, '0.1')):
            with self.subTest(dt=dt, mass=mass), self.assertRaises(ValueError):
                default_flow_instance('bad', 18, slot_minutes=dt, mass_quantum_kg=mass)

    def test_minute_starter_witness_for_every_tier_is_feasible(self):
        for index, tier in enumerate(CURRICULUM_TIERS):
            with self.subTest(tier=tier):
                x = default_flow_instance('witness', 101 + index, tier=tier, quantity_kg=40)
                result = flow.starter_feasible_schedule(x)
                self.assertEqual(result['status'], 'FEASIBLE')
                self.assertFalse(result['optimality_proven'])
                self.assertEqual(flow.validate_flow_solution(x, result), (True, []))
                self.assertLessEqual(flow.flow_completion_lower_bound(x), result['objective'])

    def test_optional_iti_and_startup_stocks_default_to_zero(self):
        x = fine_instance()
        del x['iti']['min_start_lag_minutes']
        del x['merge']['minimum_branch_startup_kg']
        del x['merge']['startup_threshold_kg']
        self.assertIn('minimum 0-minute lag', flow_prompt(x, 'en'))
        self.assertIn('支线1输入库存至少为 0 kg', flow_prompt(x, 'zh'))
        self.assertEqual(flow.flow_completion_lower_bound(x), 9)
        result = flow.solve_flow_instance(x, 10)
        self.assertEqual((result['status'], result['objective']), ('OPTIMAL', 9))
        self.assertEqual(flow.validate_flow_solution(x, result), (True, []))

    def test_compact_schedule_retains_every_minute_and_mass(self):
        x = fine_instance()
        solution = flow.solve_flow_instance(x, 10)
        self.assertEqual(solution['status'], 'OPTIMAL')
        solution.pop('solver_wall_time_seconds')
        for language in flow.LANGUAGES:
            _, completion = make_turn('YarnFlow', 'schedule', x, solution, language, flow_prompt(x, language), 0)
            self.assertNotIn('\n', completion)
            encoded = json.loads(completion)
            self.assertEqual(encoded['encoding'], FORMAT)
            self.assertEqual(expand_solution(encoded), solution)

    def test_fractional_lot_sizes_follow_the_declared_grid_and_split(self):
        for quantity, tier, seed, shares in (
            (20.2, 'basic', 18, (10.1, 10.1)),
            (20.1, 'transfer', 19, (10.1, 10.0)),
        ):
            with self.subTest(quantity=quantity, tier=tier):
                instance = default_flow_instance('fractional', seed, tier=tier, quantity_kg=quantity)
                witness = flow.starter_feasible_schedule(instance)
                self.assertEqual(instance['lot']['quantity_kg'], quantity)
                self.assertEqual((witness['branch_a_total_kg'], witness['branch_b_total_kg']), shares)
                self.assertEqual(flow.validate_flow_solution(instance, witness), (True, []))
        for quantity in (20.15, True, '20.2', float('nan'), float('inf'), 0):
            with self.subTest(quantity=quantity), self.assertRaises(ValueError):
                default_flow_instance('invalid', 18, quantity_kg=quantity)
        with self.assertRaisesRegex(ValueError, 'not exactly representable'):
            default_flow_instance('unrepresentable-half', 18, quantity_kg=20.1)


if __name__ == '__main__':
    unittest.main()
