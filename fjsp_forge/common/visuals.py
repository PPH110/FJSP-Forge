"""Offline SVG timelines from independently validated data, never from Python code."""

from __future__ import annotations

import argparse
from html import escape
import math
from pathlib import Path

from .config import DATA
from .dataset_io import parse_json


def write_artifact(path: Path, content: str, suffixes: tuple[str, ...]) -> None:
    """Create a new artifact, never inside the training data or over an existing file."""
    target = path.resolve()
    if path.suffix.lower() not in suffixes:
        raise ValueError("Output must end in " + " or ".join(suffixes))
    if target.is_relative_to(DATA.resolve()) or "generated_data" in map(str.casefold, (*path.parts, *target.parts)):
        raise ValueError("Save previews, charts and reports outside generated_data")
    target.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(content.rstrip("\n") + "\n")


_COLORS = ("#156e71", "#3755a8", "#ad4c20", "#884282", "#35763a", "#38698b", "#7f5524")
_LEFT, _RIGHT, _TOP, _ROW = 192, 1232, 165, 56
_BREAK, _EDGE = "#ffce46", "#854400"


def _rect(x, y, width, height, color, radius=0):
    return (f'<rect x="{x:.3f}" y="{y:.3f}" width="{width:.3f}" height="{height:.3f}" '
            f'rx="{radius}" fill="{color}"/>')


def _text(x, y, value, size=14, color="#264059", anchor="start", weight=500):
    return (f'<text x="{x:.3f}" y="{y:.3f}" text-anchor="{anchor}" font-size="{size}" '
            f'font-weight="{weight}" fill="{color}">{escape(str(value))}</text>')


def _frame(title, subtitle, note, finish, unit, rows, column, extra=0):
    """Draw an evenly spaced timeline with integer ticks and an explicit endpoint."""
    height = _TOP + len(rows) * _ROW + 84 + extra
    scale = (_RIGHT - _LEFT) / finish
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="1410" height="{height}" '
        f'viewBox="0 0 1410 {height}" role="img" aria-labelledby="title desc">',
        f'<title id="title">{escape(title)}</title><desc id="desc">{escape(subtitle)}. {escape(note)}</desc>',
        '<style>text{font-family:"Segoe UI","Microsoft YaHei","Noto Sans CJK SC",sans-serif;'
        'font-variant-numeric:tabular-nums}g:hover&gt;rect{stroke:#101d39;stroke-width:1.2}</style>',
        '<defs><pattern id="setup" width="7" height="7" patternUnits="userSpaceOnUse">'
        '<path d="M0 7L7 0" stroke="white" stroke-opacity=".45" stroke-width="2"/></pattern>'
        '<pattern id="down" width="6" height="6" patternUnits="userSpaceOnUse">'
        '<rect width="6" height="6" fill="#fce5da"/><path d="M0 0L6 6" stroke="#d88b6e"/></pattern></defs>',
        _rect(0, 0, 1410, height, "#fff"), _rect(0, 0, 1410, 104, "#142c45"),
        _text(38, 45, title, 28, "#fff", weight=700), _text(38, 78, subtitle, 16, "#cedce7"),
        _text(1368, 59, f"{finish} {unit}", 28, "#91ead2", "end", 700),
        _text(40, 143, unit, 14), _text(1320, 143, column, 14, anchor="middle"),
    ]
    for i, (label, total) in enumerate(rows):
        y = _TOP + i * _ROW
        svg.extend([_rect(32, y, 1346, _ROW - 2, "#f1f5f9" if i % 2 == 0 else "#f9fbfd", 6),
                    _text(44, y + 33, label, 16, weight=600), _text(1320, y + 33, total, 16, anchor="middle")])
    step = max(1, math.ceil(finish / 12))
    ticks = [t for t in range(0, finish, step) if (finish - t) * scale >= 54] + [finish]
    for t in ticks:
        x = _LEFT + scale * t
        svg.extend([_text(x, 144, t, 14, anchor="middle"), _rect(x, 151, 1, height - extra - 223, "#cfdae5")])
    svg.append(_text(40, height - 25, note, 14, "#536a82"))
    return svg, scale, height


def _shop_breaks(windows, finish, machine_count, unit, zh):
    """Draw one continuous span per closure; stagger nearby time labels below the axis."""
    from fjsp_forge.fjsp.modeling import merge_intervals

    scale = (_RIGHT - _LEFT) / finish
    bottom = _TOP + machine_count * _ROW - 2
    spans, labels, occupied = [], [], []
    for start, end in merge_intervals(windows):
        if start >= finish:
            continue
        left, right = _LEFT + start * scale, _LEFT + min(finish, end) * scale
        mid = (left + right) / 2
        duration = end - start
        if zh:
            caption = f"全车间休息时段：从第 {start} {unit}到第 {end} {unit}（共 {duration} {unit}）"
        else:
            tick = unit.removesuffix("s")
            short = {"second": "s", "minute": "min", "hour": "h"}[tick]
            caption = f"Shop-wide break: from {tick} {start} to {tick} {end} ({duration} {short})"
        width = (370 if zh else 396) + 10 * sum(len(str(n)) for n in (start, end, duration))
        x = min(max(mid - width / 2, 36), 1374 - width)
        row = next((i for i, edge in enumerate(occupied) if edge + 10 <= x), len(occupied))
        if row == len(occupied):
            occupied.append(0)
        occupied[row] = x + width
        y = bottom + 17 + row * 38
        # Keep machine-specific hatching visible underneath a coincident break.
        spans.extend([
            f'<g data-break-start="{start}" data-break-end="{end}"><title>{caption}</title>',
            f'<rect x="{left:.3f}" y="{_TOP}" width="{right-left:.3f}" height="{bottom-_TOP}" '
            f'fill="{_BREAK}" fill-opacity=".76"/>',
            f'<path d="M{left:.3f} {_TOP}V{bottom} M{right:.3f} {_TOP}V{bottom}" stroke="{_EDGE}" stroke-width="2"/>',
            _rect(left, _TOP - 3, right - left, 5, _EDGE),
            _rect(left, bottom - 2, right - left, 5, _EDGE),
            f'<path d="M{mid:.3f} {bottom}V{y}" stroke="{_EDGE}" stroke-width="2"/></g>',
        ])
        labels.extend([f'<g data-label-row="{row}">', _rect(x, y, width, 30, _BREAK, 5),
                       _text(x + width / 2, y + 20.5, caption, 15, "#462500", "middle", 700), '</g>'])
    return spans + labels, len(occupied) * 38 + (8 if occupied else 0)


def fjsp_svg(instance: dict, solution: dict, lang: str = "zh") -> str:
    """Show occupancy by job, setup intervals, machine outages and shop breaks."""
    from fjsp_forge.fjsp.modeling import validate_schedule, work_segments

    errors = validate_schedule(instance, solution)
    if errors:
        raise ValueError("Invalid FJSP schedule: " + "; ".join(errors[:3]))
    zh = lang == "zh"
    unit = {"second": "秒", "minute": "分钟", "hour": "小时"}[instance["time_unit"]] if zh else instance["time_unit"] + "s"
    finish = solution["makespan"]
    machines, jobs = instance["machines"], instance["jobs"]
    ops = {op["name"]: (i, op) for i, job in enumerate(jobs) for op in job["operations"]}
    lanes = {machine: [] for machine in machines}
    for item in solution["schedule"]:
        lanes[item["machine"]].append(item)
    rows = [(m, f'{sum(b - a for op in lane for a, b in work_segments(instance, op)) / finish:.1%}')
            for m, lane in lanes.items()]
    subtitle = (f"{len(jobs)} 个工件  ·  {len(ops)} 道工序  ·  {len(machines)} 台机器" if zh else
                f"{len(jobs)} jobs  ·  {len(ops)} operations  ·  {len(machines)} machines")
    if solution["objective_type"] == "total_tardiness":
        subtitle += ("  ·  总拖期 " if zh else "  ·  Total tardiness ") + f'{solution["objective_value"]} {unit}'
    breaks, extra = _shop_breaks(instance.get("shift_calendar", []), finish, len(machines), unit, zh)
    if not breaks:
        subtitle += "  ·  无统一休息时段" if zh else "  ·  No shop-wide breaks"
    svg, scale, height = _frame(
        "柔性作业车间排程" if zh else "Flexible job shop schedule", subtitle,
        "占用率含准备与加工，以整段排程为分母。悬停查看工序、夹具与起止时刻。" if zh else
        "Occupied = setup + processing over the full schedule. Hover to inspect operations, fixtures and times.",
        finish, unit, rows, "占用率" if zh else "Occupied", extra,
    )
    for i, (machine, lane) in enumerate(lanes.items()):
        y = _TOP + i * _ROW + 9
        for start, end in instance.get("downtimes", {}).get(machine, []):
            if start < finish:
                label = "停机" if zh else "Downtime"
                svg.extend([f'<g><title>{label} [{start}, {end})</title>',
                            _rect(_LEFT + start * scale, y, (min(finish, end) - start) * scale, 36, "url(#down)"), '</g>'])
        for item in sorted(lane, key=lambda a: a["start"]):
            name, start, end = item["operation"], item["start"], item["end"]
            index, op = ops[name]
            setup = op.get("setup", {}).get(machine, 0)
            duration = op["eligible"][machine]
            info = (f"准备 {setup}，加工 {duration}，夹具" if zh else
                    f"Setup {setup}, processing {duration}, fixture")
            title = f"{name} · {machine} · [{start}, {end}) {unit} · {info} {op.get('fixture') or '—'}"
            svg.extend([f'<g data-operation="{escape(name)}" data-machine="{escape(machine)}" '
                        f'data-start="{start}" data-end="{end}" data-setup="{setup}">',
                        f'<title>{escape(title)}</title>'])
            for a, b in work_segments(instance, item):
                x, width = _LEFT + a * scale, (b - a) * scale
                svg.append(f'<g data-work-start="{a}" data-work-end="{b}">')
                svg.append(_rect(x, y, width, 36, _COLORS[index % len(_COLORS)], 4))
                if setup:
                    n = min(setup, b - a)
                    svg.append(_rect(x, y, n * scale, 36, "url(#setup)", 4))
                    setup -= n
                if width > 10 * len(name) + 10:
                    svg.append(_text(x + width / 2, y + 23, name, 14, "#fff", "middle", 600))
                svg.append("</g>")
            svg.append("</g>")
    svg.extend(breaks)
    legend = [(_COLORS[0], "颜色区分工件" if zh else "Job color"),
              ("url(#setup)", "准备" if zh else "Setup"),
              ("url(#down)", "机器停机" if zh else "Machine downtime")]
    if breaks:
        legend.append((_BREAK, "全车间休息" if zh else "Shop-wide break"))
    for i, (color, label) in enumerate(legend):
        x = 40 + i * 213
        if i == 1:
            svg.append(_rect(x, height - 64, 25, 14, _COLORS[0], 3))
        svg.extend([_rect(x, height - 64, 25, 14, color, 3), _text(x + 34, height - 52, label)])
    return "\n".join([*svg, "</svg>"])


def flow_svg(instance: dict, solution: dict, lang: str = "zh") -> str:
    """Render a checked yarn schedule for either a network or a seven-machine line."""
    from .codec import expand_solution
    from ..yarn_flow.calendar import preparation_slots
    from fjsp_forge.yarn_flow.modeling import STAGES, STAGE_LABELS, validate_flow_solution

    if instance.get("schema_version") == "yarn-network":
        return network_svg(instance, solution, lang)
    solution = expand_solution(solution)
    valid, errors = validate_flow_solution(instance, solution)
    if not valid:
        raise ValueError("Invalid yarn schedule: " + "; ".join(errors[:3]))
    zh = lang == "zh"
    dt = instance["slot_minutes"]
    finish = solution["completion_time_minutes"]
    lanes = [(s, STAGE_LABELS[s][lang], solution["processing_kg_per_slot"][s]) for s in STAGES]
    for branch in ("a", "b"):
        label = ("设备5 消耗 " if zh else "M5 intake ") + branch.upper()
        lanes.append((f"intake_{branch}", label, solution["stage5_consumption_by_branch_kg_per_slot"][f"branch_{branch}_stage4"]))
    rows = [(label, f'{math.fsum(a["kg"] for a in lane):.1f}') for _, label, lane in lanes]
    peak = max(a["kg"] for _, _, lane in lanes for a in lane)
    quantity = instance["lot"]["quantity_kg"]
    starts = solution["first_processing_slot"]
    lag = (starts["stage2"] - starts["stage1"]) * dt
    unit = "分钟" if zh else "minutes"
    breaks, extra = _shop_breaks(instance.get("shift_calendar", []), finish, len(rows), unit, zh)
    prep = preparation_slots(instance, solution)
    svg, scale, height = _frame(
        "连续纱线物料流排程" if zh else "Continuous yarn flow schedule",
        f"批量 {quantity:g} kg  ·  设备 1 至 2 实际启动间隔 {lag} 分钟  ·  设备 5 在第 {starts['stage5'] * dt} 分钟启动" if zh else
        f"Lot {quantity:g} kg  ·  Actual M1 to M2 start lag {lag} min  ·  M5 starts at {starts['stage5'] * dt} min",
        f"每列 {dt} 分钟。柱高按每槽实际质量统一缩放，最高 {peak:g} kg。末两行是设备 5 的分路消耗，不计作额外产量。" if zh else
        f"Each bar represents {dt} min. Shared height scale: 0–{peak:g} kg per slot. The two M5 intakes are not extra output.",
        finish, unit, rows, "累计 / kg" if zh else "Total / kg", extra,
    )
    colors = ("#285981", "#285981", "#157871", "#157871", "#ae501c", "#ae501c", "#5246a0", "#157871", "#ae501c")
    for i, (key, label, lane) in enumerate(lanes):
        baseline = _TOP + (i + 1) * _ROW - 9
        _flow_calendar(svg, instance, key, baseline, scale, finish, prep.get(key, set()), zh)
        for row in lane:
            slot, kg = row["slot"], row["kg"]
            if not kg:
                continue
            start, end = slot * dt, (slot + 1) * dt
            bar = 38 * kg / peak
            width = scale * dt
            svg.extend([f'<g data-stage="{key}" data-slot="{slot}" data-kg="{kg}">',
                        f'<title>{escape(label)} · [{start}, {end}) min · {kg:g} kg</title>',
                        _rect(_LEFT + scale * start, baseline - bar, width - min(0.7, width * 0.04), bar, colors[i]),
                        '</g>'])
    svg.extend(breaks)
    for i, (label, color) in enumerate(zip(
        ("前道加工", "支线 A", "支线 B", "汇流加工") if zh else ("Upstream", "Route A", "Route B", "Merge"),
        (colors[0], colors[2], colors[4], colors[6]),
    )):
        x = 40 + i * 213
        svg.extend([_rect(x, height - 64, 25, 14, color, 3), _text(x + 34, height - 52, label)])
    return "\n".join([*svg, "</svg>"])


def _flow_calendar(svg, x, stage, baseline, scale, finish, setup, zh):
    from ..fjsp.modeling import merge_intervals

    for a, b in merge_intervals(x.get("downtimes", {}).get(stage, [])):
        if a < finish:
            label = "设备停机" if zh else "Maintenance"
            svg.extend([f'<g><title>{label} [{a},{b})</title>',
                        _rect(_LEFT + a * scale, baseline - 38, (min(b, finish) - a) * scale, 38, "url(#down)"), "</g>"])
    for t in sorted(setup):
        label = "准备或重启" if zh else "Setup or restart"
        svg.extend([f'<g data-preparation="{t}"><title>{label} [{t},{t+1})</title>',
                    _rect(_LEFT + t * scale, baseline - 34, scale, 34, "#607184"),
                    _rect(_LEFT + t * scale, baseline - 34, scale, 34, "url(#setup)"), "</g>"])


def network_svg(x: dict, plan: dict, lang: str = "zh") -> str:
    """Print order-specific production, downtime and changeover on each machine."""
    from ..network import validate_solution

    ok, errors = validate_solution(x, plan)
    if not ok:
        raise ValueError(f"Invalid network schedule: {errors[:3]}")
    zh, finish = lang == "zh", plan["completion_time_minutes"]
    orders = [o["id"] for o in x["orders"]]
    lanes = plan["processing"]
    rows = [(s, f'{sum(sum(lanes[j][s][1]) for j in orders)/10:g}') for s in x["stages"]]
    unit = "分钟" if zh else "minutes"
    breaks, extra = _shop_breaks(x["shift_calendar"], finish, len(rows), unit, zh)
    legend_rows = (len(orders) + 4) // 5
    svg, scale, height = _frame(
        "多订单纱线网络" if zh else "Yarn production network",
        f'{len(rows)} 台设备 · {len(orders)} 份订单 · 目标值 {plan["objective"]}' if zh else
        f'{len(rows)} machines · {len(orders)} orders · Objective {plan["objective"]}',
        "颜色区分订单，灰色斜线为准备或换纱，浅红色为停机。悬停可查看加工量。" if zh else
        "Order colors · Gray stripes: setup or changeover · Peach: downtime. Hover to inspect quantities.",
        finish, unit, rows, "累计 / kg" if zh else "Total / kg", extra + 28 * (legend_rows - 1))
    for i, (s, _) in enumerate(rows):
        baseline = _TOP + (i + 1) * _ROW - 9
        windows = [*x["shift_calendar"], *x["downtimes"].get(s, [])]
        setup = {t for event in plan["setups"] if event["stage"] == s
                 for t in range(event["start"], event["end"]) if not any(a <= t < b for a, b in windows)}
        _flow_calendar(svg, x, s, baseline, scale, finish, setup, zh)
        cap = x["stages"][s]["rate_kg_per_hour"] // 6
        for k, j in enumerate(orders):
            start, vector = lanes[j][s]
            for t, n in enumerate(vector, start):
                if not n:
                    continue
                bar = 38 * n / cap
                svg.extend([f'<g data-order="{escape(j)}" data-stage="{escape(s)}" data-slot="{t}">',
                            f'<title>{escape(j)} · [{t},{t+1}) · {n/10:g} kg</title>',
                            _rect(_LEFT + t * scale, baseline - bar, scale * .96, bar, _COLORS[k % len(_COLORS)]), "</g>"])
    svg.extend(breaks)
    for k, j in enumerate(orders):
        left = 40 + 264 * (k % 5)
        top = height - 64 - 28 * (legend_rows - 1 - k // 5)
        svg.extend([_rect(left, top, 24, 14, _COLORS[k % len(_COLORS)], 3),
                    _text(left + 32, top + 12, f'{j} · {plan["completion_by_order"][j]} min')])
    return "\n".join([*svg, "</svg>"])


def gantt_main(render, argv=None) -> None:
    parser = argparse.ArgumentParser(description=render.__doc__)
    parser.add_argument("--input", type=Path, required=True, help="JSON object with instance and solution")
    parser.add_argument("--output", type=Path, required=True, help="New .svg outside generated_data")
    parser.add_argument("--lang", choices=("zh", "en"), default="zh")
    args = parser.parse_args(argv)
    try:
        data = parse_json(args.input.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict) or not all(isinstance(data.get(k), dict) for k in ("instance", "solution")):
            raise ValueError("Expected a JSON object containing instance and solution objects")
        svg = render(data["instance"], data["solution"], args.lang)
        write_artifact(args.output, svg, (".svg",))
    except (ValueError, KeyError, TypeError, AttributeError, OSError) as exc:
        parser.error(str(exc))
    print(args.output)
