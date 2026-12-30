"""Lossless minute vectors for generated positive, sorted, sparse yarn events."""

from decimal import Decimal


LANES = ("processing_kg_per_slot", "departures_kg_per_slot", "stage5_consumption_by_branch_kg_per_slot")
FORMAT = "start_slot+quanta_0.1kg"


def _encode(rows):
    if not isinstance(rows, list):
        raise ValueError("Expected sparse yarn events")
    start, values = 0, []
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"slot", "kg"}:
            raise ValueError("Expected slot and kg")
        t, kg = row["slot"], row["kg"]
        if type(t) is not int or t < 0 or type(kg) not in (float, int):
            raise ValueError("Invalid yarn event")
        n = Decimal(str(kg)) * 10
        if not n.is_finite() or n <= 0 or n != n.to_integral_value():
            raise ValueError("Expected positive multiples of 0.1 kg")
        if not values:
            start = t
        gap = t - start - len(values)
        if gap < 0 or t - start > 1_000_000:
            raise ValueError("Unsorted, duplicate or excessive slot span")
        values.extend([0] * gap)
        values.append(int(n))
    return [start, values]


def _decode(lane):
    if not isinstance(lane, list) or len(lane) != 2:
        raise ValueError("Each lane must be [start_slot, integer quanta]")
    start, values = lane
    if type(start) is not int or start < 0 or not isinstance(values, list):
        raise ValueError("Invalid start or quantity array")
    if any(type(n) is not int or n < 0 for n in values):
        raise ValueError("Mass quanta must be nonnegative integers")
    if (not values and start != 0) or (values and (values[0] == 0 or values[-1] == 0)):
        raise ValueError("Noncanonical empty or padded lane")
    return [{"slot": start + i, "kg": n / 10} for i, n in enumerate(values) if n]


def _map_lanes(solution, transform):
    result = dict(solution)
    for k in LANES:
        if not isinstance(solution.get(k), dict):
            raise ValueError(f"Missing yarn lane group: {k}")
        result[k] = {name: transform(rows) for name, rows in solution[k].items()}
    return result


def compress_solution(solution: dict) -> dict:
    """Leave shop and already compact network schedules in their native formats."""
    if not isinstance(solution, dict):
        raise ValueError("Expected a schedule object")
    if "encoding" in solution:
        expand_solution(solution)
        return solution
    if not any(k in solution for k in LANES):
        return solution
    packed = _map_lanes(solution, _encode)
    packed["encoding"] = FORMAT
    if expand_solution(packed) != solution:
        raise ValueError("Packing would change the schedule")
    return packed


def expand_solution(solution: dict) -> dict:
    if not isinstance(solution, dict):
        raise ValueError("Expected a schedule object")
    if "encoding" not in solution:
        return solution
    if solution["encoding"] != FORMAT:
        raise ValueError("Unknown schedule encoding")
    result = _map_lanes(solution, _decode)
    del result["encoding"]
    return result


def pack_repair(prompt, answer, solution, local, lang):
    """Translate the correction as well as the candidate; offsets are not row indices."""
    from .dataset_io import parse_json
    from .training import compact
    from .validation import _block
    from generators.FJSP.corrections import _patch

    candidate_text, answer_text = _block(prompt, "json"), _block(answer, "json")
    candidate = parse_json(candidate_text)
    target = {k: v for k, v in solution.items() if k not in {"solver_wall_time_seconds", "independent_validation"}}
    bad, good = compress_solution(candidate), compress_solution(target)
    edits = _patch(bad, good)
    old = parse_json(answer_text) if local else _patch(candidate, target)
    if len(edits) != len(old) or len(edits) > 1:
        raise ValueError("Unexpected multi-cell yarn repair")
    if edits and edits[0]["path"] != old[0]["path"]:
        # A changed dose is now an integer quantum, not kg.
        answer = answer.partition("```")[0].split("将 `" if lang == "zh" else "Replace `")[0].rstrip()
        path = edits[0]["path"]
        n = edits[0]["value"]
        answer += (f" 将 `{path}` 设为 {n} 个量子。" if lang == "zh" else f" Set `{path}` to {n} quanta.")
        answer += "\n\n```json\n" + answer_text + "\n```"
    hint = ("各质量序列为 [起始槽, 逐分钟整数数组]，一个量子为 0.1 kg。" if lang == "zh" else
            "Each mass series is [first slot, integer minute vector] in 0.1 kg quanta. ")
    return (hint + prompt.replace(candidate_text, compact(bad)),
            answer.replace(answer_text, compact(edits if local else good)))
