"""Acyclic, lossless order streams on a one-minute, 0.1 kg grid."""

import copy
from fractions import Fraction
import math
import re


SCHEMA_VERSION = 'yarn-network'
OBJECTIVES = ('makespan', 'total_tardiness', 'weighted_tardiness')
FIELDS = ('schema_version', 'time_unit', 'slot_minutes', 'mass_quantum_kg', 'stages', 'edges',
          'routing', 'orders', 'changeover', 'shift_calendar', 'downtimes', 'objective', 'horizon_slots')


def units(value):
    if type(value) not in (int, float) or not 0 < value <= 10**12 or not math.isfinite(value):
        raise ValueError('expected a positive mass in kg')
    n = Fraction(str(value)) * 10
    if n.denominator != 1:
        raise ValueError('mass must fit the 0.1 kg grid')
    return n.numerator


def integer(value, minimum=0):
    if type(value) is not int or value < minimum:
        raise ValueError(f'expected an integer >= {minimum}, got {value!r}')
    return value


def windows(values):
    if not isinstance(values, (tuple, list)):
        raise ValueError('expected a list of [start,end) windows')
    out = []
    for pair in values:
        if not isinstance(pair, (list, tuple)) or len(pair) != 2 or integer(pair[0]) >= integer(pair[1]):
            raise ValueError('invalid calendar window')
        out.append(list(pair))
    return out


def _keys(data, keys):
    if not isinstance(data, dict) or set(data) != set(keys):
        raise ValueError(f'expected fields {sorted(keys)}')


def _id(key):
    if not isinstance(key, str) or not re.fullmatch(r'[\w.-]+', key):
        raise ValueError('use nonempty letters, digits, dots, hyphens or underscores for identifiers')


def _rate(value):
    if integer(value, 1) % 6:
        raise ValueError('rate must be an integer multiple of 6 kg/h')


def validate_instance(x):
    if not isinstance(x, dict) or set(FIELDS) - x.keys() or x.keys() - set(FIELDS) - {'tier', 'seed', 'instance_id'}:
        raise ValueError('missing or unsupported network parameters')
    if (x['schema_version'] != SCHEMA_VERSION or x['time_unit'] != 'minute' or
            integer(x['slot_minutes']) != 1 or x['mass_quantum_kg'] != 0.1):
        raise ValueError('expected yarn-network grid: 1 minute and 0.1 kg')
    if x['objective'] not in OBJECTIVES:
        raise ValueError(f'expected one of {OBJECTIVES}')
    if x['horizon_slots'] is not None:
        integer(x['horizon_slots'], 1)
    _keys(x['changeover'], ('initial_minutes', 'yarn_minutes', 'color_minutes'))
    for v in x['changeover'].values():
        integer(v)
    stages = x['stages']
    if not isinstance(stages, dict) or not stages or not isinstance(x['edges'], list):
        raise ValueError('expected nonempty stages and a list of edges')
    for s in stages:
        _id(s)
    incoming, outgoing = ({s: set() for s in stages} for _ in range(2))
    for e in x['edges']:
        _keys(e, ('source', 'target', 'transfer_delay_minutes', 'transport_rate_kg_per_hour', 'transit_capacity_kg'))
        a, b = e['source'], e['target']
        _id(a)
        _id(b)
        if a not in stages or b not in stages or b in outgoing[a]:
            raise ValueError('unknown or duplicate connection')
        outgoing[a].add(b)
        incoming[b].add(a)
        integer(e['transfer_delay_minutes'])
        _rate(e['transport_rate_kg_per_hour'])
        units(e['transit_capacity_kg'])
    sources = {s for s in stages if not incoming[s]}
    if sum(not outgoing[s] for s in stages) != 1:
        raise ValueError('the network requires one finished-product sink')
    visited = set()
    while len(visited) < len(stages):
        ready = {s for s in stages if incoming[s] <= visited} - visited
        if not ready:
            raise ValueError('the network cannot contain a cycle')
        visited.update(ready)
    _keys(x['routing'], [s for s in stages if len(outgoing[s]) > 1])
    if any(rule not in ('one', 'all') for rule in x['routing'].values()):
        raise ValueError('a split must use one or all routes')
    for s, stage in stages.items():
        keys = {'rate_kg_per_hour'}
        if incoming[s]:
            keys.add('input_buffer_capacity_kg')
        if outgoing[s]:
            keys.add('output_buffer_capacity_kg')
        _keys(stage, keys)
        _rate(stage['rate_kg_per_hour'])
        for key in keys - {'rate_kg_per_hour'}:
            units(stage[key])
    windows(x['shift_calendar'])
    if not isinstance(x['downtimes'], dict) or x['downtimes'].keys() - stages.keys():
        raise ValueError('downtimes require known machine names')
    for values in x['downtimes'].values():
        windows(values)
    if not isinstance(x['orders'], list) or not x['orders']:
        raise ValueError('expected at least one order')
    ids = set()
    for o in x['orders']:
        _keys(o, ('id', 'quantity_kg', 'raw_kg', 'yarn', 'color', 'release', 'due', 'deadline', 'weight'))
        for field in ('id', 'yarn', 'color'):
            _id(o[field])
        if o['id'] in ids:
            raise ValueError('duplicate order ID')
        ids.add(o['id'])
        integer(o['release'])
        integer(o['weight'], 1)
        if o['due'] is not None or x['objective'] != 'makespan':
            integer(o['due'])
        if o['deadline'] is not None:
            integer(o['deadline'])
        _keys(o['raw_kg'], sources)
        if sum(units(v) for v in o['raw_kg'].values()) != units(o['quantity_kg']):
            raise ValueError('raw quantities must sum to the order quantity')


def physical_ir(x):
    validate_instance(x)
    ir = {key: copy.deepcopy(x[key]) for key in FIELDS}
    ir['shift_calendar'] = windows(ir['shift_calendar'])
    ir['downtimes'] = {name: windows(values) for name, values in ir['downtimes'].items()}
    return ir


def without_breaks(x):
    validate_instance(x)
    return dict(copy.deepcopy(x), shift_calendar=[])
