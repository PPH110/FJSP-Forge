#!/usr/bin/env python3
"""Verify the 25 analytic YarnFlow cases and export test-only conversations."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fjsp_forge.yarn_flow.modeling import (
    execute_flow_target, solve_flow_instance,
    validate_flow_solution,
)
from fjsp_forge.yarn_flow.texts import flow_prompt
from generators.YarnFlow.benchmark import gold_analytical_witness, gold_cases, is_gold


def verify_case(case: dict, time_limit: float) -> None:
    """Check both independently formulated programs against the analytic oracle."""
    instance = case["instance"]
    reference = solve_flow_instance(instance, time_limit)
    target = execute_flow_target(instance, f"gold:{case['id']}", time_limit_seconds=time_limit)
    for label, solution in (("reference", reference), ("standalone", target)):
        if solution.get("status") != "OPTIMAL" or solution.get("objective") != case["expected_completion_slots"]:
            raise ValueError(f"{label} analytic oracle mismatch for {case['id']}")
        valid, errors = validate_flow_solution(instance, solution)
        if not valid:
            raise ValueError(f"Invalid {label} gold schedule for {case['id']}: {errors}")


def benchmark_record(case: dict, language: str) -> dict:
    """Ask for the lower bound and the matching feasible construction, not code."""
    instance = case["instance"]
    oracle = case["oracle"]
    capacity = oracle["capacity_quanta_per_slot"]
    duration = oracle["duration_slots"]
    fill = oracle["feeder_fill_slots"]
    delay = instance["edges"][0]["transfer_delay_minutes"]
    iti = instance["iti"]["min_start_lag_minutes"]
    start2 = max(1 + delay, iti)
    finish = case["expected_completion_minutes"]
    start5 = finish - duration
    if language == "zh":
        task = "请用数学方法求最早完工时间（分钟），说明下界，并给出达到该下界的可行排程构造。无需编写程序。"
        answer = (
            f"最早完工时间为 **{finish} 分钟**。每分钟每台设备最多加工 {capacity} 个 0.1 kg 质量量子，"
            f"加工整批需要 {duration} 分钟。设备2最早于第 max(1+{delay}, {iti}) = {start2} 分钟启动。"
            f"设备5两路各需 1 kg，共 20 个量子，至少需要设备2加工 ceil(20/{capacity}) = {fill} 个槽。"
            f"从设备2到设备5要交接三次，每次至少用 1+{delay} 分钟；首批到料占第一个槽。"
            f"因此设备5最早于第 {start2}+3×(1+{delay})+{fill}−1 = {start5} 分钟启动，"
            f"完工不早于第 {start5}+{duration} = {finish} 分钟。\n\n"
            f"设备1和设备2分别从第 0、{start2} 分钟开始满速运行，各持续 {duration} 分钟。"
            f"设备2向每条支路每分钟分配 {capacity // 2} 个量子。设备3、4各支路均在首次到料时启动，"
            f"以该速率连续加工。设备5从第 {start5} 分钟开始，每分钟各消耗 {capacity // 2} 个量子，"
            f"持续 {duration} 分钟。各缓冲区足以容纳整批物料，所需重叠和启动库存均满足，达到上述下界。"
        )
    elif language == "en":
        task = ("Find the earliest completion time in minutes analytically. Prove a lower bound and give "
                "a feasible schedule attaining it. Do not write code.")
        answer = (
            f"The earliest completion is **{finish} minutes**. Each machine processes at most {capacity} "
            f"quanta of 0.1 kg per minute, so a full lot takes {duration} minutes. Machine 2 cannot start "
            f"before minute max(1+{delay}, {iti}) = {start2}. The two 1 kg feeder minima require 20 quanta "
            f"in total, or at least ceil(20/{capacity}) = {fill} slots of machine 2 output. Three handoffs "
            f"from machine 2 to machine 5 each take 1+{delay} minutes. Counting the first arrival as slot one, "
            f"machine 5 cannot start before minute {start2}+3×(1+{delay})+{fill}−1 = {start5}. Completion is "
            f"therefore no earlier than minute {start5}+{duration} = {finish}.\n\n"
            f"Start machines 1 and 2 at minutes 0 and {start2}, running at full rate for {duration} minutes. "
            f"Send {capacity // 2} quanta per minute to each route. Run each paired machine 3 and 4 continuously "
            f"at that rate from its first arrival. Start machine 5 at minute {start5} and consume {capacity // 2} "
            f"quanta from each route per minute for {duration} minutes. Lot-sized buffers accommodate all stock; "
            "the required overlaps and starting inventories hold. This attains the lower bound."
        )
    else:
        raise ValueError(f"unsupported language: {language}")
    return {"id": f"{case['id']}_{language}", "messages": [
        {"role": "user", "content": flow_prompt(instance, language).rstrip() + "\n\n" + task},
        {"role": "assistant", "content": answer},
    ]}


def _publish(cases: list[dict], output: Path) -> None:
    """Publish only the paired test files after every case has passed."""
    output.parent.mkdir(parents=True, exist_ok=True)
    # Create an ordinary directory so the output inherits its parent's permissions.
    stage = output.parent / f".gold-{uuid4().hex}"
    stage.mkdir()
    try:
        for language in ("zh", "en"):
            folder = stage / language
            folder.mkdir()
            with (folder / "test.jsonl").open("x", encoding="utf-8", newline="\n") as stream:
                for case in cases:
                    stream.write(json.dumps(benchmark_record(case, language), ensure_ascii=False) + "\n")
        if output.exists() or output.is_symlink():
            raise FileExistsError(f"Refusing to overwrite {output}")
        stage.rename(output)
    except Exception:
        for language in ("zh", "en"):
            folder = stage / language
            if folder.is_dir():
                (folder / "test.jsonl").unlink(missing_ok=True)
                folder.rmdir()
        stage.rmdir()
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True,
                        help="new path ending in generated_data/YarnFlow/benchmark")
    parser.add_argument("--time-limit", type=float, default=120.0, help="seconds per solver per case")
    args = parser.parse_args(argv)
    output = args.output_dir.absolute()
    expected = ("generated_data", "YarnFlow", "benchmark")
    if output.parts[-3:] != expected or output.resolve().parts[-3:] != expected:
        parser.error("output directory must end in generated_data/YarnFlow/benchmark")
    if output.exists() or output.is_symlink():
        parser.error(f"Refusing to overwrite {output}")
    if not math.isfinite(args.time_limit) or args.time_limit <= 0:
        parser.error("--time-limit must be finite and positive")
    try:
        cases = gold_cases()
        for case in cases:
            print(f"Checking {case['id']}", file=sys.stderr, flush=True)
            verify_case(case, args.time_limit)
        _publish(cases, output)
    except (ValueError, OSError, RuntimeError) as exc:
        raise SystemExit(str(exc)) from exc
    print(json.dumps({"unique_instances": len(cases), "test_records": len(cases) * 2,
                      "use": "test_only_never_train", "verification": "analytic-and-both-solvers"}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
