"""The standalone cumulative-flow model and the finite search protocol."""

import time

from ortools.sat.python import cp_model


def _search(x, seconds, build):
    # After the last release and closure, delete idle minutes with no flow,
    # transit or setup. Each quantum visits each machine and edge at most once.
    stop = time.monotonic() + seconds
    lots, stages, edges = x['orders'], x['stages'], x['edges']
    windows = x['shift_calendar'] + [w for v in x['downtimes'].values() for w in v]
    release = max(o['release'] for o in lots)
    last = max([release] + [end for _, end in windows])
    effort = sum(x['changeover'].values())
    mass = sum(round(10 * o['quantity_kg']) for o in lots)
    delays = sum(e['transfer_delay_minutes'] for e in edges)
    bound = last + len(stages) * len(lots) * effort + mass * (len(stages) + len(edges) + delays)
    if x['horizon_slots'] is not None:
        bound = min(bound, x['horizon_slots'])
    if all(o['deadline'] is not None for o in lots):
        bound = min(bound, max(o['deadline'] for o in lots))
    if any(o['deadline'] is not None and o['deadline'] <= o['release'] for o in lots):
        # This contradiction persists at any horizon. Still ask CP-SAT for proof.
        bound = 1
    speed = min(v['rate_kg_per_hour'] // 6 for v in stages.values())
    h = min(bound, max(8, release + len(stages) + delays + len(lots) * effort + (mass + speed - 1) // speed))
    while True:
        if h * len(lots) * (len(stages) + len(edges)) > 150000 or time.monotonic() >= stop:
            return {'status': 'UNKNOWN', 'objective': None}
        model, extract = build(x, h)
        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = max(0.001, stop - time.monotonic())
        solver.parameters.num_search_workers = 4
        status = solver.solve(model)
        if status == cp_model.INFEASIBLE and h < bound:
            h = min(bound, 2 * h)
            continue
        if status != cp_model.OPTIMAL:
            return {'status': solver.status_name(status), 'objective': None}
        plan = extract(solver)
        if h == bound or x['objective'] == 'makespan' or not plan['objective']:
            return plan
        # Any strictly better tardiness score bounds every completion time.
        best = plan['objective'] - 1
        weighted = x['objective'] == 'weighted_tardiness'
        limit = max(o['due'] + best // (o['weight'] if weighted else 1) for o in lots)
        if limit <= h:
            return plan
        h = min(bound, limit)


def _result(x, solver, q, d, ends):
    # Compact vectors retain internal zeros including all calendar pauses.
    def pack(variables):
        values = [solver.value(v) for v in variables]
        slots = [t for t, v in enumerate(values) if v]
        return [slots[0], values[slots[0]:slots[-1] + 1]] if slots else [0, []]

    orders = {o['id']: o for o in x['orders']}
    proc = {j: {s: pack(q[j, s]) for s in x['stages']} for j in orders}
    sent = {j: {a + '->' + b: pack(d[j, (a, b)]) for k, (a, b) in d if k == j} for j in orders}
    setups = []
    c = x['changeover']
    for s in x['stages']:
        closed = x['shift_calendar'] + x['downtimes'].get(s, [])
        prev = None
        for first, j in sorted((proc[j][s][0], j) for j in orders if proc[j][s][1]):
            order = orders[j]
            needed = c['initial_minutes'] if prev is None else sum(
                c[k + '_minutes'] for k in ('yarn', 'color') if prev[k] != order[k])
            if needed:
                start = first
                while needed and start:
                    start -= 1
                    needed -= int(not any(a <= start < b for a, b in closed))
                if needed:
                    raise ValueError('insufficient setup time')
                setups.append({'order': j, 'stage': s, 'start': start, 'end': first})
            prev = order
    finish = {j: solver.value(ends[j]) for j in orders}
    return {'status': 'OPTIMAL', 'objective': round(solver.objective_value),
            'completion_time_minutes': max(finish.values()), 'completion_by_order': finish,
            'processing': proc, 'departures': sent, 'setups': setups}


def _cumulative(x, h):
    m = cp_model.CpModel()
    J = {o['id']: o for o in x['orders']}
    S = x['stages']
    E = {(e['source'], e['target']): e for e in x['edges']}
    T = range(h)
    cap = lambda kg: round(10 * kg)
    flag = lambda: m.new_bool_var('')
    P, q, D, d = {}, {}, {}, {}

    # Cumulative variables at boundary t exclude work in slot t.
    def series(limit, rate):
        dose = [m.new_int_var(0, min(limit, rate // 6), '') for t in T]
        total = [0] + [m.new_int_var(0, limit, '') for t in T]
        for t in T:
            m.add(total[t + 1] == total[t] + dose[t])
        return dose, total

    for j, lot in J.items():
        size = cap(lot['quantity_kg'])
        for s in S:
            q[j, s], P[j, s] = series(size, S[s]['rate_kg_per_hour'])
        for e in E:
            d[j, e], D[j, e] = series(size, E[e]['transport_rate_kg_per_hour'])

    def arrived(j, e, t):
        return D[j, e][max(0, t - E[e]['transfer_delay_minutes'])]

    for e, edge in E.items():
        for t in T:
            m.add(sum(d[j, e][t] for j in J) <= edge['transport_rate_kg_per_hour'] // 6)
            m.add(sum(D[j, e][t+1] - arrived(j, e, t+1) for j in J) <= cap(edge['transit_capacity_kg']))
        for j in J:
            m.add(D[j, e][h] == arrived(j, e, h))

    finish = {}
    for s, machine in S.items():
        inc = [e for e in E if e[1] == s]
        out = [e for e in E if e[0] == s]
        for t in T:
            inputs, outputs = [], []
            for j in J:
                if inc:
                    ready = sum(arrived(j, e, t+1) for e in inc) - P[j, s][t]
                    m.add(ready >= q[j, s][t])
                    inputs.append(ready)
                if out:
                    left = P[j, s][t] - sum(D[j, e][t+1] for e in out)
                    m.add(left >= 0)
                    outputs.append(left + q[j, s][t])
            if inc:
                m.add(sum(inputs) <= cap(machine['input_buffer_capacity_kg']))
            if out:
                m.add(sum(outputs) <= cap(machine['output_buffer_capacity_kg']))
        for j in J:
            required = sum(D[j, e][h] for e in inc) if inc else cap(J[j]['raw_kg'][s])
            m.add(P[j, s][h] == required)
            m.add(P[j, s][h] == (sum(D[j, e][h] for e in out) if out else cap(J[j]['quantity_kg'])))

        # Open-minute coordinates make processing resume at the first open slot.
        closed = x['shift_calendar'] + x['downtimes'].get(s, [])
        free = [t for t in T if not any(a <= t < b for a, b in closed)]
        for t in set(T) - set(free):
            for j in J:
                m.add(q[j, s][t] == 0)
        n = len(free)
        used, starts, ends = {}, {}, {}
        for j in J:
            on = [flag() for _ in free]
            for t, active in zip(free, on):
                m.add(q[j, s][t] >= active)
                m.add(q[j, s][t] <= active * (machine['rate_kg_per_hour'] // 6))
            used[j] = flag()
            starts[j] = m.new_int_var(0, n, '')
            ends[j] = m.new_int_var(0, n, '')
            m.add_min_equality(starts[j], [n] + [n - (n-i)*v for i, v in enumerate(on)])
            m.add_max_equality(ends[j], [0] + [(i+1)*v for i, v in enumerate(on)])
            m.add_max_equality(used[j], [0] + on)
            m.add(sum(on) == ends[j] - starts[j] + n * (1-used[j]))
            if not out:
                finish[j] = m.new_int_var(0, h, '')
                m.add_max_equality(finish[j], [0] + [(t+1)*v for t, v in zip(free, on)])
            if s in x['routing']:
                flags = [flag() for _ in out]
                for f, e in zip(flags, out):
                    m.add(D[j, e][h] >= f)
                    m.add(D[j, e][h] <= cap(J[j]['quantity_kg']) * f)
                count = 1 if x['routing'][s] == 'one' else len(out)
                m.add(sum(flags) == count * used[j])

        # The dummy node marks the initial setup. A skipped machine has no setup.
        c = x['changeover']
        empty = flag()
        arcs = [(0, 0, empty)]
        m.add(sum(used.values()) == 0).only_enforce_if(empty)
        for i, j in enumerate(J, 1):
            head = flag()
            arcs.extend([(i, i, used[j].Not()), (0, i, head), (i, 0, flag())])
            ready = sum(t < J[j]['release'] for t in free)
            m.add(starts[j] >= ready + c['initial_minutes']).only_enforce_if(head)
            for k, a in enumerate(J, 1):
                if a == j:
                    continue
                next_job = flag()
                arcs.append((k, i, next_job))
                gap = sum(c[f + '_minutes'] for f in ('color', 'yarn') if J[a][f] != J[j][f])
                m.add(starts[j] >= ends[a] + gap).only_enforce_if(next_job)
                m.add(starts[j] >= ready + gap).only_enforce_if(next_job)
        m.add_circuit(arcs)

    for j in J:
        if J[j]['deadline'] is not None:
            m.add(finish[j] <= J[j]['deadline'])
    if x['objective'] == 'makespan':
        total = m.new_int_var(0, h, '')
        m.add_max_equality(total, list(finish.values()))
    else:
        total = 0
        for j in J:
            delay = m.new_int_var(0, h, '')
            m.add_max_equality(delay, [0, finish[j] - J[j]['due']])
            total += delay * (J[j]['weight'] if x['objective'] == 'weighted_tardiness' else 1)
    m.minimize(total)
    return m, lambda solver: _result(x, solver, q, d, finish)
