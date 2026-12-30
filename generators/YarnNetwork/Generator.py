"""Sample variable-length production networks and individually traceable lots."""

import copy
import random
import secrets

from fjsp_forge.network.schema import SCHEMA_VERSION, integer, units, validate_instance, windows, without_breaks


TOPOLOGIES = ('serial', 'parallel', 'asymmetric', 'optional', 'cascade', 'multi_raw')
DEFAULT_PARAMETERS = {
    # Cycle through all shapes unless a shape is chosen explicitly.
    'topology': None,
    'profile': 'iid',
    'num_stages': 3,             # Machines in a serial line, including its ends.
    'num_branches': None,        # Defaults to two, or the length of branch_lengths.
    'branch_lengths': None,      # Machines inside each route, excluding split and merge.
    'second_branch_lengths': None,  # Optional second bank in a cascade.
    'num_orders': None,          # Defaults to two. Explicit orders override random draws.
    'orders': None,              # List of lots; raw_kg can specify a multi-feed recipe.
    'quantity_kg': None,         # Lot mass override. All masses use 0.1 kg quanta.
    'quantity_choices_kg': [0.6, 0.8, 1.0],
    'release_range': [0, 2],
    'due_range': [4, 12],
    'weight_range': [1, 4],
    'color_choices': ['C1', 'C2', 'C3'],  # Cyclic assignment makes changeovers observable.
    'yarn_choices': ['Y1', 'Y2'],
    'stage_rates_kg_per_hour': {},
    'rate_choices_kg_per_hour': [12, 18, 24],
    'buffer_capacity_kg': 2,    # Shared physical capacity; order stocks stay separate.
    'transfer_delay_minutes': 0,
    'transport_rate_kg_per_hour': 24,
    'transit_capacity_kg': 2,
    'edge_overrides': {},        # Per-edge overrides keyed by e.g. S1->S2.
    'shift_calendar': None,      # [] explicitly disables sampled breaks.
    'shift_calendar_probability': 0.4,
    'break_count_range': [1, 2],
    'break_duration_range': [1, 3],
    'working_period_range': [2, 5],
    'downtimes': {},             # Machine -> list of [start, end) unavailable windows.
    'initial_minutes': 0,        # Preparation before the first order on each machine.
    'yarn_minutes': 1,           # Additive effort for changing yarn and/or color.
    'color_minutes': 1,
    'objective': 'makespan',     # Also total_tardiness and weighted_tardiness.
    'horizon_slots': None,       # Optional hard business horizon, never an internal bound.
}


def _lengths(values):
    if not isinstance(values, (list, tuple)) or len(values) < 2:
        raise ValueError('a route bank requires at least two lengths')
    return [integer(v, 1) for v in values]


def _range(value, minimum=1):
    pair = [value, value] if type(value) is int else value
    if not isinstance(pair, (tuple, list)) or len(pair) != 2 or integer(pair[0], minimum) > integer(pair[1], minimum):
        raise ValueError(f'expected an integer or ordered pair >= {minimum}')
    return pair


def _graph(p, topology):
    ids, pairs, routing = [], [], {}

    def machine(*parents):
        node = f'S{len(ids) + 1}'
        ids.append(node)
        pairs.extend((parent, node) for parent in parents)
        return node

    def bank(split, lengths):
        tails = []
        for length in lengths:
            node = split
            for _ in range(length):
                node = machine(node) if node else machine()
            tails.append(node)
        if split:
            routing[split] = 'one' if topology == 'optional' else 'all'
        return machine(*tails)

    if topology == 'serial':
        node = machine()
        for _ in range(integer(p['num_stages'], 1) - 1):
            node = machine(node)
    else:
        count = p['num_branches'] if p['num_branches'] is not None else 2
        lengths = [1] * integer(count, 2)
        if topology == 'asymmetric':
            lengths[-1] = 2
        if p['branch_lengths'] is not None:
            lengths = _lengths(p['branch_lengths'])
            if p['num_branches'] is not None and len(lengths) != count:
                raise ValueError('num_branches disagrees with branch_lengths')
        last = bank(None if topology == 'multi_raw' else machine(), lengths)
        if topology == 'cascade':
            bank(last, lengths if p['second_branch_lengths'] is None else _lengths(p['second_branch_lengths']))
    return ids, pairs, routing


def _orders(p, rng, sources, minimum):
    manual = p['orders']
    if manual is not None and (not isinstance(manual, list) or not manual):
        raise ValueError('orders must be a nonempty list')
    n = integer(p['num_orders'], 1) if p['num_orders'] is not None else (len(manual) if manual else 2)
    if manual and len(manual) != n:
        raise ValueError('num_orders disagrees with orders')
    result = []
    for i in range(n):
        if manual and not isinstance(manual[i], dict):
            raise ValueError('expected an order object')
        if manual:
            lot = {'id': f'J{i+1}', 'release': 0, 'due': None, 'deadline': None, 'weight': 1,
                   'color': 'C1', 'yarn': 'Y1', **copy.deepcopy(manual[i])}
            if 'quantity_kg' not in lot:
                raise ValueError('each explicit order needs quantity_kg')
        else:
            kg = p['quantity_kg']
            if kg is None:
                q = units(rng.choice(p['quantity_choices_kg']))
                kg = max(minimum, q * (2 if p['profile'] == 'ood' else 1)) / 10
            lot = {'id': f'J{i+1}', 'quantity_kg': kg, 'release': rng.randint(*_range(p['release_range'], 0)),
                   'due': rng.randint(*_range(p['due_range'], 0)), 'deadline': None,
                   'weight': rng.randint(*_range(p['weight_range'])),
                   'color': p['color_choices'][i % len(p['color_choices'])], 'yarn': rng.choice(p['yarn_choices'])}
        if 'raw_kg' not in lot:
            q, r = divmod(units(lot['quantity_kg']), len(sources))
            lot['raw_kg'] = {s: (q + int(k < r)) / 10 for k, s in enumerate(sources)}
        result.append(lot)
    return result


class Generator:
    without_breaks = staticmethod(without_breaks)

    def __init__(self, parameters=None, seed=None):
        if parameters is not None and not isinstance(parameters, dict):
            raise ValueError('expected a network configuration object')
        if seed is not None and type(seed) is not int:
            raise ValueError('seed must be an integer or None')
        self.parameters = p = copy.deepcopy({**DEFAULT_PARAMETERS, **(parameters or {})})
        if set(p) - set(DEFAULT_PARAMETERS):
            raise ValueError(f'unsupported network parameters: {set(p) - set(DEFAULT_PARAMETERS)}')
        if p['topology'] not in (None, *TOPOLOGIES) or p['profile'] not in ('iid', 'ood'):
            raise ValueError('unsupported network topology or profile')
        if p['topology'] == 'serial' and (p['branch_lengths'] is not None or p['num_branches'] is not None):
            raise ValueError('serial networks have no branches')
        if p['topology'] not in (None, 'cascade') and p['second_branch_lengths'] is not None:
            raise ValueError('second_branch_lengths requires a cascade')
        if p['orders'] is not None and p['quantity_kg'] is not None:
            raise ValueError('set explicit order quantities or quantity_kg, not both')
        if p['quantity_kg'] is not None:
            units(p['quantity_kg'])
        for key in ('quantity_choices_kg', 'rate_choices_kg_per_hour', 'color_choices', 'yarn_choices'):
            if not isinstance(p[key], (list, tuple)) or not p[key]:
                raise ValueError(f'expected nonempty {key}')
        for value in p['quantity_choices_kg']:
            units(value)
        if any(integer(v, 1) % 6 for v in p['rate_choices_kg_per_hour']):
            raise ValueError('rates must be multiples of 6 kg/h')
        probability = p['shift_calendar_probability']
        if type(probability) not in (int, float) or not 0 <= probability <= 1:
            raise ValueError('invalid break probability')
        for key in ('break_duration_range', 'working_period_range', 'weight_range'):
            _range(p[key])
        for key in ('break_count_range', 'release_range', 'due_range'):
            _range(p[key], 0)
        self.seed = secrets.randbits(63) if seed is None else seed
        self.rng = random.Random(self.seed)
        self._index = 0
        self.instance = None

    def generate_instance(self):
        p = self.parameters
        self.instance = None
        topology = p['topology'] or TOPOLOGIES[self._index % len(TOPOLOGIES)]
        seed = self.rng.randrange(1, 2**31 - 1)
        rng = random.Random(seed)
        ids, pairs, routing = _graph(p, topology)
        sources = [s for s in ids if not any(t == s for _, t in pairs)]
        rates, overrides = p['stage_rates_kg_per_hour'], p['edge_overrides']
        if not isinstance(rates, dict) or set(rates) - set(ids):
            raise ValueError('rates require known machines')
        if not isinstance(overrides, dict) or set(overrides) - {f'{a}->{b}' for a, b in pairs}:
            raise ValueError('edge_overrides require known connections')
        stages = {}
        for s in ids:
            stages[s] = {'rate_kg_per_hour': rates.get(s, rng.choice(p['rate_choices_kg_per_hour']))}
            if s not in sources:
                stages[s]['input_buffer_capacity_kg'] = p['buffer_capacity_kg']
            if s != ids[-1]:
                stages[s]['output_buffer_capacity_kg'] = p['buffer_capacity_kg']
        edges = []
        for a, b in pairs:
            values = {k: p[k] for k in ('transfer_delay_minutes', 'transport_rate_kg_per_hour', 'transit_capacity_kg')}
            update = overrides.get(f'{a}->{b}', {})
            if not isinstance(update, dict) or update.keys() - values.keys():
                raise ValueError('invalid edge override')
            edges.append(dict(values, **update, source=a, target=b))
        minimum = max([len(sources)] + [sum(a == node for a, _ in pairs) for node, rule in routing.items() if rule == 'all'])
        orders = _orders(p, rng, sources, minimum)
        breaks = []
        if p['shift_calendar'] is not None:
            breaks = windows(p['shift_calendar'])
        elif rng.random() < p['shift_calendar_probability']:
            end = 0
            for _ in range(rng.randint(*_range(p['break_count_range'], 0))):
                start = end + rng.randint(*_range(p['working_period_range']))
                end = start + rng.randint(*_range(p['break_duration_range']))
                breaks.append([start, end])
        if not isinstance(p['downtimes'], dict):
            raise ValueError('downtimes must be a machine-to-windows mapping')
        x = {'schema_version': SCHEMA_VERSION, 'instance_id': f'network_{self._index + 1:04d}',
             'seed': seed, 'tier': topology, 'time_unit': 'minute', 'slot_minutes': 1, 'mass_quantum_kg': 0.1,
             'stages': stages, 'edges': edges, 'routing': routing, 'orders': orders,
             'changeover': {k: p[k] for k in ('initial_minutes', 'yarn_minutes', 'color_minutes')},
             'shift_calendar': breaks, 'downtimes': {s: windows(v) for s, v in p['downtimes'].items()},
             'objective': p['objective'], 'horizon_slots': p['horizon_slots']}
        validate_instance(x)
        self.instance = x
        self._index += 1
        return x
