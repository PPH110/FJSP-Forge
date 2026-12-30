"""A separate inventory recurrence with a per-machine sequence state."""

from bisect import bisect_left

from ortools.sat.python import cp_model

from .schema import units
from .solver import _result


def inventory_model(x, h):
    m = cp_model.CpModel()
    lots = {o['id']: o for o in x['orders']}
    stages = x['stages']
    edges = {(e['source'], e['target']): e for e in x['edges']}
    q, d, ends = {}, {}, {}
    inbound, outbound, transit = {}, {}, {}
    times = range(h)

    def vector(n, upper):
        return [m.new_int_var(0, upper, '') for _ in range(n)]

    def stocks(limit):
        return [0, *vector(h-1, units(limit)), 0]

    for j, order in lots.items():
        for s, device in stages.items():
            q[j, s] = vector(h, device['rate_kg_per_hour'] // 6)
            if 'input_buffer_capacity_kg' in device:
                inbound[j, s] = stocks(device['input_buffer_capacity_kg'])
            if 'output_buffer_capacity_kg' in device:
                outbound[j, s] = stocks(device['output_buffer_capacity_kg'])
        for key, e in edges.items():
            d[j, key] = vector(h, e['transport_rate_kg_per_hour'] // 6)
            transit[j, key] = stocks(e['transit_capacity_kg'])

    def arrival(j, key, t):
        t -= edges[key]['transfer_delay_minutes']
        return d[j, key][t] if t >= 0 else 0

    for key, e in edges.items():
        for t in times:
            sent = []
            for j in lots:
                sent.append(d[j, key][t])
                line = transit[j, key]
                m.add(line[t + 1] == line[t] + sent[-1] - arrival(j, key, t))
            m.add(sum(sent) <= e['transport_rate_kg_per_hour'] // 6)
            m.add(sum(transit[j, key][t+1] for j in lots) <= units(e['transit_capacity_kg']))

    for s, device in stages.items():
        targets = [e for e in edges if e[0] == s]
        sources = [e for e in edges if e[1] == s]
        for t in times:
            received = []
            for j in lots:
                if sources:
                    buf = inbound[j, s]
                    received.append(buf[t] + sum(arrival(j, e, t) for e in sources))
                    m.add(buf[t+1] == received[-1] - q[j, s][t])
                if targets:
                    inventory = outbound[j, s]
                    sent = sum(d[j, e][t] for e in targets)
                    m.add(inventory[t] >= sent)
                    m.add(inventory[t+1] == inventory[t] - sent + q[j, s][t])
            if received:
                m.add(sum(received) <= units(device['input_buffer_capacity_kg']))
            if targets:
                m.add(sum(outbound[j, s][t+1] for j in lots) <= units(device['output_buffer_capacity_kg']))

        # No other order may enter a run, even after a closure. Keep the last
        # processed order across open idle slots to determine changeover work.
        closed = x['shift_calendar'] + x['downtimes'].get(s, [])
        open_times = [t for t in times if not any(a <= t < b for a, b in closed)]
        busy = {j: vector(len(open_times), 1) for j in lots}
        starts = {j: vector(len(open_times), 1) for j in lots}
        for j, lot in lots.items():
            if not sources:
                m.add(sum(q[j, s]) == units(lot['raw_kg'][s]))
            for t in set(times) - set(open_times):
                m.add(q[j, s][t] == 0)
            m.add(sum(starts[j]) <= 1)
            for i, t in enumerate(open_times):
                work, begin = busy[j][i], starts[j][i]
                m.add(q[j, s][t] > 0).only_enforce_if(work)
                m.add(q[j, s][t] == 0).only_enforce_if(work.Not())
                previous = busy[j][i-1] if i else 0
                m.add(begin >= work - previous)
                m.add(begin <= work)
                m.add(begin <= 1 - previous)
            if not targets:
                m.add(sum(q[j, s]) == units(lot['quantity_kg']))
                ends[j] = m.new_int_var(1, h, '')
                m.add_max_equality(ends[j], [0] + [(t+1)*busy[j][i] for i, t in enumerate(open_times)])
                if lot['deadline'] is not None:
                    m.add(ends[j] <= lot['deadline'])
            if len(targets) > 1:
                if x['routing'][s] == 'all':
                    for e in targets:
                        m.add(sum(d[j, e]) >= sum(starts[j]))
                else:
                    selected = vector(len(targets), 1)
                    for pick, e in zip(selected, targets):
                        m.add(sum(d[j, e]) == 0).only_enforce_if(pick.Not())
                    m.add(sum(selected) == sum(starts[j]))

        config = x['changeover']
        release_index = {j: bisect_left(open_times, lot['release']) for j, lot in lots.items()}
        setup_table = {j: [config['initial_minutes']] + [
            (prior['yarn'] != lot['yarn']) * config['yarn_minutes']
            + (prior['color'] != lot['color']) * config['color_minutes']
            for prior in lots.values()] for j, lot in lots.items()}
        last_order = [0] + vector(len(open_times), len(lots))
        idle = [0] + vector(len(open_times), len(open_times))
        for i, t in enumerate(open_times):
            unused = m.new_bool_var('')
            m.add(sum(busy[j][i] for j in lots) + unused == 1)
            m.add(last_order[i+1] == last_order[i]).only_enforce_if(unused)
            m.add(idle[i+1] == idle[i]+1).only_enforce_if(unused)
            m.add(idle[i+1] == 0).only_enforce_if(unused.Not())
            for number, (j, lot) in enumerate(lots.items(), 1):
                m.add(last_order[i+1] == number).only_enforce_if(busy[j][i])
                lengths = setup_table[j]
                effort = m.new_int_var(0, max(lengths), '')
                m.add_element(last_order[i], lengths, effort)
                start = starts[j][i]
                if t < lot['release']:
                    m.add(start == 0)
                else:
                    m.add(idle[i] >= effort).only_enforce_if(start)
                    m.add(effort <= i - release_index[j]).only_enforce_if(start)

    if x['objective'] == 'makespan':
        finish = m.new_int_var(1, h, '')
        for end in ends.values():
            m.add(finish >= end)
        m.minimize(finish)
    else:
        late = {j: m.new_int_var(0, h, '') for j in lots}
        for j, order in lots.items():
            m.add(late[j] >= ends[j] - order['due'])
        m.minimize(sum(late[j] * (order['weight'] if x['objective'] == 'weighted_tardiness' else 1)
                       for j, order in lots.items()))
    return m, lambda solver: _result(x, solver, q, d, ends)
