"""Network order sheets, mathematical models and checked explanations."""

from .schema import validate_instance


_OBJECTIVES = {
    'makespan': ('全部订单的最大完工时间', 'makespan', r'\min\max_j C_j'),
    'total_tardiness': ('总拖期', 'total tardiness', r'\min\sum_j\max(0,C_j-d_j)'),
    'weighted_tardiness': ('加权总拖期', 'weighted total tardiness', r'\min\sum_j w_j\max(0,C_j-d_j)'),
}


def _zh(lang):
    if lang not in ('en', 'zh'):
        raise ValueError('unsupported language')
    return lang == 'zh'


def prompt(x, lang):
    validate_instance(x)
    zh = _zh(lang)
    none = '无' if zh else 'none'

    def display(t):
        return none if t is None else t

    def calendar(periods):
        return ', '.join(f'[{a},{b})' for a, b in periods) or none

    lines = ['请按订单安排无损纱线生产。以 1 分钟为一槽，槽号从 0 起，质量以 0.1 kg 为最小单位。'
             if zh else 'Schedule lossless yarn orders in one-minute slots starting at 0, with a 0.1 kg mass quantum.']
    for o in x['orders']:
        j, qty, yarn, color = (o[k] for k in ('id', 'quantity_kg', 'yarn', 'color'))
        raw = ', '.join(f'{s}: {v} kg' for s, v in o['raw_kg'].items())
        release, due, deadline, weight = (display(o[k]) for k in ('release', 'due', 'deadline', 'weight'))
        lines.append(f'订单 {j}：{qty} kg，纱种 {yarn}，颜色 {color}，投入量（{raw}）；释放时刻 {release}，'
                     f'软交期 {due}，硬截止 {deadline}，权重 {weight}。' if zh else
                     f'Order {j}: {qty} kg, yarn {yarn}, color {color}, inputs ({raw}); release {release}, '
                     f'soft due date {due}, hard deadline {deadline}, weight {weight}.')
    for s, device in x['stages'].items():
        rate = device['rate_kg_per_hour']
        before, after = (display(device.get(k + '_buffer_capacity_kg')) for k in ('input', 'output'))
        periods = calendar(x['downtimes'].get(s, []))
        lines.append(f'{s}：最高 {rate} kg/h；输入、输出缓冲容量（kg）分别为 {before}、{after}；停机 {periods}。'
                     if zh else f'{s}: up to {rate} kg/h; input/output buffer capacities (kg) {before}/{after}; downtime {periods}.')
    for e in x['edges']:
        label = e['source'] + '->' + e['target']
        delay, rate, stock = (e[k] for k in ('transfer_delay_minutes', 'transport_rate_kg_per_hour', 'transit_capacity_kg'))
        lines.append(f'{label}：转运 {delay} 分钟，限速 {rate} kg/h，在途容量 {stock} kg。' if zh else
                     f'{label}: delay {delay} min, dispatch limit {rate} kg/h, transit capacity {stock} kg.')
    for s, rule in x['routing'].items():
        if rule == 'all':
            lines.append(f'每个经过 {s} 的订单都要向每条出边分配正质量，各路不要求同步。' if zh else
                         f'Each order using {s} must send positive mass to every outbound route, without synchronization.')
        else:
            lines.append(f'每个经过 {s} 的订单只能选择一条出边输送全部物料。' if zh else
                         f'Each order using {s} must choose just one outgoing route for its entire flow there.')
    first, yarn, color = (x['changeover'][k+'_minutes'] for k in ('initial', 'yarn', 'color'))
    rest = calendar(x['shift_calendar'])
    lines.append((f'全车间休息时段：{rest}。每台设备首次准备 {first} 分钟；相邻订单换纱种加 {yarn} 分钟、换色加 {color} 分钟，'
                  '两项累加。准备和生产均独占设备，每个订单在所用设备上只加工一段。准备不得早于订单释放，允许提前于到料，'
                  '占用首个加工槽之前紧邻的可用分钟。准备与加工只因该机停机或车间休息暂停，下一个可用分钟继续。') if zh else
                 (f'Shop breaks: {rest}. Each machine needs {first} min before its first order. Between consecutive orders, '
                  f'add {yarn} min for a yarn change and {color} min for a color change. Each order uses a machine in one '
                  'exclusive run. Exclusive setup uses the last open minutes just before processing, after release but possibly '
                  'before material arrives. Both setup and processing pause only for downtime or breaks and resume at reopening.'))
    lines.append('独立运输不因设备停机或休息暂停。本槽产出下槽起才可发运；发料经指定时延后到达，先入库再消费。'
                 '不同订单分别记账、不混料，共享各设备和连接的容量。中间及在途库存期初、期末均为零。'
                 '同单原料汇合只约束累计质量，不要求逐槽配比；唯一末端设备须完成每张订单总量。' if zh else
                 'Transport continues through closures. Outputs become dispatchable next slot; delayed receipts enter buffers '
                 'before consumption. Track each order separately, sharing machine, buffer and edge capacities. All intermediate '
                 'and in-transit stocks start and end empty. Within-order merging is cumulative only, without a per-slot recipe. '
                 'The sole sink must finish every order in full.')
    if x['horizon_slots'] is not None:
        h = x['horizon_slots']
        lines.append(f'所有订单必须在第 {h} 分钟或之前完成。' if zh else f'Finish all orders by minute {h}.')
    cn, en, _ = _OBJECTIVES[x['objective']]
    lines.append(f'目标：最小化{cn}。' if zh else f'Objective: minimize {en}.')
    return '\n'.join(lines)


def math_model(x, lang):
    validate_instance(x)
    zh = _zh(lang)
    parts = []

    def text(cn, en):
        parts.append(cn if zh else en)

    def eq(expr):
        parts.append('$$\n' + expr + '\n$$')

    text('对订单 $j$、设备 $s$、边 $e$ 和分钟 $t$，令加工量 $q$、发料量 $f$、到料量 $a$ 和各库存都是非负整数，单位为 0.1 kg。'
         '设 $L_e$ 为运输时延，$R_s,V_e$ 为 kg/h 速率上限；负槽发料为零。',
         'For order $j$, machine $s$, edge $e$ and minute $t$, processing $q$, dispatch $f$, arrival $a$ and stocks '
         'are nonnegative integer quanta of 0.1 kg. Delay is $L_e$, rates $R_s,V_e$ in kg/h; dispatch before zero is zero.')
    eq(r'a_{jet}=f_{je,t-L_e},\qquad \sum_j q_{jst}\le R_s/6,\quad \sum_j f_{jet}\le V_e/6.')
    text('令 $A,D$ 为该设备的入边到料和出边发料之和，$I,O,W$ 为输入、输出、在途库存。在对应库存存在处分别有：',
         'Let $A,D$ sum inbound receipts and outbound dispatch. For input, output and in-transit stocks $I,O,W$ where present:')
    eq(r'\begin{aligned}I_{js,t+1}&=I_{jst}+A_{jst}-q_{jst},&\sum_j(I_{jst}+A_{jst})&\le B_s^{in},\\ '
       r'O_{js,t+1}&=O_{jst}-D_{jst}+q_{jst},&D_{jst}&\le O_{jst},\\ '
       r'W_{je,t+1}&=W_{jet}+f_{jet}-a_{jet},&\sum_j W_{je,t+1}&\le B_e^{tr},\\ '
       r'\sum_j O_{js,t+1}&\le B_s^{out}.\end{aligned}')
    text('以上库存首尾为零；各源设备累计加工对应原料，末端累计加工订单总量。分流按题设令每单正发料出边数等于全部出边数或 1（未使用为 0）。',
         'These stocks start and end at zero. Each source processes its stated feed and the sink the full order. '
         'Count positive outgoing edges per order: all or one as specified, zero if unused.')
    text('删除设备不可用分钟后，每个订单的正加工槽形成唯一连续段 $[u,v)$ 或为空。设 $r$ 为释放对应的可用槽序号，'
         '紧邻前单为 $i$，准备量 $p$ 为纱种和颜色变化时长之和；首单使用首次准备时长、前单结束记为 0。'
         '安排紧邻加工前的准备段，按设备排序并满足：',
         'Index only open minutes on each machine. Each used order occupies one positive run $[u,v)$. Let $r$ be its '
         'release on this clock. For predecessor $i$, setup $p$ adds yarn and color changes; the first uses initial setup '
         'and predecessor end zero. Sequence runs and reserve the immediately preceding setup:')
    eq(r'u_{js}-p_{ijs}\ge\max(v_{is},r_{js}).')
    text('完工 $C_j$ 是末端最后加工槽的实际结束时刻，不得超过给定硬截止或规划期。软交期和权重记为 $d_j,w_j$。目标：',
         'Completion $C_j$ is the wall-clock end of the last sink slot, subject to any deadline and horizon. '
         'Soft due dates and weights are $d_j,w_j$. Objective:')
    eq(_OBJECTIVES[x['objective']][2])
    return '\n\n'.join(parts)


def explanation(x, r, lang):
    cn, en, _ = _OBJECTIVES[x['objective']]
    ends = ', '.join(f'{j}={t}' for j, t in r['completion_by_order'].items())
    value = r['objective']
    return (f'各订单完工时刻（分钟）：{ends}。{cn}的最优值为 {value}。已按订单复核收发料、库存、日历与换线。'
            if _zh(lang) else f'Order completion minutes: {ends}. Optimal {en}: {value}. '
            'Order-level flows, stocks, calendars and changeovers were checked.')
