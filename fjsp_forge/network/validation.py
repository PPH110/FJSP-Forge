"""Replay each order, its dispatches and machine calendars without OR-Tools."""

from collections import Counter

from .schema import integer, units, validate_instance


def _require(ok, why):
    if not ok:
        raise ValueError(why)


def _unpack(pair, h):
    _require(isinstance(pair, list) and len(pair) == 2, 'expected [start, quanta]')
    start, doses = pair
    integer(start)
    _require(isinstance(doses, list) and start + len(doses) <= h, 'dose outside the schedule')
    _require((doses and doses[0] and doses[-1]) or (not doses and not start), 'noncanonical dose range')
    return {start + i: v for i, v in enumerate(doses) if integer(v)}


def _check(x, plan):
    validate_instance(x)
    fields = {'status', 'objective', 'completion_time_minutes', 'completion_by_order',
              'processing', 'departures', 'setups'}
    _require(isinstance(plan, dict) and set(plan) == fields, 'unexpected or missing schedule fields')
    _require(plan['status'] in ('FEASIBLE', 'OPTIMAL'), 'not a feasible schedule')
    h = integer(plan['completion_time_minutes'], 1)
    _require(x['horizon_slots'] is None or h <= x['horizon_slots'], 'hard horizon exceeded')
    lots = {o['id']: o for o in x['orders']}
    stages = x['stages']
    edges = {e['source'] + '->' + e['target']: e for e in x['edges']}
    _require(h * len(lots) * (len(stages) + len(edges)) <= 150000, 'replay budget exceeded')
    q, d = {}, {}
    for field in ('processing', 'departures', 'completion_by_order'):
        _require(isinstance(plan[field], dict) and plan[field].keys() == lots.keys(), 'order keys differ')
    for field, keys, store in (('processing', stages.keys(), q), ('departures', edges.keys(), d)):
        for j, values in plan[field].items():
            _require(isinstance(values, dict) and values.keys() == keys, f'incorrect {field} keys')
            for name, pair in values.items():
                store[j, name] = _unpack(pair, h)

    # Reconstruct sequence-dependent setup directly from observed runs.
    setups = []
    config = x['changeover']
    for s, device in stages.items():
        closed = x['shift_calendar'] + x['downtimes'].get(s, [])
        active = [t for t in range(h) if not any(a <= t < b for a, b in closed)]
        index = {t: i for i, t in enumerate(active)}
        runs = []
        for j in lots:
            seq = q[j, s]
            if not seq:
                continue
            _require(seq.keys() <= index.keys(), f'{s} processed during a closure')
            _require(6 * max(seq.values()) <= device['rate_kg_per_hour'], f'{s} rate exceeded')
            first, last = index[min(seq)], index[max(seq)]
            _require(last - first + 1 == len(seq), f'{j} interrupted at {s} outside a closure')
            runs.append((first, last, j))
        busy_until, previous = 0, None
        for first, last, j in sorted(runs):
            lot = lots[j]
            length = config['initial_minutes']
            if previous is not None:
                length = (config['color_minutes'] * (previous['color'] != lot['color']) +
                          config['yarn_minutes'] * (previous['yarn'] != lot['yarn']))
            _require(first - length >= busy_until, f'overlapping orders or setups on {s}')
            start = active[first-length]
            _require(start >= lot['release'], f'{j} starts before release')
            if length:
                setups.append((s, j, start, active[first]))
            previous, busy_until = lot, last+1
    _require(isinstance(plan['setups'], list), 'expected a list of setups')
    given = []
    for item in plan['setups']:
        _require(isinstance(item, dict) and set(item) == {'order', 'stage', 'start', 'end'}, 'bad setup')
        given.append((item['stage'], item['order'], integer(item['start']), integer(item['end'])))
    _require(sorted(given) == sorted(setups), 'incorrect changeover schedule')

    # Per-order balances prohibit borrowing from a different lot. Shared
    # capacity checks include all lots and precede each input consumption.
    incoming, outgoing, on_way = Counter(), Counter(), Counter()
    sources = {s for s in stages if 'input_buffer_capacity_kg' not in stages[s]}
    sink = next(s for s in stages if 'output_buffer_capacity_kg' not in stages[s])
    for t in range(h):
        for k, e in edges.items():
            total = 0
            for j in lots:
                sent = d[j, k].get(t, 0)
                received = d[j, k].get(t-e['transfer_delay_minutes'], 0)
                total += sent
                outgoing[j, e['source']] -= sent
                _require(outgoing[j, e['source']] >= 0, f'{j} sent unprocessed material on {k}')
                incoming[j, e['target']] += received
                on_way[j, k] += sent - received
            _require(6 * total <= e['transport_rate_kg_per_hour'], f'transport rate exceeded on {k}')
            _require(sum(on_way[j, k] for j in lots) <= units(e['transit_capacity_kg']), f'transit overflow on {k}')
        for s, device in stages.items():
            if s not in sources:
                _require(sum(incoming[j, s] for j in lots) <= units(device['input_buffer_capacity_kg']),
                         f'input overflow at {s}')
            for j in lots:
                amount = q[j, s].get(t, 0)
                if s not in sources:
                    incoming[j, s] -= amount
                    _require(incoming[j, s] >= 0, f'{j} consumes unavailable stock at {s}')
                if s != sink:
                    outgoing[j, s] += amount
            if s != sink:
                _require(sum(outgoing[j, s] for j in lots) <= units(device['output_buffer_capacity_kg']),
                         f'output overflow at {s}')
    _require(not any(incoming.values()) and not any(outgoing.values()) and not any(on_way.values()),
             'residual material at completion')

    finishes = {}
    for j, o in lots.items():
        for s, qty in o['raw_kg'].items():
            _require(sum(q[j, s].values()) == units(qty), f'{j} raw mass mismatch at {s}')
        for s, rule in x['routing'].items():
            if q[j, s]:
                routed = [bool(d[j, key]) for key, e in edges.items() if e['source'] == s]
                _require(all(routed) if rule == 'all' else sum(routed) == 1, f'{j} routing error at {s}')
        _require(sum(q[j, sink].values()) == units(o['quantity_kg']), f'{j} incorrect final mass')
        finish = finishes[j] = max(q[j, sink]) + 1
        _require(integer(plan['completion_by_order'][j]) == finish, f'{j} completion time differs')
        _require(o['deadline'] is None or finish <= o['deadline'], f'{j} missed hard deadline')
    _require(max(finishes.values()) == h, 'incorrect makespan')
    value = h
    if x['objective'] != 'makespan':
        value = sum(max(0, finishes[j]-o['due']) * (o['weight'] if x['objective'] == 'weighted_tardiness' else 1)
                    for j, o in lots.items())
    _require(integer(plan['objective']) == value, 'incorrect objective value')


def validate_solution(x, r):
    """Check feasibility and objective arithmetic, not proof of optimality."""
    try:
        _check(x, r)
    except (ValueError, KeyError, TypeError, IndexError, AttributeError, OverflowError) as exc:
        return False, [str(exc)]
    return True, []
