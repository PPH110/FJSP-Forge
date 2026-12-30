"""Render and check the independent cumulative-flow program."""

import ast
import inspect
import json
import math

from ..common.execution import _execute_verified_python
from .reference import inventory_model
from .schema import physical_ir
from . import solver
from .solver import _search
from .validation import validate_solution


_ZH = {
    'After the last release and closure, delete idle minutes with no flow,':
        '最后一次释放和停机后，可删除没有加工、发运、在途和准备的空闲分钟。',
    'transit or setup. Each quantum visits each machine and edge at most once.':
        '每个质量量子最多经过每台设备和每条边一次。',
    'This contradiction persists at any horizon. Still ask CP-SAT for proof.':
        '该冲突与规划期无关，仍由 CP-SAT 验证。',
    'Any strictly better tardiness score bounds every completion time.':
        '更优的拖期目标为每张订单的完工时间提供上界。',
    'Compact vectors retain internal zeros including all calendar pauses.':
        '紧凑数组保留中间的零，包括所有日历暂停。',
    'Cumulative variables at boundary t exclude work in slot t.':
        '边界 t 的累计量不包含槽 t 内的作业。',
    'Open-minute coordinates make processing resume at the first open slot.':
        '只对可用分钟编号，停机后首个可用槽即恢复加工。',
    'The dummy node marks the initial setup. A skipped machine has no setup.':
        '虚拟节点对应首次准备；未被选择的设备不准备。',
}


def _solver_snapshot():
    # Resolve all three definitions against a single revision. Per-function
    # getsource() can read stale line offsets if the file changes during a run.
    source = inspect.getsource(solver)
    names = ('_search', '_result', '_cumulative')
    nodes = [node for node in ast.parse(source).body if isinstance(node, ast.FunctionDef) and node.name in names]
    if tuple(node.name for node in nodes) != names:
        raise ValueError('incomplete or ambiguous network solver template')
    lines = source.splitlines(keepends=True)
    return '\n\n'.join(''.join(lines[n.lineno-1:n.end_lineno]) for n in nodes)


_SOLVER_SOURCE = _solver_snapshot()


def program(x, lang='en'):
    if lang not in ('en', 'zh'):
        raise ValueError('unsupported language')
    raw = json.dumps(physical_ir(x), ensure_ascii=False, separators=(',', ':'), allow_nan=False)
    code = _SOLVER_SOURCE
    if lang == 'zh':
        for en, zh in _ZH.items():
            code = code.replace('# ' + en, '# ' + zh)
    return ('import json\nimport time\nfrom ortools.sat.python import cp_model\n\n\n' + code +
            f'\n\nINSTANCE = json.loads({raw!r})\nRESULT = _search(INSTANCE, 60.0, _cumulative)\n'
            'print(json.dumps(RESULT, ensure_ascii=False))\n')


def parse_instance_from_code(code, *, verify_template=True):
    """Read only the literal physical data. Do not execute the supplied code."""
    from ..common.dataset_io import parse_json
    try:
        tree = ast.parse(code)
        assignments = [node.value for node in tree.body if isinstance(node, ast.Assign) and len(node.targets) == 1
                       and isinstance(node.targets[0], ast.Name) and node.targets[0].id == 'INSTANCE']
        if len(assignments) != 1 or not isinstance(assignments[0], ast.Call):
            raise ValueError('expected one literal INSTANCE')
        call = assignments[0]
        if (ast.dump(call.func) != ast.dump(ast.parse('json.loads', mode='eval').body) or len(call.args) != 1
                or call.keywords or not isinstance(call.args[0], ast.Constant) or not isinstance(call.args[0].value, str)):
            raise ValueError('expected json.loads on a string literal')
        obj = parse_json(call.args[0].value)
        data = physical_ir(obj)
        if obj != data or (verify_template and ast.dump(tree) != ast.dump(ast.parse(program(data)))):
            raise ValueError('network solver code or data differs from the verified template')
        return data
    except (SyntaxError, AttributeError, TypeError, OverflowError, RecursionError) as exc:
        raise ValueError('malformed network program') from exc


def solve_checked(x, time_limit=None):
    limit = 60.0 if time_limit is None else time_limit
    if type(limit) not in (float, int) or not math.isfinite(limit) or limit <= 0:
        raise ValueError('expected a positive finite time limit')
    data = physical_ir(x)
    reference = _search(data, limit, inventory_model)
    if reference['status'] not in ('OPTIMAL', 'INFEASIBLE'):
        raise RuntimeError(f"Unproven network reference: {reference['status']}")
    source = program(data, 'zh')
    if parse_instance_from_code(source) != data:
        raise ValueError('inconsistent network solver inputs')
    result = json.loads(_execute_verified_python(source, 'network', timeout_seconds=90))
    if result.get('status') not in ('OPTIMAL', 'INFEASIBLE'):
        raise RuntimeError(f"Unproven network target: {result.get('status')}")
    if any(reference[k] != result[k] for k in ('status', 'objective')):
        raise ValueError('network formulations disagree')
    if result['status'] == 'OPTIMAL':
        for plan in (reference, result):
            valid, errors = validate_solution(data, plan)
            if not valid:
                raise ValueError(f'network replay failed: {errors}')
    return result
