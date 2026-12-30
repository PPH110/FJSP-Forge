"""Oracle, mutation and round-trip tests for the variable-topology backend."""

import ast
import copy
import unittest
from unittest.mock import patch

from fjsp_forge.network import (explanation, math_model, parse_instance_from_code, physical_ir,
                                program, prompt, solve_checked, validate_solution, without_breaks)
from fjsp_forge.network.reference import inventory_model
from fjsp_forge.network.solver import _search, _cumulative
from generators.YarnNetwork.Generator import Generator, TOPOLOGIES


def sample(**params):
    return Generator({'topology': 'serial', 'rate_choices_kg_per_hour': [12], 'shift_calendar': [],
                      'orders': [{'quantity_kg': 0.4}], **params}, seed=42).generate_instance()


class Inputs(unittest.TestCase):
    def test_bilingual_roundtrip_without_search_bound(self):
        x = sample(topology='asymmetric', branch_lengths=[1, 3, 2], shift_calendar=[[2, 4]])
        ir = physical_ir(x)
        self.assertEqual(len(ir['stages']), 8)
        self.assertIsNone(ir['horizon_slots'])
        self.assertFalse({'seed', 'tier', 'instance_id', 'objective_value'} & ir.keys())
        self.assertEqual(without_breaks(x)['shift_calendar'], [])
        self.assertEqual(x['shift_calendar'], [[2, 4]])
        trees = []
        for language in ('zh', 'en'):
            code = program(x, language)
            self.assertNotIn('fjsp_forge', code)
            self.assertEqual(parse_instance_from_code(code), ir)
            self.assertEqual(prompt(x, language), prompt(ir, language))
            self.assertIn('[2,4)', prompt(x, language))
            self.assertIn('$$', math_model(x, language))
            trees.append(ast.dump(ast.parse(code)))
            with self.assertRaises(ValueError):
                parse_instance_from_code(code.replace('m.minimize(total)', 'm.maximize(total)'))
        self.assertEqual(*trees)

    def test_complete_sampler_and_independent_physical_copy(self):
        a = Generator(seed=12)
        b = Generator(seed=12)
        for name in TOPOLOGIES:
            x = a.generate_instance()
            self.assertEqual(x, b.generate_instance())
            self.assertEqual(x['tier'], name)
            ir = physical_ir(x)
            ir['orders'][0]['id'] = 'other'
            self.assertNotEqual(ir['orders'], x['orders'])

    def test_overrides_preserve_zero_and_labels(self):
        p = {'topology': 'parallel', 'num_branches': 4, 'release_range': 0, 'due_range': 0,
             'weight_range': 7, 'color_choices': ['A'], 'yarn_choices': ['B'],
             'break_count_range': 0, 'shift_calendar_probability': 1}
        x = Generator(p, 23).generate_instance()
        self.assertEqual(len(x['stages']), 6)
        self.assertEqual(x['shift_calendar'], [])
        for o in x['orders']:
            self.assertEqual((o['release'], o['due'], o['weight'], o['color'], o['yarn']), (0, 0, 7, 'A', 'B'))

    def test_invalid_shapes_quantities_and_parameters(self):
        invalid = ({'topology': 'typo'}, {'topology': 'optional', 'branch_lengths': [1]},
                   {'shift_calendar': [[2, 2]]}, {'downtimes': {'not_real': [[0, 10]]}},
                   {'stage_rates_kg_per_hour': {'S1': 13}}, {'horizon_slots': False},
                   {'orders': [{'quantity_kg': 0.15}]}, {'transport_rate_kg_per_hour': 0},
                   {'orders': [{'quantity_kg': 0.2, 'raw_kg': {'S1': 0.1}}]},
                   {'objective': 'total_tardiness'}, {'orders': [{'id': 'A', 'quantity_kg': 1}] * 2})
        for params in invalid:
            with self.subTest(params=params), self.assertRaises(ValueError):
                sample(**params)
        x = sample()
        x['edges'].append(dict(x['edges'][0], source='S2', target='S1'))
        with self.assertRaisesRegex(ValueError, 'cycle'):
            physical_ir(x)


class NetworkChecks(unittest.TestCase):
    def check(self, x, expected):
        for build in (inventory_model, _cumulative):
            plan = _search(x, 10, build)
            self.assertEqual(plan['status'], 'OPTIMAL')
            self.assertEqual(plan['objective'], expected)
            self.assertEqual(validate_solution(x, plan), (True, []))
        return plan

    def test_setup_and_processing_resume_on_next_open_slot(self):
        x = sample(num_stages=1, initial_minutes=2, shift_calendar=[[1, 3], [5, 7]],
                   downtimes={'S1': [[2, 3], [6, 8]]})
        plan = solve_checked(x, time_limit=10)
        self.assertEqual(plan['objective'], 9)
        self.assertEqual(plan['processing']['J1']['S1'], [4, [2, 0, 0, 0, 2]])
        self.assertEqual(plan['setups'], [{'order': 'J1', 'stage': 'S1', 'start': 0, 'end': 4}])
        self.assertFalse(validate_solution(without_breaks(x), plan)[0])
        self.assertIn('9', explanation(x, plan, 'zh'))
        self.assertIn('9', explanation(x, plan, 'en'))

    def test_order_weights_and_yarn_plus_color_changeovers(self):
        x = sample(num_stages=1, objective='weighted_tardiness', shift_calendar=[[1, 3]],
                   orders=[{'id': 'A', 'quantity_kg': 0.2, 'color': 'B', 'yarn': 'F', 'due': 1, 'weight': 5},
                           {'id': 'B', 'quantity_kg': 0.2, 'color': 'G', 'yarn': 'G', 'due': 1, 'weight': 2}])
        r = self.check(x, 10)
        self.assertEqual(r['completion_by_order'], {'A': 1, 'B': 6})
        self.assertEqual(r['setups'], [{'order': 'B', 'stage': 'S1', 'start': 3, 'end': 5}])
        self.check(dict(x, objective='total_tardiness'), 5)
        self.check(dict(x, objective='makespan'), 6)
        for field, bad in [('setups', []), ('completion_by_order', {'A': 1, 'B': 4}), ('objective', 6)]:
            self.assertFalse(validate_solution(x, dict(r, **{field: bad}))[0])

    def test_delayed_shipments_during_breaks_and_capacity_before_use(self):
        x = sample(num_stages=2, transfer_delay_minutes=2, shift_calendar=[[2, 4]],
                   transport_rate_kg_per_hour=12, transit_capacity_kg=0.4)
        plan = self.check(x, 6)
        self.assertFalse(validate_solution(dict(x, horizon_slots=5), plan)[0])
        delayed = copy.deepcopy(x)
        delayed['edges'][0]['transfer_delay_minutes'] = 4
        self.assertFalse(validate_solution(delayed, plan)[0])
        smaller = copy.deepcopy(x)
        smaller['stages']['S2']['input_buffer_capacity_kg'] = 0.1
        self.assertFalse(validate_solution(smaller, plan)[0])

    def test_serial_release_and_tight_deadline(self):
        x = sample(orders=[{'quantity_kg': 0.4, 'release': 2, 'deadline': 6}])
        self.check(x, 6)
        x['orders'][0]['deadline'] = 5
        self.assertEqual(solve_checked(x, 10), {'status': 'INFEASIBLE', 'objective': None})
        x = sample(num_stages=1, orders=[{'quantity_kg': 0.1, 'deadline': 0}])
        for build in (_cumulative, inventory_model):
            self.assertEqual(_search(x, 5, build)['status'], 'INFEASIBLE')

    def test_tardiness_may_improve_past_the_first_feasible_horizon(self):
        x = sample(num_stages=1, rate_choices_kg_per_hour=[6], yarn_minutes=0, color_minutes=0,
                   orders=[{'quantity_kg': 0.2, 'due': 9}, {'quantity_kg': 0.1, 'release': 1, 'due': 2}],
                   objective='total_tardiness', shift_calendar=[[3, 8]])
        self.check(dict(x, horizon_slots=8), 1)
        plan = self.check(x, 0)
        self.assertEqual(plan['completion_by_order'], {'J1': 9, 'J2': 2})

    def test_multiple_splits_optional_and_multi_feed(self):
        single = [{'quantity_kg': 0.2}]
        parallel = sample(topology='parallel', orders=single)
        self.check(parallel, 3)
        self.check(sample(topology='cascade', orders=single, second_branch_lengths=[1, 2]), 6)
        different = sample(topology='asymmetric', branch_lengths=[1, 2, 1], orders=[{'quantity_kg': 0.3}],
                           rate_choices_kg_per_hour=[18])
        self.check(different, 4)
        optional = sample(topology='optional', branch_lengths=[1, 3], orders=single)
        plan = self.check(optional, 3)
        self.assertEqual(plan['processing']['J1']['S3'], [0, []])
        optional['routing']['S1'] = 'all'
        self.assertFalse(validate_solution(optional, plan)[0])
        raw = sample(topology='multi_raw', orders=[{'quantity_kg': 0.4, 'raw_kg': {'S1': 0.3, 'S2': 0.1}}])
        self.check(raw, 3)

    def test_orders_cannot_share_stock_or_overlap(self):
        x = sample(num_stages=2, orders=[{'quantity_kg': 0.2}, {'quantity_kg': 0.2}])
        good = self.check(x, 3)
        for field in ('departures', 'processing'):
            bad = copy.deepcopy(good)
            by_order = bad[field]
            if field == 'departures':
                by_order['J1'], by_order['J2'] = by_order['J2'], by_order['J1']
            else:
                by_order['J1']['S1'] = by_order['J2']['S1']
            self.assertFalse(validate_solution(x, bad)[0])

    def test_never_publish_unknown_or_unconfirmed_optimum(self):
        x = sample()
        with patch('fjsp_forge.network.execution._search', return_value={'status': 'UNKNOWN'}):
            with self.assertRaisesRegex(RuntimeError, 'UNKNOWN'):
                solve_checked(x)
        with patch('fjsp_forge.network.execution._execute_verified_python',
                   return_value='{"status":"OPTIMAL","objective":12345}'):
            with self.assertRaisesRegex(ValueError, 'disagree'):
                solve_checked(x)
