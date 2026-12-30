"""Bilingual, text-only supervision. Rendering never performs inference."""

import json
import random
from importlib import import_module

from fjsp_forge.fjsp.schema import physical_ir as fjsp_ir
from .codec import compress_solution


LANGUAGES = ("zh", "en")
REPAIRS = ("data_repair", "code_repair", "schedule_repair")
TASKS = ("modeling", "physical_ir", "schedule", *REPAIRS, "infeasibility", "clarification")
HEADINGS = {
    "zh": ("数学模型", "求解代码", "排产结果", "简要说明"),
    "en": ("Mathematical model", "Solver code", "Schedule", "Explanation"),
}
UNITS = {"minute": "分钟", "second": "秒", "hour": "小时"}


def compact(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def physical_ir(family, instance):
    if family == "FJSP":
        return fjsp_ir(instance)
    if family == "YarnFlow":
        from fjsp_forge.yarn_flow.texts import physical_ir as flow_ir
        return flow_ir(instance)
    if family == "YarnNetwork":
        from fjsp_forge.network import physical_ir as network_ir
        return network_ir(instance)
    raise ValueError(f"Unknown family {family}")


def program(family, instance, language):
    if family == "FJSP":
        from fjsp_forge.fjsp.modeling import build_python_code
        return build_python_code(instance, language)
    if family == "YarnNetwork":
        from fjsp_forge.network import program as network_program
        return network_program(instance, language)
    if family != "YarnFlow":
        raise ValueError(f"Unknown family {family}")
    from fjsp_forge.yarn_flow.program import build_standalone_flow_code
    return build_standalone_flow_code(instance, language)


def explanation(family, x, result, language):
    zh = language == "zh"
    if family == "YarnNetwork":
        from fjsp_forge.network import explanation as network_explanation
        return network_explanation(x, result, language)
    if family == "YarnFlow":
        start = result["first_processing_slot"]["stage2"] * x["slot_minutes"]
        end = result["completion_time_minutes"]
        a, b = result["branch_a_total_kg"], result["branch_b_total_kg"]
        extra = ""
        if "tardiness_minutes" in result:
            delay = result["tardiness_minutes"]
            extra += f"拖期 {delay} 分钟。" if zh else f" Tardiness: {delay} minutes."
        if "secondary_value" in result:
            v = result["secondary_value"]
            if x.get("secondary_objective") == "inventory":
                extra += f"最优工期下累计在制库存为 {v} 个 0.1 kg·min。" if zh else f" Tiebreak inventory: {v} units of 0.1 kg·min."
            else:
                extra += f"最优工期下复工 {v} 次。" if zh else f" Tiebreak restarts: {v}."
        if zh:
            return (f"设备2从第 {start} 分钟开始加工。两条支线分别交付 {a:g} 和 {b:g} kg，"
                    f"设备5在第 {end} 分钟完成全部 {x['lot']['quantity_kg']:g} kg。"
                    "排程已逐槽核对到料、库存、速率和物料守恒；该完工时间在给定网格上最优。" + extra)
        return (f"Machine 2 starts at minute {start}. The two routes supply {a:g} and {b:g} kg. "
                f"Machine 5 finishes all {x['lot']['quantity_kg']:g} kg at minute {end}. "
                "Arrivals, stocks, rates and mass balances were checked slot by slot. "
                "This completion time is optimal on the specified grid." + extra)
    last = max(result["schedule"], key=lambda row: row["end"])
    name, machine, end = last["operation"], last["machine"], last["end"]
    value, unit = result["objective_value"], x["time_unit"]
    tardy = x["objective"] == "total_tardiness"
    if zh:
        label = "最小总拖期" if tardy else "最短完工时间"
        return (f"{name} 在 {machine} 上于时刻 {end} 完成，此时所有工件都已完工。"
                f"{label}为 {value} {UNITS[unit]}。已核对工序顺序、资源占用及不可用时段。")
    label = "Minimum total tardiness" if tardy else "Minimum makespan"
    return (f"{name} on {machine} finishes at time {end}, the end of this schedule. "
            f"{label}: {value} {unit}{'' if value == 1 else 's'}. "
            "Precedence, resource use and unavailable intervals were checked.")


def render_modeling(family, instance, solution, language):
    """A complete response, with a machine-readable solution separate from code."""
    if family == "FJSP":
        from fjsp_forge.fjsp.texts import build_mathematical_model as math_model
    elif family == "YarnNetwork":
        from fjsp_forge.network import math_model
    else:
        from fjsp_forge.yarn_flow.texts import flow_mathematical_model as math_model
    text = math_model(instance, language).strip()
    code = program(family, instance, language).strip()
    parts = (text, f"```python\n{code}\n```", f"```json\n{compact(compress_solution(solution))}\n```",
             explanation(family, instance, solution, language))
    return "\n\n".join(f"## {header}\n\n{body}" for header, body in zip(HEADINGS[language], parts))


def instruction(family, task, language):
    zh = language == "zh"
    if task == "modeling":
        if zh:
            return ("请依次给出数学模型、可独立运行的 Python OR-Tools CP-SAT 求解代码、"
                    "一份已验证的最优排产结果（JSON）和简要说明。请勿绘图。")
        return ("Provide the mathematical model, standalone Python OR-Tools CP-SAT solver code, "
                "one verified optimal schedule as JSON, and a brief explanation, in that order. Do not draw a chart.")
    if task == "physical_ir":
        return ("只返回描述本题全部生产条件和目标的 JSON 对象，不要求解，不附加答案或随机种子。" if zh else
                "Return only a JSON object describing the production inputs and objective. Do not solve or include seeds.")
    if task == "schedule":
        if family == "YarnNetwork":
            return ("最终仅返回多订单排程 JSON，按订单列出加工、发料、准备、完工时间和优化目标。" if zh else
                    "Return only schedule JSON with processing, dispatches, setups, completion times and objective for the orders.")
        if family == "FJSP":
            return ("仅返回最优排程 JSON，包含每道工序的机器、开始和结束时刻、时间单位、目标类型、目标值和最大完工时间。" if zh else
                    "Return only the optimal schedule JSON with each operation, machine, start, end, time unit, objective type, value and makespan.")
        return ("仅返回最优逐分钟排程 JSON，包括加工、转运、两路消耗、各设备首次加工时刻、支路总量和完工时间。" if zh else
                "Return only the optimal minute-by-minute schedule JSON: processing, transfers, both feeds, start times, route totals and completion time.")
    raise ValueError(f"Not a primary task: {task}")


def clarification(family, instance, language, seed):
    """Omit a necessary fact rather than teaching the model to invent it."""
    if family == "YarnFlow":
        from fjsp_forge.yarn_flow.wording import clarification as yarn_clarification
        return yarn_clarification(instance, language, seed)
    rng = random.Random(seed)
    ir = physical_ir(family, instance)
    if family == "FJSP":
        job = rng.choice(ir["jobs"])
        op = rng.choice(job["operations"])
        machine = rng.choice(list(op["eligible"]))
        op["eligible"][machine] = None
        zh = f"请补充工序 {op['name']} 在 {machine} 上的纯加工时长（{UNITS[ir['time_unit']]}），不含准备时间。"
        en = f"What is the processing duration of {op['name']} on {machine}, in {ir['time_unit']}s, excluding setup?"
    else:
        stage = rng.choice(list(ir["stages"]))
        ir["stages"][stage]["rate_kg_per_hour"] = None
        zh = f"请补充设备 {stage} 的最大吞吐率（kg/h）。"
        en = f"What is the maximum throughput of {stage} in kg/h?"
    if language == "zh":
        return ("以下生产资料中缺少一个必要数值。请先向车间确认，不要自行假设。\n" + compact(ir), zh)
    return ("One required value is missing. Ask the shop floor for clarification rather than guessing.\n" + compact(ir), en)


def make_turn(family, task, instance, solution, language, facts, seed, *, local=False, no_error=False,
              held_out=False):
    if task == "clarification":
        return clarification(family, instance, language, seed)
    if task in REPAIRS or task == "infeasibility":
        if family == "YarnNetwork":
            from .network_tasks import make_example
        else:
            make_example = import_module(f"generators.{family}.corrections").make_example
        prompt, answer = make_example(task, instance, solution, language, seed, local=local,
                                      no_error=no_error, held_out=held_out)
        if family == "YarnFlow" and task == "schedule_repair":
            from .codec import pack_repair
            prompt, answer = pack_repair(prompt, answer, solution, local, language)
    else:
        prompt = instruction(family, task, language)
        if task == "modeling":
            answer = render_modeling(family, instance, solution, language)
        elif task == "physical_ir":
            answer = compact(physical_ir(family, instance))
        else:
            answer = compact(compress_solution(solution))
    return facts.rstrip() + "\n\n" + prompt, answer
