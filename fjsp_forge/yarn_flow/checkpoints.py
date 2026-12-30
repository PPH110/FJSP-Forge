"""Local, opt-in restart points for the two solver runs during generation.

Only trusted local caches may be reused. Release replay never reads this cache.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
from uuid import uuid4

import ortools

from . import calendar, modeling as flow, schema, validation
from .program import build_standalone_flow_code


def _digest(data: dict) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True, allow_nan=False).encode()).hexdigest()


def solve_checked(instance: dict, limit: float, cache: Path | None, *, target: bool, language: str = 'en') -> dict:
    """Keep separate cache keys for reference and independently rendered code."""
    label = instance.get('instance_id', 'yarn_flow')
    if cache is not None:
        kind = 'target' if target else 'reference'
        program = (build_standalone_flow_code(instance, language, time_limit_seconds=limit).encode() if target
                   else b'\0'.join(Path(module.__file__).read_bytes() for module in (flow, schema, validation, calendar)))
        key = _digest({'instance': instance, 'kind': kind, 'ortools': ortools.__version__,
                       'python': sys.version, 'program': hashlib.sha256(program).hexdigest()})
        cache.mkdir(parents=True, exist_ok=True)
        path = cache / f'{kind}-{key}.json'
        if path.is_file():
            saved = json.loads(path.read_text(encoding='utf-8'))
            result = saved['result']
            if (saved['key'] != key or saved['digest'] != _digest(result)
                    or result.get('status') != 'OPTIMAL' or not flow.validate_flow_solution(instance, result)[0]):
                raise ValueError(f'Invalid local solver checkpoint: {path}')
            return result
    result = (flow.execute_flow_target(instance, label, language, time_limit_seconds=limit) if target
              else flow.solve_flow_instance(instance, limit))
    if not target and result.get('status') == 'INFEASIBLE':
        # Still require independent confirmation in the pipeline. Never cache an empty plan.
        return result
    if result.get('status') != 'OPTIMAL':
        raise RuntimeError(f"{label} {'target' if target else 'reference'}: {result}")
    valid, errors = flow.validate_flow_solution(instance, result)
    if not valid:
        raise ValueError(f"{label}: {errors}")
    if cache is not None:
        temp = cache / f'.{uuid4().hex}.tmp'
        with temp.open('x', encoding='utf-8') as stream:
            json.dump({'key': key, 'result': result, 'digest': _digest(result)}, stream, allow_nan=False)
        temp.replace(path)
    return result
